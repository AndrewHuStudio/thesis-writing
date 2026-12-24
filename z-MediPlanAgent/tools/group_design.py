"""Transactional handoff from the spatial decisions to verified plans."""

from core.artifacts import Artifact
from core.tools import REVISION, Tool, ToolError, object_schema
from layout_engine import Conflict, measure
from layout_engine.structure import profile
from layout_engine.study import redesign_check, study, summary
from layout_engine.validation import fingerprint, geometry_id, protected

from .group_brief import (
    BASE,
    BRIEF,
    EDIT,
    EDIT_GROUP,
    FLOOR,
    ORG,
    ORGANIZE,
    POS,
    PROGRAM,
    STUDY,
    current,
    make,
    seq,
)


def generate(args, read):
    org = current(read, ORG, args["organization_revision"])
    sources = {**org["sources"], ORG: args["organization_revision"]}
    problem = current(read, BRIEF)["problem"]
    intent = org["intent"]
    previous = group = ref = None
    floor_rev = read([FLOOR])[FLOOR][0]
    if args["edit_revision"]:
        ref = current(read, EDIT, args["edit_revision"])
        f = current(read, FLOOR, ref["base"])
        if ref["sources"] != sources or geometry_id(f["plan"]) != ref["before"]:
            raise ToolError("stale_edit", "Recheck source and edit revisions")
        intent = ref["intent"]
        previous, group = f["plan"], ref["group"]
    elif floor_rev and read([FLOOR])[FLOOR][1].get("sources") == sources:
        raise ToolError("protect_current", "Use a scoped edit to revise this plan")
    editing = ["mode" in c for c in args["controls"]]
    ref_draft = org.get("reference", {})
    if ref_draft.get("paired") and not all(editing):
        raise ToolError("paired", "Keep the paired floor. Use access or local controls.")
    if any(editing):
        if not all(editing) or floor_rev or args["edit_revision"]:
            raise ToolError("draft", "Separate pre-publication adjustments from full generation.")
        from .draft import current_trial, draft_trials

        if any("from_study" in c for c in args["controls"]):
            if ref_draft.get("paired") or any("from_study" not in c for c in args["controls"]):
                raise ToolError("scope", "Do not change the paired reference or mix sources.")
            from .draft import refine_current

            trials = [
                refine_current(problem, intent, current_trial(read, sources, c), c) for c in args["controls"]
            ]
        else:
            trials = draft_trials(problem, org, args["controls"])
    else:
        trials = study(problem, intent, args["controls"], previous, group, reveal="centres" in intent)
    if "centres" in intent:
        last, old = read([STUDY])[STUDY]
        if "programme" in intent and not any(editing) and not floor_rev:
            from .architect import boundary_alternative

            boundary_alternative(problem, intent, trials, last + 1)
        if last and old["sources"] == sources and old["base"] == floor_rev:
            if "programme" in intent and "evaluations" in old:
                from .architect import retain_options

                retain_options(trials, old, last)
            previous_ids = {t["metrics"]["plan_id"] for t in trials if not t["errors"]}
            for index, t in enumerate(old["trials"], 1):
                if len(trials) >= 6:
                    break
                if (
                    not t["errors"]
                    and t["usage"].get("journey_scope") == "indoor"
                    and t["metrics"]["plan_id"] not in previous_ids
                ):
                    trials.append(t | dict(retained=t.get("retained", [last, index])))
    extra = {}
    if "programme" in intent:
        from .architect import evidence

        extra["evaluations"] = evidence(problem, intent, trials, current(read, BRIEF)["prediction"])
    return make(
        sources,
        **extra,
        intent=intent,
        decision=args["decision"],
        trials=trials,
        base=floor_rev,
        edit=args["edit_revision"],
        editable=group,
        **({"paired": True, "round": ref_draft["round"]} if ref_draft.get("paired") else {}),
    )


def comparison(value):
    rows = []
    for n, t in enumerate(value["trials"], 1):
        row = dict(candidate=n, valid=not t["errors"], control=t["control"])
        if t["errors"]:
            row["conflicts"] = t["errors"][:6]
        if "metrics" in t:
            metrics = t["metrics"]
            row.update({k: metrics[k] for k in ["net", "footprint", "traffic_ratio", "reachable"]})
            plan = t["plan"]
            row["entries"] = plan["entries"]
            row["architecture"] = profile(plan)
            if "usage" in t:
                from .draft import feedback

                row["evidence"] = feedback(t)
                row["usage"] = t["usage"]
                row["split_comparison"] = t.get("split_comparison")
                row["minimum_net_vs_axis_area"] = {
                    c["id"]: [c["area"], round((box[2] - box[0]) * (box[3] - box[1]), 1)]
                    for c in value["intent"]["centres"]
                    for box in [plan["boxes"]["$hall" if c["id"] == "FOY" else c["id"]]]
                }
                row["retained"] = t.get("retained")
                row["rollback"] = t.get("rollback", False)
                row["architecture"].pop("enclosed_rooms")
        rows.append(row)
    return rows


def select(args, read):
    s = current(read, STUDY, args["study_revision"])
    if s.get("paired") and s.get("round", 0) < 2:
        raise ToolError("feedback", "Return the first observed result to Topology before selecting")
    if args["expected_revision"] != s["base"]:
        raise ToolError("floor_changed", "Study predates the latest publication")
    if s["edit"]:
        e = current(read, EDIT, s["edit"])
        f = current(read, FLOOR, e["base"])
        if e["intent"] != s["intent"]:
            raise ToolError("stale_edit", "Changed proposal")
    idx = args["candidate"]
    if idx > len(s["trials"]) or s["trials"][idx - 1]["errors"]:
        raise ToolError("invalid_candidate", "Choose a feasible candidate or revise intent")
    trial = s["trials"][idx - 1]
    intent = s["intent"]
    if trial.get("rollback"):
        ref = current(read, ORG, s["sources"][ORG]).get("reference")
        if not ref or not ref["restore"]:
            raise ToolError("rollback", "Restoration not authorized")
        if trial == ref.get("original"):
            intent = ref["original"]["approved_intent"]
        elif ref["intent"] == trial.get("approved_intent") and trial["plan"] == ref["trial"]["plan"]:
            intent = ref["intent"]
        else:
            raise ToolError("rollback", "Restoration must match the authorized original")
    plan = trial["plan"]
    problem = current(read, BRIEF)["problem"]
    check = measure(problem, intent, plan)
    if check["errors"] or summary(check) != trial["metrics"]:
        raise ToolError("changed_geometry", "Recheck constraints and candidate measurements")
    if "centres" in s["intent"]:
        from layout_engine.use import inspect

        usage, routes = inspect(problem, intent, plan)
        if usage["errors"] or usage != trial.get("usage"):
            raise ToolError("changed_use", "Recheck actual journeys")
        if "proof" in trial:
            from layout_engine.coordination import audit

            if trial["proof"] != audit(problem, intent, plan, routes):
                raise ToolError("changed_proof", "Boundary or access evidence is no longer current")
            if problem.get("whole_design") and trial["proof"]["mismatches"]:
                raise ToolError(
                    "arrival_mismatch",
                    "Rework the entry faces, keep targets: " + str(trial["proof"]["mismatches"]),
                )
    if intent.get("version")=="traffic/1":
        from .traffic_claims import assertions,commitments
        assertions(args["decision"],intent["graph"],plan)
        commitments(intent,check)
    delta = {}
    if s["edit"]:
        old = f["plan"]
        g = s["editable"]
        try:
            moved = redesign_check(problem, old, plan, g)
        except Conflict as exc:
            raise ToolError("scope_violation", str(exc)) from exc
        delta = dict(
            base=s["base"],
            edit=s["edit"],
            group=g,
            frozen=protected(old, g),
            moved=moved,
            previous=geometry_id(old),
        )
    receipt = dict(
        study_revision=args["study_revision"],
        candidate=idx,
        geometry_sha256=geometry_id(plan),
        assessment_sha256=fingerprint(check),
    )
    return make(
        s["sources"],
        schema_version=4 if intent.get("version")=="traffic/1" else 3,
        plan=plan,
        intent=intent,
        decision=args["decision"],
        change=delta,
        delivery=receipt,
    )


def verified(read, revision):
    floor = current(read, FLOOR, revision)
    check = measure(current(read, BRIEF)["problem"], floor["intent"], floor["plan"])
    if (
        check["errors"]
        or check["plan_id"] != floor["delivery"]["geometry_sha256"]
        or fingerprint(check) != floor["delivery"]["assessment_sha256"]
    ):
        raise ToolError("not_verified", "Geometry or measurement no longer matches. Recheck inputs.")
    return floor, check


def handoff(store):
    n = store.read([FLOOR])[FLOOR][0]
    floor, check = verified(store.read, n)
    archive = store.read_revision(STUDY, floor["delivery"]["study_revision"])
    index = floor["delivery"]["candidate"] - 1
    trials = archive[0]["trials"] if archive else []
    if not 0 <= index < len(trials) or trials[index]["errors"] or trials[index].get("plan") != floor["plan"]:
        raise ToolError("missing_source", "Selected trial not found or differs from plan")
    return dict(floor_revision=n, floor=floor, check=check)


def artifact(keys):
    def validate(value, read):
        for key, n in value["sources"].items():
            if read([key])[key][0] != n:
                raise ToolError("stale_source", key)

    return Artifact(
        {
            "type": "object",
            "required": ["engine", "sources", "decision", *keys],
            "properties": {
                "engine": {"const": "independent"},
                "sources": {"type": "object", "additionalProperties": POS},
            },
        },
        validate,
        lambda v: list(v.get("sources", {}).items()),
    )


ARTIFACTS = {
    BRIEF: artifact(["problem", "sharing", "waiting"]),
    ORG: artifact(["intent"]),
    STUDY: artifact(["intent", "trials"]),
    FLOOR: artifact(["intent", "plan", "delivery"]),
    EDIT: artifact(["intent", "group", "base"]),
}


def number(lo, hi):
    return dict(type="number", minimum=lo, maximum=hi)


FREE_CONTROL = object_schema(
    order=seq({"type": "string"}, 1, 8),
    breadth=number(20, 70),
    link=number(2.4, 5),
    pitch=number(6, 9),
    depth=number(3.2, 6.3),
    weight=number(0, 8),
)
GENERATE = Tool(
    "study_ground_floor",
    "Generate one to three geometric alternatives from current intent. "
    "Control order lists every group name once starting at first. breadth targets building width, link sizes optional connections, pitch column spacing, depth room depth (m), weight "
    "penalizes long frontages. edit_revision=0 only for new design.",
    object_schema(
        **BASE,
        organization_revision=POS,
        edit_revision=REVISION,
        controls=seq(FREE_CONTROL, 1, 3),
    ),
    generate,
    publishes=STUDY,
)
SELECT = Tool(
    "select_ground_floor",
    "Publish a verified candidate by index and explain the tradeoff.",
    object_schema(**BASE, study_revision=POS, candidate=POS),
    select,
    publishes=FLOOR,
)


def tools(store):
    from .commission_input import bind

    if (store.read(["project"])["project"][1] or {}).get("spatial"):
        from .spatial_design import tools as spatial_tools

        return spatial_tools(store)
    return bind(store, PROGRAM), ORGANIZE, EDIT_GROUP, GENERATE, SELECT
