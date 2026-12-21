"""Application policies for specialist work. Core owns execution, lineage and continuation rights."""

from dataclasses import replace

from agents.area_completion import AREA_REVIEW
from core.runtime import Runtime, emit
from core.tools import ToolError
from tools.ground_metrics import indicators, measurement_summary
from tools.ground_program import PROGRAM, PROPOSE_SITE
from tools.layout07 import EXPLORE
from tools.layout18.formal import (BRIEF_KEY, GENERATE, LAYOUT_KEY, ORGANIZE, ORG, RECONSIDER,
                                   REPORT, SELECT)
from tools.reviewer.publication import REVIEW_FLOOR
from tools.reviewer.recheck import COMPARE_FLOORS

OUTPUTS = {"analyst": BRIEF_KEY, "topology": ORG, "layout": LAYOUT_KEY, "reviewer": REPORT}


def require_source(store, key, field, scope):
    revision, value, stale = store.describe([key])[key]
    if not value or stale:
        raise ToolError("missing_source", f"Obtain a current {key} before delegation.", retry_unchanged=False)
    if scope[field] != revision:
        raise ToolError("stale_source", f"Use {field}={revision} in a new assignment without resume_from.",
                        retry_unchanged=False)
    return value


def check_assignment(store, role, scope):
    operation = scope.get("operation")
    if role == "layout" and operation == "explore":
        project = require_source(store, "project", "project_revision", scope)
        brief = require_source(store, BRIEF_KEY, "brief_revision", scope)
        if not project.get("joint_program") or brief.get("ground_program"):
            revision, org, stale = store.describe([ORG])[ORG]
            hint = f"organization_revision={revision}" if org and not stale else "organize first"
            raise ToolError("incompatible_scope", "explore requires joint_program and produces layout_options only. "
                            f"For a ground floor use compose ({hint}) without resume_from.", retry_unchanged=False)
    elif role == "layout" and operation == "compose":
        require_source(store, ORG, "organization_revision", scope)
    elif role == "topology" and operation == "organize":
        brief = require_source(store, BRIEF_KEY, "brief_revision", scope)
        if not brief.get("ground_program"):
            raise ToolError("missing_source", "Delegate program for a linked brief before organize.",
                            retry_unchanged=False)


def handoffs(store, state):
    """Pair unsuccessful assignments with subsequent verified work on the adopted dependency chain."""
    task = state.get("completion_type")
    if state.get("agent") != "lead" or task not in ("ground_delivery", "floor_review"):
        return {}
    review = task == "floor_review" or state["completion_scope"].get("review")
    assignments = state.get("continuations", {})
    if not any(row["status"] != "completed" for row in assignments.values()):
        return {}
    current = store.describe(list(OUTPUTS.values()))
    resolved, pending, advisory = [], [], []
    replacements = {}
    for identifier, row in reversed(assignments.items()):
        role = row["agent"]
        key = OUTPUTS[role]
        version, _, stale = current[key]
        ref = dict(key=key, revision=version)
        published = [r["artifact"] for r in row["publications"]]
        if row["status"] == "completed":
            if not stale and ref in published:
                replacements[role] = dict(task_id=identifier, artifact=ref)
            continue
        entry = dict(task_id=identifier, agent=role, status=row["status"], artifacts=published)
        scope = row["scope"]
        required = (role == "reviewer" and review and "floor_revision" in scope or
                    task == "ground_delivery" and (role == "layout" or
                    role == "analyst" and scope.get("operation") == "program" or
                    role == "topology" and scope.get("operation") == "organize" or ref in published))
        if not required:
            advisory.append(entry)
        elif role in replacements:
            resolved.append(entry | {"resolved_by": replacements[role]})
        elif row["read_only"]:
            advisory.append(entry | {"read_only": True})
        else:
            pending.append(entry)
    return dict(unresolved=pending, resolved=resolved, other=advisory)


def pending_reason(status):
    if status.get("unresolved"):
        entry = status["unresolved"][0]
        return (f"{entry['agent']} {entry['task_id']} is {entry['status']}. "
                "Complete the current specialist handoff, reassign with current sources or report the blocker. "
                "Resume a matching writable publication to finish without republishing.")


def floor_task(state):
    scope = state.get("completion_scope", {})
    return (state.get("completion_type") in ("ground_delivery", "floor_review")
            or scope.get("operation") == "compose" or "floor_revision" in scope)


def floor_facts(store, state, status):
    """Publishers, remeasurements, current state and completion are separate assertions."""
    from tools.layout18.formal import MEASURE, remeasure

    snapshot = store.describe([LAYOUT_KEY, REPORT])
    revision, floor, stale = snapshot[LAYOUT_KEY]
    report_revision, report, obsolete = snapshot[REPORT]
    evidence = [r for r in state.get("evidence", ()) if r["receipt"]["ok"]]
    published = [r["artifact"] for r in evidence if r.get("artifact", {}).get("key") in (LAYOUT_KEY, REPORT)
                 and r["receipt"]["data"] == r["artifact"]]
    ref = dict(key=LAYOUT_KEY, revision=revision)
    valid = bool(floor and not stale)
    facts = dict(current=ref if valid else None, published=published, stale=stale, status=status,
                 task_completed=status == "completed", restored_from=None, measured=None, review_current=False)
    if not valid:
        return facts
    delivery = floor["delivery"]
    if floor.get("schema_version") != 2:
        aligned = bool(report and not obsolete and report["sources"][LAYOUT_KEY] == revision
                       and report["planId"] == delivery["geometry_sha256"])
        return facts | dict(review_current=aligned, report_revision=report_revision if aligned else None,
                            published_current=ref in published)
    facts.update(study_revision=delivery["study_revision"], restored_from=delivery.get("restored_from"),
                 published_current=ref in published)
    aligned = bool(report and not obsolete and report["sources"] == floor["sources"] | {LAYOUT_KEY: revision}
                   and report["planId"] == delivery["geometry_sha256"])
    facts.update(review_current=aligned, report_revision=report_revision if aligned else None,
                 review_published_here=aligned and dict(key=REPORT, revision=report_revision) in published)
    for row in reversed(evidence):
        if row["tool"] != MEASURE or row["agent"] != state["agent"] or row["arguments"]["revision"] != revision:
            continue
        data = row["receipt"]["data"]
        if (data.get("revision") == revision and data.get("assessment_sha256") == delivery["assessment_sha256"]
                and data.get("geometry_sha256") == delivery["geometry_sha256"] and data.get("eligible")):
            metrics = remeasure(store.read, floor)["layout"]
            facts["measured"] = {k: metrics[k] for k in ("fixed_overlap_m2", "collisions", "outside_m2",
                                                          "area_error", "reachable") if k in metrics}
            break
    return facts


def fact_text(facts):
    if not facts["current"]:
        return "尚无可核实的现行平面。"
    n = facts["current"]["revision"]
    text = f"现行 floor_layout r{n}。"
    if "study_revision" in facts:
        text += f"来自 ground_study r{facts['study_revision']}。"
    text += "本任务已发布该版。" if facts["published_current"] else "本任务未发布该版。"
    if facts["restored_from"]:
        text += f"该版由历史平面 r{facts['restored_from']} 重新发布。"
    if metrics := facts["measured"]:
        text += "本角色复测 " + "、".join(f"{k}={v}" for k, v in metrics.items()) + "。"
    if facts["review_current"]:
        text += f"对应正式报告 r{facts['report_revision']}。"
    else:
        text += "尚无匹配的现行正式审查报告。"
    return text


class DesignRuntime(Runtime):
    def registry(self, agent, allow_delegation, *, read_only=False):
        tools = super().registry(agent, allow_delegation, read_only=read_only)
        # Parallel Reviewer only has check_area. A floor report needs a publication right.
        if parallel := tools.get("delegate_parallel"):
            params = parallel.parameters
            batch = params["properties"]["assignments"]
            jobs = batch["items"]["oneOf"]
            for job in jobs:
                if job["properties"]["agent"]["const"] == "reviewer":
                    job["properties"]["task_scope"] = AREA_REVIEW.scope_schema
            tools["delegate_parallel"] = replace(parallel, description=parallel.description +
                                                  " Reviewer: schedules only. Use delegate for floor_revision.")
        return tools

    def assignment_scope(self, args, state=None):
        scope = super().assignment_scope(args, state)
        if args["agent"] == "reviewer" and "floor_revision" in scope:
            require_source(self.store, LAYOUT_KEY, "floor_revision", scope)
            if state and args.get("resume_from"):
                original = state["continuations"][args["resume_from"]]
                if original["read_only"]:
                    raise ToolError("readonly_continuation", "Read-only review cannot publish. "
                                    f"Use delegate floor_revision={scope['floor_revision']} without resume_from.",
                                    retry_unchanged=False)
        check_assignment(self.store, args["agent"], scope)
        return scope

    def scoped_tools(self, state, tools):
        tools = super().scoped_tools(state, tools)
        if not getattr(self, "research_replay", False):
            # The general graph may inspect archived products, but cannot invoke historical generators.
            disabled = {ORGANIZE.name, PROGRAM.name, "adopt_layout_option"}
            tools = {k: t for k, t in tools.items() if k not in disabled and
                     not (state["agent"] == "layout" and t.publishes)}
        scope = state.get("completion_scope", {})
        op = scope.get("operation")
        role = state["agent"]
        publishers = {
            ("analyst", "program"): {PROGRAM.name, PROPOSE_SITE.name},
            ("topology", "organize"): {ORGANIZE.name},
            ("layout", "compose"): {GENERATE.name, SELECT.name, RECONSIDER},
            ("layout", "explore"): {EXPLORE.name},
        }.get((role, op))

        def compatible(tool):
            if tool.name == COMPARE_FLOORS and (role == "reviewer" or role == "layout"):
                return floor_task(state)
            if not tool.publishes:
                return True
            if publishers is not None:
                return tool.name in publishers
            if role == "layout":
                return tool.name not in {EXPLORE.name, GENERATE.name, RECONSIDER, SELECT.name}
            if role == "reviewer":
                return (tool.name == REVIEW_FLOOR.name) == ("floor_revision" in scope)
            return tool.name != ORGANIZE.name

        tools = {k: t for k, t in tools.items() if compatible(t)}
        if floor_task(state) and "finish" in tools:
            tool = tools["finish"]
            props = tool.parameters["properties"] | {
                "recommendation": {"enum": ["adopt_current", "consider_rollback", "undecided"]}}
            tools["finish"] = replace(tool, parameters=tool.parameters | {"properties": props})
        for tool, field in ((GENERATE.name, "organization_revision"), (ORGANIZE.name, "brief_revision"),
                            (EXPLORE.name, "project_revision"), (EXPLORE.name, "brief_revision"),
                            (REVIEW_FLOOR.name, "floor_revision")):
            if tool in tools and field in scope:
                original = tools[tool]
                params = original.parameters
                props = params["properties"] | {field: {"const": scope[field]}}
                tools = tools | {tool: replace(original, parameters=params | {"properties": props})}
        return tools

    def finish_result(self, state, args):
        result = super().finish_result(state, args)
        if not floor_task(state):
            return result
        facts = floor_facts(self.store, state, args["status"])
        if args["status"] == "completed":
            verified = result.get("completion") or {}
            ref = verified.get("artifact", {})
            review = ref if ref.get("key") == REPORT else verified.get("review", {}).get("artifact")
            if ((ref.get("key") == LAYOUT_KEY and ref != facts["current"])
                    or review and (not facts["review_current"] or review["revision"] != facts["report_revision"])):
                raise ToolError("completion_unverified", "Recheck current floor and report before handoff")
        details = dict(facts=facts, recommendation=args.get("recommendation", "undecided"))
        text = fact_text(facts)
        if state["agent"] == "lead":
            text += "\n专业意见（版本和实测以上述记录为准）\n" + result["message"]
        else:
            details["unverified_comment"] = result["message"]
        return result | {"message": text, "handoff_details": details}

    def validate_completion(self, state):
        status = handoffs(self.store, state)
        if reason := pending_reason(status):
            emit(state, "completion_checked", task_type=state["completion_type"], verified=False, reason=reason)
            raise ToolError("completion_unverified", reason)
        task = state.get("completion_type")
        extra = {"handoffs": status} if status else {}
        if state["agent"] == "lead" and task in ("ground_delivery", "floor_review", "read_state"):
            if task == "read_state":
                requested = state["completion_scope"]["keys"]
                keys = [k for k in (BRIEF_KEY, LAYOUT_KEY, REPORT) if k in requested]
            elif task == "floor_review":
                keys = [REPORT]
            else:
                keys = [BRIEF_KEY, LAYOUT_KEY] + ([REPORT] if state["completion_scope"]["review"] else [])
            if keys and (values := indicators(self.store.describe(keys))):
                extra["indicators"] = values
                extra["measurement_summary"] = measurement_summary(values)
        check = super().validate_completion(state)
        return replace(check, result=(check.result or {}) | extra) if extra else check


def delivery_state(store, state):
    """A live version check for the host, separate from the saved outcome of a commission."""
    snapshot = store.describe([BRIEF_KEY, ORG, "ground_study", LAYOUT_KEY, REPORT])
    versions = {k: dict(revision=r, stale=s) for k, (r, _, s) in snapshot.items()}
    version, floor, stale = snapshot[LAYOUT_KEY]
    revision, report, outdated = snapshot[REPORT]
    floor_current = bool(floor and not stale)
    aligned = bool(floor_current and report and not outdated and report["sources"][LAYOUT_KEY] == version)
    if aligned and floor.get("schema_version") == 2:
        aligned = report.get("planId") == floor["delivery"]["geometry_sha256"]
    task = state.get("completion_type")
    completed = state.get("completion_result") or {}
    needs_report = task == "floor_review" or state.get("completion_scope", {}).get("review")
    current = state.get("status") == "completed" and task in ("floor_review", "ground_delivery")
    if task == "ground_delivery":
        current = current and floor_current and completed.get("artifact") == dict(key=LAYOUT_KEY, revision=version)
    if needs_report:
        review = completed.get("review", {}) if task == "ground_delivery" else completed
        current = current and aligned and review.get("artifact") == dict(key=REPORT, revision=revision)
    return dict(versions=versions, floor_current=floor_current, report_current=aligned,
                delivery_current=current, findings=len(report["issues"]) if aligned else None,
                handoffs=handoffs(store, state))
