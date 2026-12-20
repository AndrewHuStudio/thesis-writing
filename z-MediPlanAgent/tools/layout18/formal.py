"""Versioned ground-floor design tools on the production graph, without a research runtime."""

from copy import deepcopy
from functools import lru_cache, partial

from core.model import decode, encode

from core.artifacts import Artifact
from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema
from tools.design_brief import BRIEF_KEY, entries
from tools.layout_contract import FLOOR_LAYOUT, LAYOUT_KEY, POSITIVE_REVISION, require_current
from tools.layout_geometry.audit import fingerprint
from tools.layout17.topology import intent

ORG = "ground_organization"
STUDY = "ground_study"
PROJECT = "project"
REPORT = "floor_review_report"
MEASURE = "measure_floor_layout"
KEYS = (PROJECT, BRIEF_KEY, ORG)
OBJECT = {"type": "object"}
SOURCES = {"type": "object", "additionalProperties": POSITIVE_REVISION}
WEIGHTS = object_schema(**{k: {"type": "number", "minimum": 0.1, "maximum": 4}
                           for k in ("proximity", "concentration", "edge", "branch", "garden")}) | {"required": []}
BASE = dict(expected_revision=REVISION, decision=SHORT_TEXT)
MODES = {"enum": ["full", "gcn", "mlp", "reflect"]}


def dependencies(value):
    return list(value["sources"].items())


def checked(read, sources):
    state = read(list(sources))
    return {k: require_current(state, k, v) for k, v in sources.items()}


def approved(read, revision):
    brief = require_current(read([BRIEF_KEY]), BRIEF_KEY, revision)
    if "ground_program" not in brief:
        raise ToolError("explicit_schedule", "Use v4 instance topology for an explicit schedule")
    sources = {BRIEF_KEY: revision, PROJECT: brief["project_revision"]}
    checked(read, sources)
    return sources, brief["ground_program"]["case"]


def organize(args, read):
    sources, case = approved(read, args["brief_revision"])
    try:
        org = intent(case, args["weights"])
    except (KeyError, ValueError) as exc:
        raise ToolError("organization_failed", str(exc)) from exc
    return dict(sources=sources, decision=args["decision"], intent=org, mode=args["mode"])


def validate_organization(value, read):
    args = dict(brief_revision=value["sources"][BRIEF_KEY], weights=value["intent"]["weights"],
                mode=value["mode"], decision=value["decision"])
    if fingerprint(organize(args, read)) != fingerprint(value):
        raise ToolError("changed_intent", "Unbound entrance or service intent")


ORGANIZATION = Artifact(object_schema(sources=SOURCES, decision=SHORT_TEXT, intent=OBJECT, mode=MODES),
                        validate_organization, dependencies)
ORGANIZE = Tool(
    "organize_ground_floor",
    "Design Layout18 service groups, proposed entrances and soft spatial preferences from a ground_program. "
    "Weights 1 neutral. full uses Frequency, gcn/mlp request frozen prediction, reflect uses no learned edges.",
    object_schema(**BASE, brief_revision=POSITIVE_REVISION, weights=WEIGHTS, mode=MODES),
    organize, publishes=ORG,
)


def study(args, read):
    from .agents import package
    from .design import explore

    rev = args["organization_revision"]
    org = require_current(read([ORG]), ORG, rev)
    sources = org["sources"] | {ORG: rev}
    case = checked(read, sources)[BRIEF_KEY]["ground_program"]["case"]
    seed, count = args["seed"], args["count"]
    try:
        if "repair_report" in args:
            from .repair import eligible_repairs
            from .revisions import refine_plan, repair_targets
            state = read([REPORT, LAYOUT_KEY])
            report = require_current(state, REPORT, args["repair_report"])
            floor = require_current(state, LAYOUT_KEY, report["sources"][LAYOUT_KEY])
            if (floor.get("sources") != sources or report["planId"] != fingerprint(floor["plan"])
                    or not report.get("requests")):
                raise ToolError("invalid_repair", "Need current linked, actionable circulation findings")
            repair = repair_targets(report, report["requests"], report["sources"] | {REPORT: args["repair_report"]})
            repair = eligible_repairs(floor["plan"], repair)
            if not repair["transfers"] and not repair["lanes"]:
                raise ToolError("no_local_edit", f"No admissible local change. Keep the floor. {repair['deferred'][:5]}",
                                retry_unchanged=False)
            options = {"original": org["intent"], "repair": repair}
            results, log = refine_plan(case, options, "original", floor["plan"], report)
            seed = results[0]["plan"]["params"]["seed"]
        else:
            results, log = explore(case, mode=org["mode"], weights=org["intent"]["weights"],
                                   seed=seed, count=count, budget=6, limit=2 * count + 2)
    except ToolError:
        raise
    except (ValueError, KeyError, IndexError, OSError) as exc:
        raise ToolError("ground_design_failed", f"Check frozen model, programme or site: {exc}") from exc
    if not results:
        errors = [r.get("issues", [])[:3] for r in log["trials"][:5]]
        raise ToolError("no_verified_plan", f"No verified placement. {errors}. Return to organization or brief.")
    forms = [str(i + 1) for i in range(len(results))]
    result = package(sources, args["decision"], forms, results, seed, log)
    pred = log.get("prediction", {}).get("global")
    result["method"]["prediction"] = pred
    result["method"]["mode"] = "local_repair" if "repair_report" in args else org["mode"]
    return result


def validate_study(data, read):
    checked(read, data["sources"])
    if not len(data["plans"]) == len(data["comparison"]) == len(data["method"]["cases"]) == len(
        data["method"]["resolved"]
    ):
        raise ToolError("invalid_study", "Missing a design record for one or more alternatives")


STUDY_SPEC = Artifact(object_schema(sources=SOURCES, decision=SHORT_TEXT, method=OBJECT,
                                    plans=entries(OBJECT, 1), comparison=entries(OBJECT, 1)),
                      validate_study, dependencies)
STUDY_PARAMS = object_schema(**BASE, organization_revision=POSITIVE_REVISION, seed=REVISION,
                             count={"type": "integer", "minimum": 1, "maximum": 3})
STUDY_PARAMS["properties"]["repair_report"] = POSITIVE_REVISION
GENERATE = Tool(
    "study_ground_floor", "Generate a new Layout18 ground_study from current organization, choosing seed and "
    "candidate count. Only for a targeted revision pass repair_report, the current floor_review_report revision.",
    STUDY_PARAMS, study, publishes=STUDY,
)


def inspect(store, args):
    row = store.describe([STUDY])[STUDY]
    if row[2]:
        raise ToolError("stale_dependency", "Rebuild the study")
    data = require_current({STUDY: row[:2]}, STUDY, args["study_revision"])
    pred = data["method"]["prediction"]
    return dict(study_revision=row[0], sources=data["sources"], comparison=data["comparison"],
                prediction=pred["version"] if pred else None, seed=data["method"]["seed"],
                deferred=data["method"].get("repair", {}).get("deferred", []))


def assess(case, value, *, phase=("selection",)):
    from tools.layout17.agents import reassess

    # Only canonical Store values enter here. Preserve iteration order in the JSON input.
    # A new algorithm function or any changed version/input misses. Never cache a failed check.
    try:
        inputs = encode([case, value["case"], value["plan"], value["organization"]])
        versions = encode(value["sources"])
        return deepcopy(_measurement(reassess, phase, versions, inputs))
    except (ValueError, KeyError, IndexError) as exc:
        raise ToolError("invalid_ground_geometry", str(exc)) from exc


@lru_cache(maxsize=6)
def _measurement(algorithm, phase, versions, inputs):
    try:
        errors, metrics, _ = algorithm(*decode(inputs))
    except (ValueError, KeyError, IndexError) as exc:
        raise ToolError("invalid_ground_geometry", str(exc)) from exc
    if errors or not metrics.get("hospital", {}).get("ok"):
        raise ToolError("unverified_ground_geometry", f"Independent geometry or journey faults: {errors[:5]}")
    return metrics


def select(args, read):
    study = require_current(read([STUDY]), STUDY, args["study_revision"])
    case = checked(read, study["sources"])[BRIEF_KEY]["ground_program"]["case"]
    method = study["method"]
    if repair := method.get("repair"):
        checked(read, repair["versions"])
    i = args["candidate"] - 1
    if not 0 <= i < len(study["plans"]):
        raise ToolError("unknown_candidate", "Select an inspected candidate")
    value = dict(schema_version=2, sources=study["sources"], case=method["cases"][i],
                 plan=study["plans"][i], organization=method["resolved"][i])
    metrics = assess(case, value)
    delivery = dict(candidate=i+1, study_revision=args["study_revision"], decision=args["decision"],
                    geometry_sha256=fingerprint(value["plan"]), assessment_sha256=fingerprint(metrics),
                    method="Layout18", checks={"eligible": True}, seed=method["seed"])
    if "restored_from" in method:
        delivery["restored_from"] = method["restored_from"]
    if "repair" in method:
        delivery["repair_sources"] = method["repair"]["versions"]
    return value | {"delivery": delivery}


def validate_floor(value, read):
    if value["schema_version"] == 1:
        FLOOR_LAYOUT.validate(value, read)
        return
    if fingerprint(select(value["delivery"], read)) != fingerprint(value):
        raise ToolError("unbound_layout", "Ground floor differs from the selected candidate")


def floor_sources(value):
    return dependencies(value) if value.get("schema_version") == 2 else FLOOR_LAYOUT.dependencies(value)


FORMAL_FLOOR = Artifact({"oneOf": [FLOOR_LAYOUT.schema, object_schema(
    schema_version={"const": 2}, sources=SOURCES, case=OBJECT, plan=OBJECT, organization=OBJECT, delivery=OBJECT
)]}, validate_floor, floor_sources)
SELECT = Tool(
    "select_ground_floor", "Publish an inspected 1-based candidate from ground_study to floor_layout after "
    "independent geometric reassessment. Pass expected_revision of floor_layout.",
    object_schema(**BASE, study_revision=POSITIVE_REVISION, candidate=POSITIVE_REVISION), select, publishes=LAYOUT_KEY,
)


def remeasure(read, value, *, review_revision=None):
    current = checked(read, value["sources"])
    binding = value["delivery"]
    phase = ("review", review_revision) if review_revision is not None else ("measure", binding["study_revision"])
    metrics = assess(current[BRIEF_KEY]["ground_program"]["case"], value, phase=phase)
    if (fingerprint(metrics) != binding["assessment_sha256"]
            or fingerprint(value["plan"]) != binding["geometry_sha256"]):
        raise ToolError("unbound_layout", "Geometry or measurements changed")
    return metrics


def verified_scene(read, value, revision):
    from tools.reviewer import scene

    metrics = remeasure(read, value, review_revision=revision)
    sources = value["sources"] | {LAYOUT_KEY: revision}
    case = read([BRIEF_KEY])[BRIEF_KEY][1]["ground_program"]["case"]
    try:
        view = scene(case, value["case"], value["plan"], value["organization"], metrics,
                     candidate=value["delivery"]["candidate"], sources=sources)
    except (ValueError, KeyError) as exc:
        raise ToolError("invalid_review", str(exc)) from exc
    return view


def review(read, value, revision):
    from tools.reviewer.changes import requests

    view = verified_scene(read, value, revision)
    return view | dict(requests=requests(view), skipped=[], method="Layout18/door/1")


INSPECT = "inspect_ground_study"
RECONSIDER = "reconsider_ground_floor"


def reconsider(store, args, read):
    revision = args["floor_revision"]
    prior = store.read_revision(LAYOUT_KEY, revision)
    if not prior or prior[0].get("schema_version") != 2:
        raise ToolError("missing_floor", "Only an archived Layout18 floor in this project is supported")
    floor = prior[0]
    checked(read, floor["sources"])
    binding = floor["delivery"]
    study = store.read_revision(STUDY, binding["study_revision"])
    i = binding["candidate"] - 1
    if not study or study[0]["sources"] != floor["sources"] or study[0]["plans"][i] != floor["plan"]:
        raise ToolError("unbound_layout", "No matching historical study")
    remeasure(read, floor)
    row = study[0]["comparison"][i] | {"candidate": 1, "restored_from": revision}
    method = dict(seed=binding["seed"], mode="reconsider", prediction=None, trials=[],
                  cases=[floor["case"]], resolved=[floor["organization"]], restored_from=revision)
    return dict(sources=floor["sources"], decision=args["decision"], plans=[floor["plan"]],
                comparison=[row], method=method)


def ground_tools(store):
    restore = Tool(RECONSIDER, "Remeasure a previous floor_layout revision from this project and stage it "
                   "as one candidate for explicit reselection. expected_revision is for ground_study.",
                   object_schema(**BASE, floor_revision=POSITIVE_REVISION), partial(reconsider, store), publishes=STUDY)
    return (ORGANIZE, GENERATE, SELECT, restore,
            Tool(INSPECT, "Compare measured ground_study alternatives before adoption.",
                 object_schema(study_revision=POSITIVE_REVISION), partial(inspect, store)))
