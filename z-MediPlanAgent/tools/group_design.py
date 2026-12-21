"""Transactional handoff from the spatial decisions to verified plans and review reports."""

from core.artifacts import Artifact
from core.tools import Tool, ToolError, REVISION, SHORT_TEXT, object_schema
from layout_engine import measure, Conflict
from layout_engine.quality import profile, usage
from layout_engine.review import fingerprint, geometry_id, protected
from layout_engine.study import study, summary, internal_edges, redesign_check
from .group_brief import (
    BASE,
    POS,
    BRIEF,
    ORG,
    EDIT,
    STUDY,
    FLOOR,
    REPORT,
    PROGRAM,
    ORGANIZE,
    EDIT_GROUP,
    current,
    make,
    base_review,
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
        base_review(read, ref["base"], ref["report"])
        f = current(read, FLOOR)
        if ref["sources"] != sources or geometry_id(f["plan"]) != ref["before"]:
            raise ToolError("stale_edit", "Recheck source, report and edit revisions")
        intent = ref["intent"]
        previous, group = f["plan"], ref["group"]
    elif floor_rev and read([FLOOR])[FLOOR][1].get("sources") == sources:
        raise ToolError("protect_current", "Use a reviewed edit to revise this plan")
    controls = []
    for control in args["controls"]:
        if "secondary" in intent and "order" not in control:
            order = sorted([g["name"] for g in intent["groups"]], key=lambda g: g != intent["first"])
            control = dict(
                order=order,
                breadth=45,
                link=control["street"],
                **{k: control[k] for k in ("depth", "weight", "pitch")},
            )
        controls.append(control)
    trials = study(problem, intent, controls, previous, group)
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
            row.update({k: metrics[k] for k in ["net", "footprint", "traffic_ratio", "issues"]})
            row["mean_m"] = {k: v["mean"] for k, v in metrics["indoor"].items()}
            row["stacks"] = t["plan"]["frame"]["stacks"]
            if t["plan"].get("assembly"):
                row["architecture"] = profile(t["plan"])
        rows.append(row)
    return rows


def select(args, read):
    s = current(read, STUDY, args["study_revision"])
    if args["expected_revision"] != s["base"]:
        raise ToolError("floor_changed", "Study predates the latest publication")
    if s["edit"]:
        e = current(read, EDIT, s["edit"])
        f, _ = base_review(read, e["base"], e["report"])
        if e["intent"] != s["intent"]:
            raise ToolError("stale_edit", "Changed proposal")
    idx = args["candidate"]
    if idx > len(s["trials"]) or s["trials"][idx - 1]["errors"]:
        raise ToolError("invalid_candidate", "Choose a measured feasible candidate or revise intent")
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
            report=e["report"],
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
    if check["errors"] or fingerprint(check) != floor["delivery"]["assessment_sha256"]:
        raise ToolError("not_verified", "Geometry or measurement no longer matches. Recheck inputs.")
    return floor, check


def review(args, read):
    rev = args["floor_revision"]
    f, check = verified(read, rev)
    target = f["intent"]["first"]
    prev = {}
    if f["change"] and f["change"]["report"]:
        r = read([REPORT])[REPORT]
        if r[0] != f["change"]["report"] or r[1]["check"]["plan_id"] != f["change"]["previous"]:
            raise ToolError("wrong_baseline", "Compare against the reviewed previous floor")
        old = r[1]["check"]
        if [(x["id"], x["stops"]) for x in old["routes"]] != [(x["id"], x["stops"]) for x in check["routes"]]:
            raise ToolError("not_comparable", "Changed route obligations")
        prev = summary(old)
    return make(
        {**f["sources"], FLOOR: rev},
        check=check,
        target=target,
        previous=prev,
        decision=args["decision"],
        feedback=args["feedback"],
        owner=args["owner"],
        outcome="open" if any(check["issues"].values()) else "measured_only",
        unverified=["消防", "无障碍", "医疗工艺", "感染控制", "结构承载", "设备与门扇净空"],
    )


def preview(store, args):
    floor, check = verified(store.read, args["revision"])
    group = floor["intent"]["first"]
    plan = floor["plan"]
    wing = next(p for p in plan["parts"] if p["group"] == group)
    return dict(
        **summary(check),
        revision=args["revision"],
        assessment_sha256=fingerprint(check),
        group=group,
        architecture=profile(plan),
        usage=usage(current(store.read, BRIEF)["problem"], plan, check),
        arrival_cells=wing["boxes"],
        access=internal_edges(plan, group),
        entries=plan["entries"],
        worst=[
            dict(id=k["id"], m=k["indoor"], stops=k["stops"])
            for k in sorted(check["routes"], key=lambda x: -x["indoor"])[:2]
        ],
    )


def handoff(store, revision=None):
    number, _, stale = store.describe([REPORT])[REPORT]
    if revision is None and (not number or stale):
        report = None
        n = store.read([FLOOR])[FLOOR][0]
    else:
        report = current(store.read, REPORT, revision)
        n = report["sources"][FLOOR]
    floor, check = verified(store.read, n)
    archive = store.read_revision(STUDY, floor["delivery"]["study_revision"])
    if not archive or archive[0]["trials"][floor["delivery"]["candidate"] - 1].get("plan") != floor["plan"]:
        raise ToolError("missing_source", "Selected trial not found or differs from plan")
    if report is None:
        return dict(floor_revision=n, floor=floor, check=check, review=None)
    if check != report["check"]:
        raise ToolError("mismatch", "Report does not match current plan")
    return dict(floor_revision=n, floor=floor, review=report)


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
    EDIT: artifact(["intent", "group", "report", "base"]),
    REPORT: artifact(["check", "feedback", "target"]),
}


def number(lo, hi):
    return dict(type="number", minimum=lo, maximum=hi)


CONTROL = object_schema(
    street=number(3.6, 7.2), pitch=number(6, 9), depth=number(3.2, 6.3), weight=number(0, 8)
)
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
    "Generate one to three measured alternatives from current intent. "
    "Control order lists every group name once starting at first. breadth targets building width, link sizes optional connections, pitch column spacing, depth room depth (m), weight "
    "penalizes long frontages. edit_revision=0 only for new design.",
    object_schema(
        **BASE,
        organization_revision=POS,
        edit_revision=REVISION,
        controls=seq({"oneOf": [FREE_CONTROL, CONTROL]}, 1, 3),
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
REVIEW = Tool(
    "review_floor_layout",
    "Issue independent audit after reading actual measurements. "
    "Locate problems in the whole design, indicate impact, accountable role and proposed retest.",
    object_schema(
        **BASE,
        floor_revision=POS,
        feedback=SHORT_TEXT,
        owner={"enum": ["layout", "topology", "analyst", "lead"]},
    ),
    review,
    publishes=REPORT,
)
INSPECT = "inspect_ground_study"
MEASURE = "measure_floor_layout"


def tools(store):
    from .commission_input import bind

    def inspect(args):
        s = current(store.read, STUDY, args["study_revision"])
        return dict(comparison=comparison(s), group=s["editable"])

    return (
        bind(store, PROGRAM),
        ORGANIZE,
        EDIT_GROUP,
        GENERATE,
        SELECT,
        REVIEW,
        Tool(
            INSPECT,
            "Read all candidates and rejected trials before selection.",
            object_schema(study_revision=POS),
            inspect,
        ),
        Tool(
            MEASURE,
            "Recompute current geometry, route coverage and entrance details independently.",
            object_schema(revision=POS),
            lambda args: preview(store, args),
        ),
    )
