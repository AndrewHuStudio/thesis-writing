"""The model chooses each action. Only Lead may open scoped child tasks."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from threading import RLock
from time import time
from uuid import uuid4

from .attempts import fixed_reason
from . import diagnostics
from .data import Denied, decode, encode, fingerprint, require
from .disclosure import HASH, TASK, clean_strings, policies, text_issue
from .engine import LEAD_END, turn_tools, use_tool
from .budget import PauseRequested
from .monitor import BREAKS
from .store import Snapshot
from .validation import InvalidArguments, validate_call


@dataclass(frozen=True)
class Feedback:
    role: str
    task_id: str
    issues: list
    rejection: tuple[str, str] | None = None


@dataclass
class ArgumentCorrection:
    pending: Feedback | None = None
    used: bool = False

    def accept(self, failure):
        if failure:
            if self.used:
                raise InvalidArguments(failure.issues, rejection=failure.rejection)
            self.used = True
        self.pending = failure


class DelegationDenied(Denied):
    def __init__(self, reason, field, kind):
        super().__init__(reason)
        self.rejection = (field, kind)


def task_context(goal, view, role, task_id, validation=None):
    context = {"goal": goal, "data": view.data, "versions": view.versions, "task": task_id}
    if validation is not None:
        require(validation.role == role and validation.task_id == task_id, "wrong_feedback_scope")
        context["validation"] = {"error": "invalid_arguments", "issues": validation.issues}
    return context


def first_messages(prompt, context):
    return [{"role": "system", "content": prompt},
            {"role": "user", "content": encode(context).decode()}]


@dataclass(frozen=True)
class Frame:
    role: str
    task_id: str
    objective: str
    turn: Snapshot
    messages: list
    definitions: list
    parent_id: str | None


def prepare_turn(roles, prompts, session, permissions, role_name, objective, task_id,
                 receipts=(), feedback=None, *, parent_id=None, recovery=None):
    permissions.check(role_name, ())
    require(type(task_id) is str and TASK.fullmatch(task_id), "invalid_identifier")
    role = roles[role_name]
    turn = session.snapshot(role.reads, role.writes)
    session.reads.check_scope(role_name, task_id, permissions, versions=turn.versions)
    context = task_context(objective, turn, role_name, task_id, feedback)
    if recovery:
        context["recovery"] = recovery
    discussion = session.discussion(role_name, task_id, permissions)
    if discussion:
        context["discussion"] = discussion
    if receipts:
        context["receipts"] = list(receipts)
    definitions = turn_tools(role, permissions, reads=session.reads, context=context)
    return Frame(role_name, task_id, objective, turn, first_messages(prompts[role_name], context),
                 definitions, parent_id)


def delegate_frame(roles, prompts, session, permissions, parent, args):
    """Authorize against the actual parent turn before creating the receiving task."""
    require(parent.role == "Lead" and parent.parent_id is None, "invalid_delegation")
    current = prepare_turn(roles, prompts, session, permissions, parent.role, parent.objective,
                           parent.task_id, decode(parent.messages[1]["content"]).get("receipts", ()))
    require(parent.turn == current.turn, "stale_turn")
    require(encode(parent.definitions) == encode(current.definitions), "tool_denied")
    schemas = {d["function"]["name"]: d["function"]["parameters"] for d in current.definitions}
    feedback = validate_action("delegate", args, schemas, permissions, parent.role, parent.task_id)
    if feedback:
        raise InvalidArguments(feedback.issues, rejection=feedback.rejection)
    child = prepare_turn(roles, prompts, session, permissions, args["role"], args["goal"],
                         uuid4().hex, parent_id=parent.task_id)
    require(child.turn.decision == parent.turn.decision and "project" in child.turn.data
            and all(parent.turn.versions.get(k) == v for k, v in child.turn.versions.items())
            and all(parent.turn.data.get(k) == v for k, v in child.turn.data.items()), "stale_turn")
    session.reads.delegate(child, roles[child.role], permissions)
    return child


def check_delegate(args, permissions, role):
    if "role" in args:
        target = args["role"]
        if role != "Lead" or type(target) is not str or target == "Lead":
            raise DelegationDenied("invalid_delegation", "role", "invalid")
        try:
            permissions.check(target, ())
        except Denied as error:
            raise DelegationDenied(str(error), "role", "unauthorized") from None
    # A restricted value must still stop the turn, even if it also misses the enum.
    if type(args.get("goal")) is str:
        kind = text_issue(args["goal"])
        if kind:
            reason = "invalid_delegation" if kind == "blank" else "disclosure_denied"
            raise DelegationDenied(reason, "goal", kind)


def validate_action(name, args, schemas, permissions, role, task_id):
    permissions.check(role, [name])
    require(name in schemas, "tool_denied")
    if name == "delegate" and isinstance(args, dict):
        check_delegate(args, permissions, role)
    try:
        validate_call(schemas[name], args)
    except InvalidArguments as error:
        if name == "delegate":
            first = error.issues[0]
            error.rejection = (first["path"], first["kind"])
        if permissions.diagnostic_scope != "role_context_tools_same_role_validation":
            raise
        return Feedback(role, task_id, error.issues, error.rejection)
    if "candidate_id" in args:
        require(HASH.fullmatch(args["candidate_id"]), "invalid_candidate")
    for field, value in args.items():
        if field != "candidate_id":
            clean_strings(value, field=field)
    return None


def actions(response, definitions, permissions, role, task_id, *, observe):
    choices = response.get("choices")
    require(type(choices) is list and len(choices) == 1, "invalid_model_response")
    choice = choices[0]
    require(type(choice) is dict and type(choice.get("message")) is dict, "invalid_model_response")
    msg = choice["message"]
    require(msg.get("role") == "assistant", "unexpected_role")
    calls = msg.get("tool_calls", [])
    require(type(calls) is list and len(calls) <= 8, "invalid_calls")
    if not calls:
        require(choice.get("finish_reason") == "stop" and type(msg.get("content")) is str
                and msg["content"].strip(), "incomplete_response")
        return msg["content"], [], None
    require(choice.get("finish_reason") == "tool_calls", "incomplete_response")
    require(all(type(call) is dict and type(call.get("function")) is dict
                and type(call["function"].get("name")) is str for call in calls), "invalid_tool_call")
    names = [call["function"]["name"] for call in calls]
    schemas = {row["function"]["name"]: row["function"]["parameters"] for row in definitions}
    observe([name for name in names if name in schemas])
    permissions.check(role, names)
    require(len(names) == 1 or not set(names).intersection(LEAD_END), "mixed_terminal")
    require(len(names) == 1 or not {"discuss", "report_planning_gaps", "wait_for_supplement"}.intersection(names),
            "mixed_terminal")
    parsed = []
    ids = set()
    for call in calls:
        key, function = call.get("id"), call["function"]
        require(type(key) is str and key and key not in ids and call.get("type") == "function",
                "invalid_tool_call")
        ids.add(key)
        name = function["name"]
        require(name in schemas, "tool_denied")
        require(type(function.get("arguments")) is str, "invalid_tool_call")
        args = decode(function["arguments"])
        parsed.append((name, args))
    checks = [validate_action(name, args, schemas, permissions, role, task_id) for name, args in parsed]
    failure = next((d for d in checks if d), None)
    return None, [] if failure else parsed, failure


def parallel(items, run):
    if len(items) < 2:
        return [run(item) for item in items]
    with ThreadPoolExecutor(max_workers=len(items)) as workers:
        return list(workers.map(run, items))


@contextmanager
def processing(session, sequence):
    try:
        yield
    except Exception as error:
        if not session.status().get("terminal"):
            rejection = error.rejection if isinstance(error, (DelegationDenied, InvalidArguments)) else None
            hint = error.location if isinstance(error, diagnostics.RestrictedArgument) else None
            if isinstance(error, InvalidArguments):
                hint = diagnostics.location(error.issues)
            session.record(sequence, outcome="failed", reason=fixed_reason(error, "execution_failed"),
                           rejection=rejection, hint=hint)
        raise


@contextmanager
def guarded_turn(session, boundary, role=None):
    with boundary:
        start = session.status()
        try:
            yield start
        except Exception as error:
            # Seal a fatal failure before another delegated task can send.
            # A smaller admission allowance can be resumed with fresh authority.
            status = session.status()
            if not status.get("terminal") and not isinstance(error, PauseRequested):
                if (role and start["attempts"] == status["attempts"] and isinstance(error, Denied)
                        and diagnostics.before_request(str(error))):
                    session.refuse_before_send(role, str(error))
                else:
                    session.publish(session.snapshot((), ()), {}, terminal="blocked")
            raise


def finish_gap_report(roles, prompts, session, permissions, frame, record, sequence, guard):
    """Check the Lead projection locally. Never prepare a provider call to acknowledge a report."""
    if not permissions.gap_stage:
        session.record(sequence, gaps=record["result"]["output"]["gaps"])
        return
    guard()
    with session.reads.gap_handoff(frame, record, sequence, permissions) as result:
        lead = session.snapshot(roles["Lead"].reads, ())
        require(lead.decision == frame.turn.decision and lead.data["project"] == frame.turn.data["project"],
                "stale_turn")
        policy = policies(roles, prompts, permissions, lead.data["project"], reads=session.reads)["Lead"]
        receipt = policy.receipt(dict(name="delegate", result=result), task=frame.parent_id,
                                 versions=lead.versions)
        session.finish_gap_report(lead, frame.parent_id, receipt, sequence, permissions, guard)


@dataclass
class Task:
    role: str
    task_id: str = field(default_factory=lambda: uuid4().hex)
    receipts: list = field(default_factory=list)
    correction: ArgumentCorrection = field(default_factory=ArgumentCorrection)
    report: dict | None = None
    recovery: str | None = None

    def checkpoint(self, evidence):
        data = asdict(self)
        for record in data["receipts"]:
            name, result = record["name"], record["result"]
            if name == "delegate" or result["error"]:
                continue
            output = result["output"]
            if name == "read_commission":
                del output["project"]
            elif name == "search_knowledge":
                output["hits"] = [evidence.index(item["id"]) for item in output["hits"]]
            elif name == "read_evidence":
                output["evidence"] = evidence.index(output["evidence"]["id"])
        return data

    @classmethod
    def restore(cls, data, project, permissions):
        from shared.knowledge import excerpt, locator, read_many

        evidence = sorted(permissions.evidence)
        for record in data["receipts"]:
            name, result = record["name"], record["result"]
            permissions.check(data["role"], (name,))
            if name == "delegate" or result["error"]:
                continue
            output = result["output"]
            if name == "read_commission":
                output["project"] = project
            elif name == "search_knowledge":
                keys = [evidence[i] for i in output["hits"]]
                rows = read_many(keys)
                output["hits"] = [locator(rows[k]) for k in keys]
            elif name == "read_evidence":
                key = evidence[output["evidence"]]
                output["evidence"] = excerpt(read_many([key])[key])
        correction = data["correction"]
        feedback = correction["pending"]
        if feedback:
            correction["pending"] = Feedback(**feedback)
        return cls(**(data | {"correction": ArgumentCorrection(**correction)}))


def collaborate(roles, prompts, goal, session, permissions, guard, complete):
    # A response and its local publications precede the next physical request,
    # including across sibling delegations. Never join child tasks under this lock.
    boundary = RLock()

    evidence = sorted(permissions.evidence)
    tools = {role: sorted(names) for role, names in permissions.tools.items()}
    grant = [goal, tools, permissions.parallel, permissions.diagnostic_scope,
             evidence, permissions.stop_after, permissions.repair, permissions.autonomous]
    if permissions.project_view is not None:
        grant.append(permissions.project_view)
    if permissions.service_trials:
        grant.append("service_trials")
    grant_key = fingerprint(grant)
    saved = session.continuation(grant_key)
    lead, waiting = Task("Lead"), []
    if saved:
        project = session.snapshot(("project",), ()).data["project"]
        lead = Task.restore(saved["lead"], project, permissions)
        waiting = [Task.restore(row, project, permissions) for row in saved["waiting"]]
        require(lead.role == "Lead" and all(t.role != "Lead" for t in waiting), "invalid_continuation")
        session.reads.restore(saved["reads"], roles, permissions, lead.task_id, fingerprint(project))

    def join_children(frames):
        def delegate(child):
            if child.report is None:
                objective = session.reads.child_goal(child.task_id, child.role, lead.task_id)
                run_task(child, objective, frames.get(child.task_id))
                child.report = session.reads.finish(child.role, child.task_id)
                child.receipts.clear()
            return {"name": "delegate", "result": child.report}

        # Only extend after every worker has returned. A pause retains completed siblings.
        lead.receipts.extend(parallel(waiting, delegate))
        waiting.clear()

    def run_task(task, objective, first=None):
        role_name, task_id = task.role, task.task_id
        permissions.check(role_name, [])
        role = roles[role_name]
        parent_id = None if role_name == "Lead" else lead.task_id
        correction = task.correction
        turn_number = 0

        def local(item):
            name, args = item
            result = use_tool(session, permissions, role, name, args, frame.turn, task_id, objective,
                              guard, sequence=sequence)
            return {"name": name, "result": result}

        def observe(names):
            session.record(sequence, outcome="tool_calls", names=names)

        while True:
            with guarded_turn(session, boundary, role_name) as status:
                if status.get("terminal") or status.get("state") == "waiting_user":
                    return
                if session.exhausted(status["attempts"]):
                    session.publish(session.snapshot((), ()), {}, terminal="limit_reached")
                    return
                session.check_budget()
                if permissions.autonomous and permissions.expires is not None and time() >= permissions.expires:
                    raise PauseRequested("authorization_expired")
                guard()
                frame = first or prepare_turn(roles, prompts, session, permissions, role_name,
                                              objective, task_id, task.receipts, correction.pending,
                                              parent_id=parent_id, recovery=task.recovery)
                first = None
                turn_number += 1
                attempt = fingerprint([session.decision, task_id, turn_number])
                try:
                    sequence, response = complete(role_name, attempt, frame.messages, frame.definitions)
                except PauseRequested as pause:
                    if pause.reason in BREAKS:
                        task.recovery = pause.reason
                    raise
                task.recovery = None
                with processing(session, sequence):
                    _, calls, failure = actions(response, frame.definitions, permissions, role_name,
                                                task_id, observe=observe)
                    guard()
                    session.publish(frame.turn, {})
                    correction.accept(failure)
                    if failure:
                        session.record(sequence, outcome="validation", reason="invalid_arguments",
                                       rejection=failure.rejection, hint=diagnostics.location(failure.issues))
                        continue
                    if not calls:
                        session.record(sequence, outcome="finished")
                        if session.exhausted(session.status()["attempts"]):
                            session.publish(session.snapshot((), ()), {}, terminal="limit_reached")
                        return
                    if calls[0][0] == "wait_for_supplement":
                        session.wait_for_supplement(frame, sequence, permissions)
                        return
                    if calls[0][0] == "discuss":
                        try:
                            session.discuss(frame, sequence, calls[0][1], permissions)
                        except Denied as error:
                            if not permissions.autonomous or str(error) != "repeated_discussion":
                                raise
                            task.recovery = "repeated_discussion"
                            raise PauseRequested(task.recovery, trigger=dict(
                                reason=task.recovery, role=role_name, sequence=sequence,
                                versions=frame.turn.versions)) from None
                        return
                    children = [delegate_frame(roles, prompts, session, permissions, frame, args)
                                for name, args in calls if name == "delegate"]
                    if children:
                        session.record(sequence, outcome="delegated")
                    task.receipts = receipts = parallel([item for item in calls if item[0] != "delegate"], local)
                    if session.status().get("terminal"):
                        return
                    if role_name == "Analyst" and receipts and receipts[0]["name"] == "report_planning_gaps":
                        finish_gap_report(roles, prompts, session, permissions, frame, receipts[0], sequence, guard)
                        return
                    # A committed specialist deliverable is already the native handoff.
                    # The parent needs the publication, not an additional completion.
                    deliverable = {"Analyst": "brief", "Topology": "topology", "Layout": "layout"}.get(role_name)
                    if deliverable and any(deliverable in r["result"]["published"] for r in receipts):
                        return
            if children:
                waiting.extend(Task(child.role, child.task_id) for child in children)
                join_children({child.task_id: child for child in children})

    try:
        if waiting:
            join_children({})
        run_task(lead, goal)
    except PauseRequested as error:
        if not session.status().get("terminal"):
            saved = {"lead": lead.checkpoint(evidence), "waiting": [t.checkpoint(evidence) for t in waiting],
                     "reads": session.reads.checkpoint(evidence)}
            if error.trigger:
                saved["trigger"] = error.trigger
            session.pause(grant_key, saved, permissions, error.reason)
        raise
    return session.reads.finish("Lead", lead.task_id)
