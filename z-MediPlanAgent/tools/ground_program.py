"""Compile open departmental commissions into the ordinary versioned design brief."""

from shapely import Point

from core.artifacts import Artifact
from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema
from tools.knowledge_evidence import ADOPTED_EVIDENCE
from tools.design_brief import BRIEF_KEY
from tools.layout_contract import POSITIVE_REVISION, require_current
from tools.layout_design import polygon
from tools.layout_geometry.audit import fingerprint
from tools.layout17.topology import program

COUNT = {"type": "integer", "minimum": 1, "maximum": 12}
DEMAND = {"type": "object", "minProperties": 1, "maxProperties": 20,
          "propertyNames": {"type": "string", "minLength": 1, "maxLength": 40}, "additionalProperties": COUNT}
FIELDS = dict(departments=DEMAND, floors={"type": "integer", "minimum": 1},
              **{k: {"type": "boolean"} for k in ("pharmacy", "lab", "imaging", "acute", "inpatient")})
OPTIONS = object_schema(**FIELDS) | {"required": []}
PARAMS = object_schema(expected_revision=REVISION, project_revision=POSITIVE_REVISION, decision=SHORT_TEXT)
PARAMS["properties"].update(proposal=OPTIONS, knowledge_evidence=ADOPTED_EVIDENCE)
DIMENSION = {"type": "number", "exclusiveMinimum": 0, "maximum": 2000}
CONCEPT = object_schema(width_m=DIMENSION, depth_m=DIMENSION, setback_m=DIMENSION, basis=SHORT_TEXT)


def concept_site(values):
    w, h, s = (values[k] for k in ("width_m", "depth_m", "setback_m"))
    if 2 * s >= min(w, h):
        raise ToolError("invalid_setback", "Setback leaves no usable footprint")

    def ring(d):
        return dict(polygon=dict(exterior=[[d, d], [w-d, d], [w-d, h-d], [d, h-d]], holes=[]))

    return dict(concept_assumption=values, layout_site=dict(
        units="m", frame="XY east / north", boundary=ring(0), buildable_areas=[ring(s)],
        entrance_anchors=[dict(id="concept", role="patient", point=[w/2, 0], proposed=True)],
    ))


def propose_site(args, read):
    revision, current = read(["project"])["project"]
    proposal = {k: args[k] for k in CONCEPT["properties"]}
    if revision:
        prior = current.get("concept_assumption") if isinstance(current, dict) else None
        if (revision != args["expected_revision"] or not prior or not CONCEPT["properties"].keys() <= prior.keys()
                or current != concept_site(prior)
                or all(prior[k] == proposal[k] for k in ("width_m", "depth_m", "setback_m"))):
            raise ToolError("protected_project", "Cannot replace an existing real or unchanged project.")
    return concept_site(proposal)


def validate_site(item, read):
    if fingerprint(item) != fingerprint(concept_site(item["concept_assumption"])):
        raise ToolError("unbound_site", "Assumption dimensions and geometry differ")


PROJECT_SITE = Artifact(object_schema(concept_assumption=CONCEPT, layout_site={"type": "object"}), validate_site)
PROPOSE_SITE = Tool(
    "propose_concept_site", "Only for concept design without a real site. Start at revision 0. "
    "If the trial is undersized, resize only your previous concept with its revision. "
    "Propose a metric rectangle with uniform setbacks and one provisional south arrival. Explain the assumption.",
    object_schema(expected_revision=REVISION, **CONCEPT["properties"]), propose_site, publishes="project",
)


def compile_brief(project, version, proposal, decision, evidence=()):
    if "layout_site" not in project or "schedule" in project or "room_area" in project:
        raise ToolError("unsupported_commission", "Need a metric layout_site and an open room programme")
    if set(proposal) & project.keys() and any(proposal[k] != project[k] for k in proposal.keys() & project.keys()):
        raise ToolError("locked_project", "Keep the supplied project demand. Propose only unspecified inputs.")
    raw = {k: project[k] for k in (*FIELDS, "layout_site", "fixed_objects", "positioning", "weights",
                                    "ground_required", "entries_locked", "scope") if k in project}
    try:
        site = project["layout_site"]
        land = polygon(site["boundary"])
        for index, anchor in enumerate(site["entrance_anchors"]):
            point = anchor["point"] if isinstance(anchor, dict) else anchor
            if land.distance(Point(point)) > 1e-6:
                key = anchor.get("id", index) if isinstance(anchor, dict) else index
                raise ToolError("offsite_anchor", f"Entrance {key} lies outside the parcel. Check the input.",
                                affected_entities=[str(key)], retry_unchanged=False)
        case = program(raw | proposal)
    except ToolError:
        raise
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise ToolError("program_infeasible", f"Review site, entrances, scale and programme: {exc}") from exc

    def value(number, source="inferred", basis="首层面积预算和同类功能统计，待设计核实"):
        return dict(value=number, status=source, basis=basis)

    groups, rooms = {}, []
    for row in case["schedule"]:
        group = groups.setdefault(row["group"], f"G{len(groups)+1}")
        rooms.append(dict(id=row["key"], group_id=group, name=row["name"],
                          count=value(row["count"], "assumption", "分层策划所得房间实例"),
                          unit_net_m2=value(row["area"])))
    info = case["brief"]
    questions = ["复核诊疗工艺、面积依据、候诊容量及建议入口。"]
    if "departments" not in project:
        questions.append("科室组成与数量为策划假设，待确认。")
    requirement = dict(id="ground", kind="service", priority="provisional", entity_ids=[],
                       description="首层按实际到达条件组织患者、医护及后勤联系，复核洁污交接。",
                       status="assumption", basis=decision)
    if evidence:
        requirement["knowledge_evidence"] = list(evidence)
    provenance = "project_record"
    if "concept_assumption" in project:
        provenance = "assumption"
        questions.append("场地尺寸、退线和南侧入口仅用于概念试排，待实测条件确认。")
    return dict(summary=decision, project_revision=version,
                site=dict(site_m2=value(land.area, provenance, "场地红线多边形"),
                          buildable_footprint_m2=value(info["buildable"], provenance, "退线与障碍扣除"),
                          target_gross_floor_m2=value(info["target_gross"])),
                groups=[dict(id=v, name=k) for k, v in groups.items()], rooms=rooms,
                requirements=[requirement], relationships=[], open_questions=questions,
                ground_program=dict(case=case, proposal=proposal,
                                    project_fields=sorted(project.keys() & FIELDS.keys())))


def generate(args, read):
    revision = args["project_revision"]
    project = require_current(read(["project"]), "project", revision)
    previous = None
    if args["expected_revision"]:
        previous = read([BRIEF_KEY])[BRIEF_KEY][1]
        if not previous or "ground_program" not in previous:
            raise ToolError("locked_brief", "Revise the existing explicit schedule through its draft.")
    prior = previous["ground_program"]["proposal"] if previous else {}
    evidence = args.get("knowledge_evidence", ())
    if previous and "knowledge_evidence" not in args:
        evidence = previous["requirements"][0].get("knowledge_evidence", ())
    proposal = {k: v for k, v in prior.items() if k not in project} | args.get("proposal", {})
    brief = compile_brief(project, revision, proposal, args["decision"], evidence)
    if previous and brief["ground_program"] == previous["ground_program"] and (
        previous["requirements"][0].get("knowledge_evidence", []) == list(evidence)
        and previous["project_revision"] == revision
    ):
        raise ToolError("no_changes", "Reuse the published programme. No changed inputs.", retry_unchanged=False)
    return brief


def validate_ground_brief(brief, read):
    rev = brief["project_revision"]
    project = require_current(read(["project"]), "project", rev)
    if not brief["requirements"]:
        raise ToolError("changed_ground_program", "Missing programme decisions")
    expected = compile_brief(project, rev, brief["ground_program"]["proposal"], brief["summary"],
                             brief["requirements"][0].get("knowledge_evidence", ()))
    if fingerprint(expected) != fingerprint(brief):
        raise ToolError("changed_ground_program", "Regenerate the linked programme from current inputs")


PROGRAM = Tool(
    "program_ground_floor",
    "Compile a formal design_brief for Layout18 using project.layout_site and open department demand. "
    "Preserve locked conditions. proposal supplies only missing functions or capacity assumptions. "
    "Pass expected_revision of design_brief (0 for a new brief).",
    PARAMS, generate, publishes=BRIEF_KEY,
)
