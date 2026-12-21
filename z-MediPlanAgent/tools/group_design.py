"""Transactional handoff from the spatial decisions to verified plans."""

from core.artifacts import Artifact
from core.tools import Tool, ToolError, REVISION, object_schema
from layout_engine import measure, Conflict
from layout_engine.structure import profile
from layout_engine.validation import fingerprint, geometry_id, protected
from layout_engine.study import study, summary, redesign_check
from .group_brief import (
    BASE,
    POS,
    BRIEF,
    ORG,
    EDIT,
    STUDY,
    FLOOR,
    PROGRAM,
    ORGANIZE,
    EDIT_GROUP,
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
    trials = study(problem, intent, args["controls"], previous, group)
    return make(
        sources,
        intent=intent,
        decision=args["decision"],
        trials=trials,
        base=floor_rev,
        edit=args["edit_revision"],
        editable=group,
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
        rows.append(row)
    return rows


def select(args, read):
    s = current(read, STUDY, args["study_revision"])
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
    plan = trial["plan"]
    problem = current(read, BRIEF)["problem"]
    check = measure(problem, s["intent"], plan)
    if check["errors"] or summary(check) != trial["metrics"]:
        raise ToolError("changed_geometry", "Recheck constraints and candidate measurements")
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
        schema_version=3,
        plan=plan,
        intent=s["intent"],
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

    return bind(store, PROGRAM), ORGANIZE, EDIT_GROUP, GENERATE, SELECT
