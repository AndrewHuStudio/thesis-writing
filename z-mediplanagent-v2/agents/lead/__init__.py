"""Lead decides whether to keep a candidate, return it, or report a blocker."""
from core.contracts import Delegation, PLANNING_GAPS, Result, Role
from core.dialogue import GROUP_TOPICS, ROOM_TOPICS
from shared import geometry
from core.schema import TEXT, VERSION, array, checked, record
from core.records import require_current
from .._commission import INDEPENDENT_ORGANIZATION, commission

TARGETS = {"Analyst": "brief", "Topology": "topology", "Layout": "layout"}
TARGET = {"type": "string", "enum": list(TARGETS)}
EVIDENCE = ("draft", "brief", "predictions", "topology", "layout")
CURRENT = ("project", "brief", "topology", "layout", "revision")

OBJECTIVES = (
    Delegation("Analyst", "核对本版委托与待核项，核算供需并在行程核实后发布任务书",
               ("audit_program", "publish_brief")),
    Delegation("Analyst", "复核逐科负荷、工位与时长，提交供需草稿", ("audit_program",)),
    Delegation("Analyst", "核对本版草稿与行程站点，发布任务书", ("journey_stations", "publish_brief"),
               inputs=("project", "draft")),
    Delegation("Analyst", "核对委托依据与待确认的需求", ("read_commission",)),
    Delegation("Topology", "依据本版任务书预测并评议通行关系，核对权限后发布组织",
               ("predict_access", "publish_topology"), inputs=("brief",)),
    Delegation("Topology", "核对逐房语义并生成本版关系候选", ("predict_access",), inputs=("brief",)),
    Delegation("Topology", "复核本版候选、入口和通行权限，发布组织", ("read_predictions", "publish_topology"),
               inputs=("brief", "predictions")),
    Delegation("Topology", INDEPENDENT_ORGANIZATION,
               ("publish_design_organization",), inputs=("project", "brief")),
    Delegation("Topology", "核对任务书的空间关系与待核项", ("read_commission",)),
    Delegation("Layout", "依据本版任务书和通行组织求解，核验候选与冲突", ("solve_layout",),
               inputs=("project", "brief", "topology")),
    Delegation("Layout", "核对场地、接驳条件与待核的几何约束", ("read_commission",)),
)


def _revision(args, work):
    problem = require_current(work, **{args["source"]: args["source_version"]})
    if problem:
        return problem
    layout = work.data.get("layout")
    if layout and layout.get("candidates"):
        return Result({"owner": "Lead"}, error="candidate_requires_return")
    key = TARGETS[args["target"]]
    revision = {**args, "target_key": key, "replace_version": work.versions.get(key, 0)}
    if layout and layout.get("status") == "infeasible":
        if (not work.repair or args["source"] != "layout"
                or args["target"] != layout["summary"]["conflicts"][0]["owner"]):
            return Result({"target": args["target"]}, error="revision_pending")
        revision["conflict"] = layout["summary"]["conflicts"][0]
    elif layout and layout.get("status") == "unknown":
        rooms = {room["id"] for room in work.data["brief"]["rooms"]}
        if (not work.autonomous or not work.repair or args["source"] != "layout"
                or args["target"] not in ("Analyst", "Topology") or layout["blocked"]
                or not set(args["affected"]) <= rooms):
            return Result({"target": args["target"]}, error="revision_pending")
        issue = layout["summary"]["conflicts"][0]
        if issue["code"] == "wall_capacity":
            schedule = work.data["brief"]["rooms"]
            i = issue.get("room_index")
            if type(i) is not int or not 0 <= i < len(schedule) or schedule[i]["id"] not in args["affected"]:
                return Result({"target": args["target"]}, error="revision_pending")
        revision["unresolved"] = issue
    return Result({"target": args["target"], "source_version": args["source_version"]},
                  publish={"revision": revision})


def _verified(args, work):
    problem = require_current(work, layout=args["layout_version"])
    if problem:
        return problem
    revision = work.data.get("revision")
    if revision and work.versions[revision["target_key"]] <= revision["replace_version"]:
        return Result({"target": revision["target"]}, error="revision_pending")
    layout = work.data["layout"]
    problem = require_current(work, project=layout["project_version"])
    if problem:
        return problem
    if layout["status"] != "feasible" or layout["conflicts"] or not layout["candidates"]:
        return geometry.failure("no_eligible_layout")
    source = geometry.inputs(work, layout["brief_version"], layout["topology_version"])
    if source.error:
        return source
    matches = [item for item in layout["candidates"] if item["id"] == args["candidate_id"]]
    if len(matches) != 1:
        return Result({"owner": "Lead"}, error="candidate_mismatch")
    return geometry.verify(source.output, matches[0])


def _review(args, work):
    result = _verified(args, work)
    if result.error:
        return result
    return Result({"layout_version": args["layout_version"], **geometry.candidate_summary(result.output)})


def _terminal(work, terminal, status, local, **summary):
    visible = dict(status=status, completed=False, **summary)
    record = {**local, **visible, "task_id": work.task_id}
    return Result({"terminal": terminal, **visible}, publish={"selection": record})


def _select(args, work):
    result = _verified(args, work)
    if result.error:
        return result
    receipt = result.output
    if args["pending"] != receipt["pending"]:
        return Result(geometry.candidate_summary(receipt), error="pending_not_confirmed")
    status = "pending_review" if receipt["pending"] else "selected"
    return _terminal(work, "selected", status,
                     dict(reason=args["reason"], receipt=receipt, layout_task=work.data["layout"]["task_id"]),
                     layout_version=args["layout_version"], candidate_id=receipt["candidate_id"],
                     pending=list(receipt["pending"]))


def _return(args, work):
    result = _verified(args, work)
    if result.error:
        return result
    return _terminal(work, "returned", "returned",
                     dict(reason=args["reason"], affected=args["affected"], layout_task=work.data["layout"]["task_id"]),
                     layout_version=args["layout_version"], candidate_id=result.output["candidate_id"],
                     target=args["target"])


def _block(args, work):
    return _terminal(work, "blocked", "blocked", dict(reason=args["reason"]), blocked=True)


role = Role("Lead", "lead.md", (
    commission,
    checked("request_revision", "仅在授权允许且尚无候选时按证据退修。用 topic 交接复核事项，reason 留在本地。仲裁时只选原讨论中的备选意见，"
            "target 为 Topology，affected 填该对房号。",
            record(target=TARGET, source={"type": "string", "enum": list(EVIDENCE)},
                   source_version=VERSION, reason=TEXT, affected=array(TEXT),
                   topic={"enum": [*PLANNING_GAPS, *ROOM_TOPICS, *GROUP_TOPICS]},
                   arbitration=record(review_id=VERSION, adopt_id=VERSION), optional=("arbitration", "topic")), _revision,
            inputs=("project",), history=EVIDENCE),
    checked("inspect_candidate", "用同版输入重验指定候选，读取硬性检查与专业待审摘要。",
            record(layout_version=VERSION, candidate_id=TEXT), _review, inputs=CURRENT),
    checked("select_candidate", "明确选择并停止。按原序确认全部专业待审项，保留未完成选择。",
            record(layout_version=VERSION, candidate_id=TEXT, reason=TEXT, pending=array(TEXT, 0)),
            _select, inputs=CURRENT),
    checked("return_for_revision", "明确退回候选并停止。保留受影响对象、退回理由与责任角色。",
            record(layout_version=VERSION, candidate_id=TEXT, reason=TEXT, target=TARGET, affected=array(TEXT)),
            _return, inputs=CURRENT),
    checked("report_blocked", "记录当前阻断原因并停止，不选案。", record(reason=TEXT), _block,
            inputs=("project",), history=(*EVIDENCE, "revision")),
), ("project", *EVIDENCE, "revision"), ("revision", "selection"), delegations=OBJECTIVES)
