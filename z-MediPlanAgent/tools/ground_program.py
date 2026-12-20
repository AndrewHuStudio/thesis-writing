"""Compile open departmental commissions into the ordinary versioned design brief."""

from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema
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
PARAMS["properties"]["proposal"] = OPTIONS


def compile_brief(project, version, proposal, decision):
    if "layout_site" not in project or "schedule" in project or "room_area" in project:
        raise ToolError("unsupported_commission", "Need a metric layout_site and an open room programme")
    if set(proposal) & project.keys() and any(proposal[k] != project[k] for k in proposal.keys() & project.keys()):
        raise ToolError("locked_project", "Keep the supplied project demand. Propose only unspecified inputs.")
    raw = {k: project[k] for k in (*FIELDS, "layout_site", "fixed_objects", "positioning", "weights",
                                    "ground_required", "entries_locked", "scope") if k in project}
    try:
        case = program(raw | proposal)
        land = polygon(project["layout_site"]["boundary"])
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
    return dict(summary=decision, project_revision=version,
                site=dict(site_m2=value(land.area, "project_record", "场地红线多边形"),
                          buildable_footprint_m2=value(info["buildable"], "project_record", "退线与障碍扣除"),
                          target_gross_floor_m2=value(info["target_gross"])),
                groups=[dict(id=v, name=k) for k, v in groups.items()], rooms=rooms,
                requirements=[requirement], relationships=[], open_questions=questions,
                ground_program=dict(case=case, proposal=proposal,
                                    project_fields=sorted(project.keys() & FIELDS.keys())))


def generate(args, read):
    revision = args["project_revision"]
    project = require_current(read(["project"]), "project", revision)
    if args["expected_revision"]:
        previous = read([BRIEF_KEY])[BRIEF_KEY][1]
        if not previous or "ground_program" not in previous:
            raise ToolError("locked_brief", "Revise the existing explicit schedule through its draft.")
    return compile_brief(project, revision, args.get("proposal", {}), args["decision"])


def validate_ground_brief(brief, read):
    rev = brief["project_revision"]
    project = require_current(read(["project"]), "project", rev)
    expected = compile_brief(project, rev, brief["ground_program"]["proposal"], brief["summary"])
    if fingerprint(expected) != fingerprint(brief):
        raise ToolError("changed_ground_program", "Regenerate the linked programme from current inputs")


PROGRAM = Tool(
    "program_ground_floor",
    "Compile a formal design_brief for Layout18 using project.layout_site and open department demand. "
    "Preserve locked conditions. proposal supplies only missing functions or capacity assumptions. "
    "Pass expected_revision of design_brief (0 for a new brief).",
    PARAMS, generate, publishes=BRIEF_KEY,
)
