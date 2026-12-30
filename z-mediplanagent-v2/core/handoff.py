"""Live delegations, confirmed reads, pending feedback and resumable handoffs."""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from threading import RLock
from typing import TYPE_CHECKING

from .data import encode, fingerprint, require
from .dialogue import REPLY_GOALS, participants

if TYPE_CHECKING:
    from .authority import Permissions


def delegation_goals(lead, allowed, *, replying=(), available=None):
    goals = {}
    if "delegate" in allowed.get("Lead", ()):
        authorized = set()
        for option in lead.delegations:
            if option.role not in allowed or not set(option.tools) <= set(allowed[option.role]):
                continue
            if available is not None and "predictions" in available and "publish_design_organization" in option.tools:
                continue
            authorized.add(option.role)
            if available is None or set(option.inputs) <= available:
                goals.setdefault(option.role, []).append(option.goal)
        for role in participants(allowed):
            if role in authorized and role in replying:
                goals.setdefault(role, []).append(REPLY_GOALS[role])
    return goals


@dataclass
class ChildTask:
    parent: str
    role: str
    goal: str
    versions: dict
    reads: tuple
    visible: frozenset
    tools: tuple
    grant: "Permissions"
    project: str
    finished: bool = False
    gaps: tuple[str, ...] = ()
    last_message: int = 0
    gap_sequence: int | None = None

    def unchanged(self, context, allowed):
        return (self.parent == context["task"] and self.tools == allowed.get(self.role)
                and self.versions.items() <= context["versions"].items()
                and self.visible == set(self.reads).intersection(context["data"]))


@dataclass
class NativeReceipts:
    sequence: int | None
    versions: dict
    diagnostic_tools: tuple | None
    proofs: dict = field(default_factory=dict)


class ReadState:
    """Per-session task state for read availability and native receipt provenance."""

    def __init__(self):
        self._discussion = {}
        self._seen = {}
        self._receipts = {}
        self._pending = {}
        self._children = {}
        self._published = {}
        self._consulted = {}
        self._found = {}
        self._planning = None
        self.lock = RLock()

    def inbox(self, role, task, messages, permissions):
        with self.lock:
            child = self._children.get(task)
            require(not child or child.grant == permissions, "disclosure_denied")
            self._discussion[role, task] = deepcopy(messages)

    def confirms_inbox(self, role, task, messages):
        with self.lock:
            return encode(self._discussion.get((role, task), [])) == encode(messages)

    def delegate(self, child, role, permissions):
        with self.lock:
            require(child.task_id not in self._children, "invalid_delegation")
            self._children[child.task_id] = ChildTask(
                child.parent_id, child.role, child.objective, dict(child.turn.versions), role.reads,
                frozenset(child.turn.data), permissions.tools[child.role], deepcopy(permissions),
                fingerprint(child.turn.data["project"]),
                last_message=max((m["id"] for m in self._discussion.get((child.role, child.task_id), ())),
                                 default=0))

    def child_goal(self, task, role, parent):
        with self.lock:
            child = self._children.get(task)
            require(child and not child.finished and child.role == role and child.parent == parent,
                    "invalid_delegation")
            return child.goal

    def check_sender(self, frame, permissions):
        with self.lock:
            child = self._children.get(frame.task_id)
            require(child and not child.finished and child.grant == permissions
                    and child.role == frame.role and child.parent == frame.parent_id
                    and child.goal == frame.objective, "invalid_delegation")

    def checkpoint(self, evidence):
        """Retain delegation facts, never the previous grant or its expiry."""
        with self.lock:
            return {"children": {task: dict(parent=c.parent, role=c.role, goal=c.goal, versions=c.versions,
                                            visible=sorted(c.visible), project=c.project,
                                            finished=c.finished, gaps=c.gaps, last_message=c.last_message,
                                            gap_sequence=c.gap_sequence)
                                 for task, c in self._children.items()},
                    "planning": deepcopy(self._planning),
                    "published": [[*key, value] for key, value in self._published.items()],
                    "seen": [[*key, versions] for key, versions in self._seen.items()],
                    "consulted": [[*key, sorted(evidence.index(k) for k in ids)]
                                  for key, ids in self._consulted.items()],
                    "found": [[task, sorted(evidence.index(k) for k in ids)]
                              for task, ids in self._found.items()],
                    "receipts": [[*key, batch.sequence, batch.versions, batch.proofs,
                                  batch.diagnostic_tools is not None] for key, batch in self._receipts.items()],
                    "pending": [[*key, scope[0], issue, read]
                                for key, (scope, issue, read) in self._pending.items()]}

    def restore(self, state, roles, permissions, parent, project):
        goals = delegation_goals(roles["Lead"], permissions.tools, replying=participants(permissions.tools))
        with self.lock:
            for task, item in state["children"].items():
                name = item["role"]
                require(item["parent"] == parent and item["project"] == project
                        and item["goal"] in goals.get(name, ()), "invalid_delegation")
                self._children[task] = ChildTask(
                    parent, name, item["goal"], item["versions"], roles[name].reads,
                    frozenset(item["visible"]), permissions.tools[name], permissions,
                    project, item["finished"], tuple(item["gaps"]), item["last_message"], item.get("gap_sequence"))
            self._planning = state.get("planning")
            self._published = {(role, task): result for role, task, result in state["published"]}
            self._seen = {(role, task, tool): tuple(versions) for role, task, tool, versions in state["seen"]}
            evidence = sorted(permissions.evidence)
            self._consulted = {(role, task): {evidence[i] for i in ids}
                               for role, task, ids in state["consulted"]}
            self._found = {task: {evidence[i] for i in ids} for task, ids in state["found"]}
            self._receipts = {(role, task): NativeReceipts(
                seq, versions, permissions.tools[role] if diagnostic else None, proofs)
                for role, task, seq, versions, proofs, diagnostic in state["receipts"]}
            self._pending = {(role, task): ((versions, permissions.tools[role]), issue, read)
                             for role, task, versions, issue, read in state["pending"]}

    def check_task(self, role, task, goal, *, outbound=False):
        with self.lock:
            child = self._children.get(task)
            if outbound and self._children and role != "Lead":
                require(child is not None, "disclosure_denied")
            if child:
                require(not child.finished and (child.role, child.goal) == (role, goal), "disclosure_denied")

    def confirms(self, parent, result, versions=None):
        with self.lock:
            child = self._children.get(result["task"])
            key = result["role"], result["task"]
            return (child is not None and (child.parent, child.role) == (parent, result["role"])
                    and (child.finished or key in self._receipts)
                    and list(child.gaps) == result.get("gaps", [])
                    and (not child.gaps or (child.finished and versions is not None
                                            and child.versions.items() <= versions.items()))
                    and self._published.get(key, {}) == result["published"])

    def confirmed_gap(self, parent, records, versions):
        """Only the current Lead turn can act on its own finished Analyst report."""
        if len(records) != 1 or records[0].get("name") != "delegate":
            return None
        result = records[0].get("result", {})
        if result.get("role") != "Analyst" or not result.get("gaps"):
            return None
        with self.lock:
            if self.confirms(parent, result, versions):
                return self._children[result["task"]].gap_sequence

    def available_goals(self, goals, context, allowed):
        # Only suppress a completed, unpublished objective whose next child
        # would receive the very same input. No child diagnosis crosses roles.
        with self.lock:
            used = {child.goal for task, child in self._children.items()
                    if child.finished and not self._published.get((child.role, task))
                    and child.unchanged(context, allowed)
                    and not any((m["to"] == child.role or m["sender"] == child.role and "reply_to" in m)
                                and m["id"] > child.last_message
                                for m in context.get("discussion", ()))}
        return {role: [g for g in options if g not in used] for role, options in goals.items()
                if any(g not in used for g in options)}

    def finish(self, role, task):
        with self.lock:
            if task in self._children:
                require(self._children[task].role == role, "invalid_delegation")
                self._children[task].finished = True
            self._clear_feedback(role, task)
            self._consulted.pop((role, task), None)
            self._found.pop(task, None)
            child = self._children.get(task)
            gaps = {"gaps": list(child.gaps)} if child and child.gaps else {}
            return dict(role=role, task=task, published=dict(self._published.get((role, task), {})), **gaps)

    def consulted(self, role, task):
        with self.lock:
            return frozenset(self._consulted.get((role, task), ()))

    def turn_evidence(self, role, task, versions, permissions):
        with self.lock:
            child = self._children.get(task)
            if not child:
                return set(), set()
            require(not child.finished and child.role == role and child.grant == permissions
                    and child.versions == versions, "stale_turn")
            hits = self._found.get(task, set()).intersection(permissions.evidence)
            return hits, hits.intersection(self._consulted.get((role, task), ()))

    @contextmanager
    def gap_handoff(self, frame, record, sequence, permissions):
        """Expose only the last genuine, delegated result while its seal is being committed."""
        with self.lock:
            child = self._children.get(frame.task_id)
            key = frame.role, frame.task_id
            batch = self._receipts.get(key)
            require(child and not child.finished and child.parent == frame.parent_id
                    and child.role == frame.role == "Analyst" and child.goal == frame.objective
                    and child.grant == permissions and permissions.gap_stage
                    and child.versions == frame.turn.versions
                    and child.project == fingerprint(frame.turn.data.get("project"))
                    and not self._published.get(key) and batch and batch.sequence == sequence
                    and record.get("name") == "report_planning_gaps" and "result" in record
                    and self.matches(*key, child.versions, record["name"], record["result"], permissions),
                    "invalid_gap_receipt")
            result = record["result"]
            require(not result["error"] and not result["published"] and set(result["output"]) == {"gaps"},
                    "invalid_gap_receipt")
            child.gaps = tuple(result["output"]["gaps"])
            child.finished = True
            try:
                yield dict(role=child.role, task=frame.task_id, published={}, gaps=list(child.gaps))
            except BaseException:
                child.finished = False
                child.gaps = ()
                raise

    def _clear_feedback(self, role, task):
        self._receipts.pop((role, task), None)
        self._pending.pop((role, task), None)

    def check_scope(self, role, task, permissions, *, versions=None):
        key = role, task
        with self.lock:
            if permissions.diagnostic_scope != "role_context_tools_same_role_validation":
                self._pending.pop(key, None)
                if key in self._receipts:
                    self._receipts[key].diagnostic_tools = None
            elif key in self._pending:
                (prior, allowed), _, _ = self._pending[key]
                if allowed != permissions.tools.get(role) or (versions is not None and versions != prior):
                    self._clear_feedback(role, task)

    def planning(self, task, project, version, permissions):
        """A new Analyst assignment may reuse facts, never another task's error or authority."""
        with self.lock:
            child = self._children.get(task)
            if (not self._planning or not child or child.finished or child.role != "Analyst"
                    or child.goal == REPLY_GOALS["Analyst"] or child.grant != permissions):
                return None
            origin = self._children[self._planning["task"]]
            output = self._planning["output"]
            if (origin.role == "Analyst" and origin.grant == permissions
                    and origin.project == child.project == project and output["project_version"] == version):
                return deepcopy(self._planning)

    def _remember_planning(self, task, versions, permissions, output):
        previous = self.planning(task, self._children[task].project, versions["project"], permissions)
        prior = previous["prior"] if previous else {}
        if previous:
            for row in previous["output"]["departments"]:
                if row["confirm"]:
                    prior[row["department"]] = row["scenario"]
        for row in output["departments"]:
            if row["confirm"]:
                prior.pop(row["department"], None)
        self._planning = dict(task=task, output=deepcopy(output), prior=prior)
        return previous is not None and previous["output"] == output

    def bind(self, role, task, versions, tool, result, sequence, permissions):
        # Only the latest native results may pass the receipt check.
        key = role, task
        name = tool.name
        digest = fingerprint([name, result])
        with self.lock:
            same_analysis = False
            if (role == "Analyst" and name == "plan_demand" and not result["error"]
                    and permissions.project_view and task in self._children):
                same_analysis = self._remember_planning(task, versions, permissions, result["output"])
            if (role == "Analyst" and name == "search_knowledge" and permissions.stop_after == "wait_for_user"
                    and result["output"].get("hits")):
                self._found.setdefault(task, set()).update(hit["id"] for hit in result["output"]["hits"])
            if role == "Analyst" and name == "read_evidence" and result["output"].get("evidence"):
                self._consulted.setdefault(key, set()).add(result["output"]["evidence"]["id"])
            if (role == "Analyst" and name == "report_planning_gaps" and task in self._children
                    and not permissions.gap_stage):
                self._children[task].gaps = tuple(result["output"]["gaps"])
                self._children[task].versions = dict(versions)
                self._children[task].gap_sequence = sequence
            if result["published"]:
                self._published.setdefault(key, {}).update(result["published"])
            diagnostic = permissions.diagnostic_scope == "role_context_tools_same_role_validation"
            batch = self._receipts.get(key)
            if sequence is None or batch is None or batch.sequence != sequence:
                batch = NativeReceipts(sequence, dict(versions), permissions.tools[role] if diagnostic else None)
                self._receipts[key] = batch
            batch.versions.update(result["published"])
            # A successful once-per-version read depends on its own declared keys,
            # even when another tool in this turn publishes an unrelated document.
            required = versions | result["published"]
            if tool.once_per_version and not result["error"]:
                required = {k: versions[k] for k in tool.once_per_version}
            batch.proofs[digest] = required
            if not diagnostic:
                batch.diagnostic_tools = None
                self._pending.pop(key, None)
            if key in self._pending:
                scope, issue, read = self._pending[key]
                if result["error"]:
                    # The replacement still has to pass the disclosure boundary.
                    self._pending[key] = scope, None, read
                elif (result["published"] or not issue
                      or (name == issue["name"] and not same_analysis) or result["output"].get("blocked")):
                    del self._pending[key]

    def matches(self, role, task, versions, name, result, permissions, *, delegated_only=False):
        with self.lock:
            if delegated_only and task not in self._children:
                return True
            batch = self._receipts.get((role, task))
            if batch is None or batch.versions != versions:
                return False
            if (permissions.diagnostic_scope == "role_context_tools_same_role_validation"
                    and batch.diagnostic_tools != permissions.tools[role]):
                return False
            required = batch.proofs.get(fingerprint([name, result]))
            return required is not None and required.items() <= versions.items()

    def supplement(self, role, task, versions, permissions, record, summary):
        """Keep one verified projection, never a reusable raw receipt or rejected input."""
        key = role, task
        name = record["name"]
        with self.lock:
            if permissions.diagnostic_scope != "role_context_tools_same_role_validation":
                return []
            scope = (versions, permissions.tools[role])
            prior, issue, read = self._pending.get(key, (scope, None, None))
            correction = summary.get("details") or summary.get("category") in {
                "missing_dependency", "stale_version"}
            if issue or summary.get("status") == "ok" or correction:
                require(prior == scope and self.matches(role, task, versions, name, record["result"], permissions),
                        "disclosure_denied")
            if correction:
                # A verified issue replaces the preceding one. Keep the current read
                # status stable so an unchanged rejection cannot earn another debit.
                self._pending[key] = scope, deepcopy(summary), read
                return [deepcopy(read)] if read else []
            if issue and not summary["published"] and not record["result"].get("error"):
                if summary.get("status") == "ok" and (role, task, name) in self._seen:
                    self._pending[key] = scope, issue, deepcopy(summary)
                return [deepcopy(issue)]
            return []

    @staticmethod
    def _scope(tool, versions, data):
        keys = tool.once_per_version
        if not keys or any(k not in versions or (versions[k] and k not in data) for k in keys):
            return None
        if not all(k in data for k in tool.inputs):
            return None
        return tuple(versions[k] for k in keys)

    def hidden(self, role, tool, task, versions, data):
        scope = self._scope(tool, versions, data)
        with self.lock:
            return scope is not None and self._seen.get((role, task, tool.name)) == scope

    def remember(self, role, tool, task, view):
        scope = self._scope(tool, view.versions, view.data)
        if scope is not None:
            with self.lock:
                self._seen[role, task, tool.name] = scope
