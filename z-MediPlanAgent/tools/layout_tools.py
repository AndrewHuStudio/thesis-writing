"""Store-backed design alternatives, measurement and controlled delivery."""

from time import perf_counter

from core.artifacts import Artifact
from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema
from tools.design_brief import IDENTIFIER, entries
from tools.design_issues import feedback_tools, issue_records
from tools.layout_contract import (
    CURRENT_KEYS,
    FLOOR_LAYOUT,
    INPUT_FIELDS,
    LAYOUT_KEY,
    POSITIVE_REVISION,
    TOPOLOGY_KEY,
    layout_dependencies,
    require_current,
)
from tools.layout_design import Snapshot, generate, project_input
from tools.layout_units import service_project
from tools.layout_geometry.audit import fingerprint
from tools.layout_geometry.criteria import RULE
from tools.layout_quality import METHOD, assess, measure, equipment_checks
from tools.layout_use import room_witnesses
from tools.layout_organization import alternatives
from tools.layout_journeys import service, recommend, ORDER

STUDY_KEY = "layout_study"
PIN = {key: POSITIVE_REVISION for key in ("brief_revision", "topology_revision", "project_revision")}
CHOICE = dict(study_revision=POSITIVE_REVISION, candidate=POSITIVE_REVISION)
DECISION = SHORT_TEXT | {"maxLength": 600}
PARAMETERS = object_schema(
    expected_revision=REVISION,
    **PIN,
    strategy={"enum": ["auto", "balanced", "spine", "compact", "frontage", "organize"]},
    decision=DECISION,
)
PARAMETERS["properties"].update(
    depth_mm={"type": "integer", "minimum": 3500, "maximum": 6500},
    reverse={"type": "boolean"},
    bend={"type": "boolean"},
    schedule_requirements=entries(IDENTIFIER)
    | {
        "uniqueItems": True,
        "description": "Only IDs of pure schedule rows. Free text also requires a project-reviewed digest. "
        "Verifies exact room coverage, counts and measured unit areas.",
    },
    criteria=entries(RULE) | {"maxItems": 48},
)
STUDY = Artifact(
    object_schema(
        **INPUT_FIELDS,
        alternatives=entries(
            object_schema(
                options={"type": "object"},
                decision=DECISION,
                details={"type": "object"},
                layout={"anyOf": [FLOOR_LAYOUT.schema, {"type": "null"}]},
                assessment={"type": ["object", "null"]},
            ),
            1,
        )
        | {"maxItems": 8},
    ),
    dependencies=layout_dependencies,
)


def add(snapshot, study, args, options, layout, details):
    started = perf_counter()
    assessment = assess(snapshot, layout, options["criteria"]) if layout else None
    if layout:
        project = service_project(snapshot.rows["project"][1], snapshot.rows["design_brief"][1])
        if project.get("waiting_units"):
            details = details | {"service": service(layout, assessment, project)}
        details = details | {"assessment_s": perf_counter() - started}
    row = dict(
        decision=args["decision"], options=options, details=details, layout=layout, assessment=assessment
    )
    return study | {"alternatives": [*study["alternatives"], row]}


def effective_options(options):
    method = options["strategy"]
    keys = [method, options["criteria"]]
    if method in ("spine", "balanced", "auto"):
        keys.extend([options.get("depth_mm", 4500), options.get("reverse", False)])
    if method in ("auto", "compact", "frontage"):
        keys.append(options.get("bend", False))
    return keys


def generate_study(args, read):
    snapshot = Snapshot(read)
    request, prepared, project = project_input(snapshot, args)
    _, previous = read([STUDY_KEY])[STUDY_KEY]
    same = previous and all(previous[k] == request[k] for k in request)
    study = previous if same else request | {"alternatives": []}
    if len(study["alternatives"]) >= 8:
        raise ToolError(
            "study_limit",
            "Inspect the eight measured alternatives or return the unresolved constraints",
            retry_unchanged=False,
        )
    options = {k: args[k] for k in ("strategy", "depth_mm", "reverse", "bend") if k in args}
    options["criteria"] = [*project.get("layout_criteria", []), *args.get("criteria", [])]
    for key in args.get("schedule_requirements", []):
        options["criteria"].append({"schedule_requirement": key})
    for idx, row in enumerate(study["alternatives"], 1):
        if effective_options(row["options"]) == effective_options(options) or row["details"]["status"] in (
            "area_conflict",
            "missing_input",
            "topology_conflict",
        ):
            raise ToolError(
                "repeated_design", f"Inspect candidate {idx} or change its inputs", retry_unchanged=False
            )
    if options["strategy"] == "organize":
        choices, search = alternatives(prepared, project, min(3, 8 - len(study["alternatives"])))
        if not choices:
            return add(snapshot, study, args, options, None, search)
        for i, (layout, details) in enumerate(choices):
            if i == 0:
                details.update(search=search, solve_s=search["solve_s"])
            study = add(snapshot, study, args, options, layout, details)
        return study
    started = perf_counter()
    layout, details = generate(snapshot, request, prepared, options)
    details["solve_s"] = perf_counter() - started
    return add(snapshot, study, args, options, layout, details)


def select(read, args):
    study = require_current(read([STUDY_KEY]), STUDY_KEY, args["study_revision"])
    if args["candidate"] > len(study["alternatives"]):
        raise ToolError("unknown_candidate", "Inspect the current layout_study for available numbers")
    row = study["alternatives"][args["candidate"] - 1]
    if not row["layout"]:
        raise ToolError("missing_geometry", "This attempt has diagnostics only")
    return study, row


def repair(args, read):
    study, row = select(read, args | {"study_revision": args["expected_revision"]})
    if len(study["alternatives"]) >= 8:
        raise ToolError(
            "study_limit", "Eight alternatives recorded. Inspect or hand off to Lead.", retry_unchanged=False
        )
    audit = row["assessment"]["audit"]
    updated, _, changes = room_witnesses(row["layout"], {r["id"]: r["type"] for r in audit["spaces"]}, True)
    if not changes or any(
        updated == r["layout"] and row["options"]["criteria"] == r["options"]["criteria"]
        for r in study["alternatives"]
    ):
        raise ToolError(
            "no_changes",
            "No new fitting door offsets on the available walls. Change global strategy.",
            retry_unchanged=False,
        )
    options = dict(strategy="local", parent=args["candidate"], criteria=row["options"]["criteria"])
    return add(
        Snapshot(read), study, args, options, updated, {"status": "revised", "moved_openings": changes}
    )


def publish(args, read):
    _, row = select(read, args)
    layout = row["layout"]
    result = assess(Snapshot(read), layout, row["options"]["criteria"])
    if not result["summary"]["eligible"] or fingerprint(result) != fingerprint(row["assessment"]):
        raise ToolError(
            "not_deliverable", "Inspect the candidate and resolve failed or unverified conditions first"
        )
    if "service" in row["details"]:
        source = read(["project", "design_brief"])
        project = service_project(source["project"][1], source["design_brief"][1])
        actual = service(layout, result, project)
        if actual["complete"] != actual["requested"] or fingerprint(actual) != fingerprint(
            row["details"]["service"]
        ):
            raise ToolError("not_deliverable", "Recheck the assigned entrance, waiting and return journeys")
    return layout | {
        "delivery": {k: args[k] for k in (*CHOICE, "decision")}
        | {
            "geometry_sha256": fingerprint(layout),
            "assessment_sha256": fingerprint(result),
            "method": METHOD,
            "criteria": row["options"]["criteria"],
            "checks": result["summary"],
        }
    }


def inspect(store, args):
    rev, study, stale = store.describe([STUDY_KEY])[STUDY_KEY]
    if stale or not rev or rev != args["study_revision"]:
        raise ToolError("stale_dependency", f"Inspect current study only, latest revision {rev}")
    choices = []
    preferred, differences = recommend(study["alternatives"])
    for index, row in enumerate(study["alternatives"], 1):
        choice = {
            "candidate": index,
            "strategy": row["options"]["strategy"],
            "decision": row["decision"][:150],
        }
        if result := row["assessment"]:
            summary = result["summary"]
            choice.update(
                summary, geometry_sha256=fingerprint(row["layout"]), assessment_sha256=fingerprint(result)
            )
            choice["blocks"] = summary["blocks"][:6]
            if data := row["details"].get("service"):
                choice["organization"] = row["details"].get("organization", choice["strategy"])
                choice["service"] = {k: data[k] for k in (*ORDER, "complete", "requested")}
                choice["comparison"] = differences.get(index, "not_qualified")
                if data["complete"] != data["requested"]:
                    choice["eligible"] = False
                    choice["blocks"].append(
                        ["missing_service_journey", [x["clinic"] for x in data["records"] if "reason" in x]]
                    )
            if any(block[0] == "consultation_furniture" for block in summary["blocks"]):
                types = {r["id"]: r["type"] for r in result["audit"]["spaces"]}
                _, _, offsets = room_witnesses(row["layout"], types, move=True)
                choice["available_local_offsets"] = len(offsets)
                choice["single_door_probe"] = (
                    "Needs 3.35m frontage and 4.2m depth. Try local repair if dimensions fit."
                )
                choice["consultation_sizes_m"] = sorted(
                    set(
                        (round(r["enclosing_short_m"], 3), round(r["enclosing_long_m"], 3))
                        for r in result["audit"]["spaces"]
                        if r["type"] == "consultation" and r["status"] == "measured"
                    )
                )[:6]
            choice["unmapped"] = [
                {
                    "kind": r["kind"],
                    "id": r["source_record"]["id"],
                    "description": r["source_record"]["description"][:130],
                }
                for r in result["audit"]["professional_text"]
                if r["source_record"]["priority"] in ("hard", "required")
                and not r["mapped_rule_ids"]
                and r["status"] == "text_requires_professional_review"
            ][:4]
        else:
            choice.update(
                {k: v for k, v in row["details"].items() if k not in ("regions", "routing")}, eligible=False
            )
        choices.append(choice)
    result = {"study_revision": rev, "alternatives": choices}
    if preferred:
        result.update(recommended=preferred, comparison_order=list(ORDER))
    return result


def verify_current(store, args):
    state = store.describe([*CURRENT_KEYS, LAYOUT_KEY])
    rev, floor, stale = state[LAYOUT_KEY]
    if rev != args["revision"] or stale:
        raise ToolError("stale_dependency", f"Measure current floor only, latest revision {rev}")
    if floor and floor.get("schema_version") == 2:
        from tools.layout18.formal import remeasure

        measured = remeasure(store.read, floor)["layout"]
        binding = floor["delivery"]
        return dict(revision=rev, sources=floor["sources"], eligible=True,
                    study_revision=binding["study_revision"], restored_from=binding.get("restored_from"),
                    plan_metrics={k: measured[k] for k in ("collisions", "outside_m2", "fixed_overlap_m2",
                                                           "reachable", "area_error", "footprint_m2") if k in measured},
                    geometry_sha256=binding["geometry_sha256"], assessment_sha256=binding["assessment_sha256"])
    snapshot = Snapshot(lambda keys: {k: state[k][:2] for k in keys})
    result = measure(snapshot, floor)
    extra = {}
    project = service_project(state["project"][1], state["design_brief"][1])
    if project.get("waiting_units"):
        measured = service(floor, result, project)
        if measured["complete"] != measured["requested"]:
            raise ToolError("missing_service_journey", "Not all designated journeys have a measured return")
        extra["service"] = {k: measured[k] for k in (*ORDER, "complete", "requested")}
        extra["service_sha256"] = fingerprint(measured)
    return {
        **extra,
        "revision": rev,
        "sources": dict(layout_dependencies(floor)),
        "assessment_sha256": fingerprint(result),
        "geometry_sha256": floor["delivery"]["geometry_sha256"],
        **result["summary"],
        "equipment_probes": {key: row["status"] for key, row in equipment_checks(floor, result).items()},
    }


def verify_issue(args, current, read):
    if args["outcome"] == "resolved":
        if LAYOUT_KEY not in current:
            raise ToolError("missing_recheck", "Include the current delivered floor in the recheck")
        issue = issue_records(read)[args["issue_id"]]
        original = {ref["key"]: ref["revision"] for ref in issue["artifact_refs"]}
        target = "design_brief" if issue["suggested_agent"] == "analyst" else TOPOLOGY_KEY
        if target in original:
            revision, value = current[target]
            if revision <= original[target]:
                raise ToolError("unchanged_issue_sources", f"Await a revision of {target}")
            if target == "design_brief" and not any(
                row["issue_id"] == issue["issue_id"] and row["artifact_refs"] == issue["artifact_refs"]
                for row in value.get("revision_feedback", [])
            ):
                raise ToolError(
                    "missing_response", "Require the Analyst response to this version of the issue"
                )
        measure(Snapshot(read), current[LAYOUT_KEY][1])


REPORT, VERIFY = feedback_tools(
    agent="layout",
    suggested_agents=("analyst", "topology"),
    source_keys=(*CURRENT_KEYS, STUDY_KEY, LAYOUT_KEY),
    verify=verify_issue,
    report_name="report_layout_issue",
    verify_name="verify_layout_issue",
)

GENERATE = Tool(
    "generate_layout",
    "Create a measured study from project.layout_site and pinned ready sources. "
    "For 2-3 waiting_units use organize: one trunk, each matching local corridor linked directly or via its "
    "own waiting hall, terminal rooms on that corridor, 1-2 entrances (optional foyer). Compares up to three "
    "site allocations in one study revision. No depth/bend/reverse parameters. Inspect recommended and journey metrics. "
    "expected_revision refers to layout_study. balanced allocates rooms to both faces then tries spine. auto also tries contact embedding. "
    "spine takes depth_mm (4500 default), reverse. For a single-door consultation test use depth >=4200 mm and frontage >=3350 mm. compact/frontage use 500 mm contact grid, optional bend. "
    "Map pure room-list restatements via schedule_requirements. Use criteria only for faithful numeric mappings of explicit source records. Inspect after publication.",
    PARAMETERS,
    generate_study,
    publishes=STUDY_KEY,
)
REPAIR = Tool(
    "revise_layout",
    "Reposition consultation openings on shared walls for furniture, preserve other geometry "
    "and remeasure. expected_revision is the current layout_study revision. Select 1-based candidate.",
    object_schema(expected_revision=REVISION, candidate=POSITIVE_REVISION, decision=DECISION),
    repair,
    publishes=STUDY_KEY,
)
PUBLISH = Tool(
    "publish_floor_layout",
    "Deliver an inspected eligible candidate, rerunning checks. expected_revision is "
    "the floor_layout revision, even if stale. Give the reason for selection.",
    object_schema(expected_revision=REVISION, **CHOICE, decision=DECISION),
    publish,
    publishes=LAYOUT_KEY,
)
INSPECT = "inspect_layout"
MEASURE = "measure_floor_layout"
LAYOUT_TOOLS = (GENERATE, REPAIR, PUBLISH, REPORT, VERIFY)


def layout_tools(store):
    return (
        *LAYOUT_TOOLS,
        Tool(
            INSPECT,
            "Compare measured alternatives, 1-based. Inspect after every generation or local repair. For waiting_units, recommended minimizes longest and median qualified patient returns, then cross-hall distance, traffic share and approach.",
            object_schema(study_revision=POSITIVE_REVISION),
            lambda args: inspect(store, args),
        ),
        Tool(
            MEASURE,
            "Independently remeasure the delivered floor_layout revision, binding, sources and assigned waiting journeys.",
            object_schema(revision=POSITIVE_REVISION),
            lambda args: verify_current(store, args), observation=True,
        ),
    )
