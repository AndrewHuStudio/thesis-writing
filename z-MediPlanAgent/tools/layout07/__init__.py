"""Advisory geometry research. Only Topology can adopt an option. Rebuild every opening afterwards."""

from time import perf_counter
from core.artifacts import Artifact
from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema
from tools.layout_contract import POSITIVE_REVISION, require_current, TOPOLOGY_KEY
from tools.layout_geometry.audit import fingerprint
from tools.layout_tools import PIN, DECISION, STUDY_KEY, add
from tools.spatial_topology import COLLECTIONS
from .units import PRIOR, programme
from .assembly import search as search_single_entry, improve
from .court import courtyards
from .proposal import assess_trial, generate, revise, instance_plan

KEY = "layout_options"
SOURCE = dict(project_revision=POSITIVE_REVISION, brief_revision=POSITIVE_REVISION)
OPTIONS = Artifact(
    object_schema(
        **SOURCE,
        decision=DECISION,
        alternatives={"type": "array"},
        comparison={"type": "array"},
        journal={"type": "object"},
        source_sha256=SHORT_TEXT
    ),
    dependencies=lambda r: [("project", r["project_revision"]), ("design_brief", r["brief_revision"])],
)


def value(m):
    """Trial preference in equivalent metres. Publish component scores, not just the scalar."""
    return round(base_cost(m) + 0.65 * (m["extended"]["median_m"] if m.get("extended") else 0), 3)


def base_cost(m):
    return round(
        m["longest_m"]
        + 0.5 * m["median_m"]
        + 120 * m["traffic_share"]
        + 1.5 * m["exterior_approach_m"]
        + 2 * max(0, m["void"] - m.get("court_m2", 0))
        + 6 * m["equipment_failed"]
        + 1.5 * max(0, m["worst_hall_aspect"] - 3)
        + 1.2 * (m["clinics"] - m["external_clinics"]),
        3,
    )


def sources(args, read):
    data = read(["project", "design_brief"])
    project = require_current(data, "project", args["project_revision"])
    brief = require_current(data, "design_brief", args["brief_revision"])
    if brief["project_revision"] != args["project_revision"]:
        raise ToolError("stale_dependency", "Use a brief based on the current project")
    return project, brief


def explore(args, read):
    start = perf_counter()
    project, brief = sources(args, read)
    pins = {k: args[k] for k in SOURCE}
    if project.get("joint_program", {}).get("engine") == "district":
        if project["joint_program"].get("generator") == "layout09":
            from tools.layout09.search import explore as explore_whole
            return explore_whole(project, brief, pins, args["decision"])
        if project["joint_program"].get("generator") == "layout08":
            from tools.layout08.search import explore as explore_2d
            return explore_2d(project, brief, pins, args["decision"])
        from .search import districts
        result = districts(project, brief, pins, args["decision"])
        if args.get("expected_revision", 0) and pins["brief_revision"] > 1:
            from .revision import try_local
            try_local(result, read, project, brief, pins)
        return result
    entry, rooms, groups = programme(project, brief)
    log = dict(tested=0, rejected=[], attempts=[], prior=PRIOR)
    pool, context = search_single_entry(project, entry, groups, rooms, PRIOR, log)
    eligible = []

    # Different graph families get a turn before spending more budget inside the best family.
    def rank(item):
        key, t = item
        return (
            t.score
            - 2 * key[1]
            - PRIOR["counts"]["loop"] / PRIOR["counts"]["drawings"] * (key[0] == "联通")
        )

    pending = sorted(pool, key=rank)
    used = set()
    tested = []
    reruns = None
    rings = None
    while len(log["attempts"]) < 16 and len(eligible) < 12:
        feedback = None
        if reruns is None and pending and len(eligible) < 8:
            j = next((i for i, (key, t) in enumerate(pending) if key[:2] not in used), 0)
            family, trial = pending.pop(j)
            used.add(family[:2])
        elif reruns is None and tested:
            parent, measure = min(tested, key=lambda r: base_cost(r[1]))
            reruns = list(improve(parent, entry, context, rooms, groups, measure, PRIOR, log))
            continue
        elif reruns:
            trial, feedback = reruns.pop(0)
            family = ("服务反馈", True)
        else:
            if rings is None:
                rings = list(courtyards(project, context, entry, groups, rooms, PRIOR, log))
            if not rings:
                break
            trial, feedback = rings.pop(0)
            family = ("围院", bool(trial.moved))
        attempt = dict(
            family=list(family), estimate=round(trial.score, 3), units=[u.key for u in trial.units]
        )
        if family[0] == "围院":
            attempt["court"] = feedback
        elif feedback:
            attempt["rerun"] = feedback
        log["attempts"].append(attempt)
        if any(t.shapes == trial.shapes and t.links == trial.links for t, _ in tested):
            attempt["status"] = "already_measured"
            continue
        try:
            record, issues = assess_trial(project, brief, pins, trial, entry, rooms)
        except ToolError as exc:
            attempt.update(status=exc.code, error=str(exc))
            continue
        if not record:
            attempt.update(status="rejected", issues=issues)
            continue
        m = record["metrics"]
        if family[0] == "围院":
            from shapely import Polygon

            m["court_m2"] = round(sum(Polygon(q).area for q in trial.shapes["main"].interiors), 3)
        m.update(candidate=len(eligible) + 1, cost=value(m))
        if eligible:
            ref = eligible[0]["metrics"]
            m["delta_from_first"] = {
                k: round(m[k] - ref[k], 4)
                for k in ("longest_m", "traffic_share", "cycles", "external_clinics", "worst_hall_aspect")
            }
        attempt.update(status="eligible", candidate=m["candidate"])
        eligible.append(record)
        tested.append((trial, m))
    comparison = sorted([r["metrics"] for r in eligible], key=lambda m: m["cost"])
    log["elapsed_s"] = round(perf_counter() - start, 3)
    return dict(
        **pins,
        source_sha256=fingerprint([project, brief]),
        decision=args["decision"],
        alternatives=eligible,
        comparison=comparison,
        journal=log
    )


def select(args, read):
    options = require_current(read([KEY]), KEY, args["options_revision"])
    p, b = sources(options, read)
    if options["brief_revision"] != args["brief_revision"] or options["source_sha256"] != fingerprint(
        [p, b]
    ):
        raise ToolError("stale_dependency", "Recompute proposals with the current brief and site")
    index = args["candidate"] - 1
    if not 0 <= index < len(options["alternatives"]):
        raise ToolError("unknown_candidate", "Use an eligible option number")
    return options["alternatives"][index]


def same_organization(topo, patch):
    if topo["open_questions"] or any(
        {r["id"]: r for r in topo[k]} != {r["id"]: r for r in patch[k]} for k in COLLECTIONS if k != "basis"
    ):
        return False
    return topo["instance_plan"] == instance_plan(patch, topo["instances"]) and topo["basis"] == [
        patch["basis"][0] | {"statement": topo["basis"][0]["statement"]}
    ]


def adopt(args, read):
    chosen = select(args, read)
    _, old = read([TOPOLOGY_KEY])[TOPOLOGY_KEY]
    if old:
        # Never displace unrelated hard conditions, explicit circulation or new professional judgments.
        options = read([KEY])[KEY][1]
        from .revision import guarded_revision
        related = old["brief_revision"] == args["brief_revision"] and any(
            same_organization(old, r["patch"]) for r in options["alternatives"]
        )
        if [r["id"] for r in old["basis"]] != ["organization"] or (
            not related and not guarded_revision(chosen, old, read)
        ):
            raise ToolError(
                "unsupported", "Reconcile existing design constraints with full Topology revision"
            )
    return revise(chosen["patch"], old or {}, args["decision"], args["brief_revision"], read)


def realize(args, read):
    proposal = select(args, read)
    topo = require_current(read([TOPOLOGY_KEY]), TOPOLOGY_KEY, args["topology_revision"])
    if not same_organization(topo, proposal["patch"]):
        raise ToolError("different_topology", "Ask Topology to approve this exact organization first")
    _, old = read([STUDY_KEY])[STUDY_KEY]
    snapshot, request, project, layout, moves = generate(read, args, proposal)
    same = old and all(old.get(k) == v for k, v in request.items())
    study = old if same else request | dict(alternatives=[])
    if len(study["alternatives"]) >= 8:
        raise ToolError("study_limit", "Inspect current study")
    if any(r["layout"] == layout for r in study["alternatives"]):
        raise ToolError("repeated_design", "Inspect the matching study candidate")
    options = dict(strategy="joint", criteria=project.get("layout_criteria", []))
    details = dict(
        status="generated",
        options_revision=args["options_revision"],
        option=args["candidate"],
        moved_openings=moves,
        trial=proposal["metrics"],
    )
    return add(snapshot, study, args, options, layout, details)


COMMON = dict(expected_revision=REVISION, decision=DECISION)
PICK = dict(options_revision=POSITIVE_REVISION, candidate=POSITIVE_REVISION)
EXPLORE = Tool(
    "explore_layout_options",
    "Study alternative organizations on the project joint_program and current brief, before committing any "
    "topology. Default 2-3 waiting units and one approach. For joint_program.engine=district use named "
    "catchments and 1-3 role-specific approaches. Set joint_program.generator=layout08 for "
    "experimental two-dimensional room cuts, or layout09 for joint perimeter and service planning. "
    "Read comparison and journal.",
    object_schema(**COMMON, **SOURCE),
    explore,
    publishes=KEY,
)
ADOPT = Tool(
    "adopt_layout_option",
    "Topology decision after checking clinical constraints, trial metrics and service paths. Use the selected "
    "candidate number in layout_options. Publish a v4 topology with current instance identities.",
    object_schema(**COMMON, **PICK, brief_revision=POSITIVE_REVISION),
    adopt,
    publishes=TOPOLOGY_KEY,
)
REALIZE = Tool(
    "realize_layout_option",
    "Rebuild the selected layout_options candidate against the adopted current topology, including doors "
    "and independent checks. Then inspect_layout, publish_floor_layout and measure_floor_layout.",
    object_schema(**COMMON, **PIN, **PICK),
    realize,
    publishes=STUDY_KEY,
)
