"""A model submits pre-design semantics, reviews predicted pairs and proposes connections."""
import json
from typing import Annotated, Literal

from langchain_core.tools import tool
from langgraph.prebuilt import InjectedState

from agents.knowledge import TOOLS as RESEARCH_TOOLS
from infrastructure.data import Denied, fingerprint, require
from services.geometry.access import check_access
from services.geometry.service_access import assess
from services.geometry.inputs import DOORS, read
from services.geometry.precheck import check_area, organization_conflict
from services.medigraph import FIELDS, PREFERRED, PredictionError, predict, predictions, taxonomy


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


@tool(response_format="content_and_artifact")
def prediction_dictionary():
    """查看 MediGraph 五个设计前语义字段的可选代码和含义。"""
    try:
        fields = taxonomy()
        fields["functional_zone"] = {key: row["label"] for key, row in fields["functional_zone"].items()}
        return _json(fields), None
    except PredictionError as error:
        return f"语义词典不可用，需报告 Lead 核查模型资源。{error}", None


@tool(response_format="content_and_artifact")
def predict_access(state: Annotated[dict, InjectedState], spaces: list[dict],
                   method: Literal["MLP", "GCN", "Frequency"] = PREFERRED):
    """逐房提交 id,type,level,known,scope,functional_zone 六字段，获取同层人员直通候选。
    字段值用 prediction_dictionary 的代码。默认冻结 MLP，禁止输入门位、坐标或已有连接。"""
    brief = state.get("brief")
    if not brief:
        return "请先向 Analyst 索取当前房表。", None
    ids = [row["id"] for row in brief["rooms"]]
    if not all(set(row) == {"id", *FIELDS} and all(isinstance(v, str) for v in row.values()) for row in spaces):
        return f"每项严格使用 id 和 {','.join(FIELDS)}，全部为字符串。", None
    try:
        result = predict(method, ids, spaces)
        public = predictions(result)
    except PredictionError as error:
        return f"预测失败 {error} {_json(error.detail)}。语义错误可查词典，模型不可用请交 Lead。", None
    except Denied:
        return "预测分数或模型身份异常，请交 Lead 核查。", None
    record = {k: result[k] for k in ("run_sha256", "checkpoint_sha256", "epoch", "seed", "asset_sha256",
                                    "scored_pairs", "taxonomy_version", "budget", "spaces") if k in result}
    record.update(public, brief_digest=fingerprint(brief))
    return "仅作人员直通排序建议，须结合权限与业务评议。" + _json(public), {"prediction": record}


def _review(candidates, reviews, links):
    offered = {frozenset((r["a"], r["b"])) for r in candidates}
    passage = {frozenset((r["a"], r["b"])) for r in links if r["kind"] in DOORS
               and set(r["actors"]).intersection(("patient", "staff"))}
    require(bool(reviews), "请评议至少一条候选并说明理由")
    seen = set()
    for i, row in enumerate(reviews):
        require(set(row) == {"a", "b", "decision", "reason"}
                and all(isinstance(v, str) and v.strip() for v in row.values()),
                f"reviews[{i}] 需 a,b,decision,reason 四个非空字符串")
        pair = frozenset((row["a"], row["b"]))
        require(pair in offered and pair not in seen, f"reviews[{i}] 不在候选内或重复")
        expected = "accept" if pair in passage else "reject"
        require(row["decision"] == expected,
                f"reviews[{i}] 与人员门不符。若保留当前 links，应填 {expected}")
        seen.add(pair)
    return len(offered - seen)


@tool(response_format="content_and_artifact")
def publish_topology(state: Annotated[dict, InjectedState], links: list[dict], entrances: list[dict],
                     strategy: str, reviews: list[dict], journey_routes: list[dict] | None = None,
                     waiting_services: list[dict] | None = None):
    """提交完整组织。links 每项为 {a,b,kind,actors,reason}，kind 可选 door/controlled_door/window/wall/indirect。
    entrances 逐入口 {id,room,actors}。actors 是通行人群字符串数组。strategy 说明组织及修订。
    journey_routes 按行程 {journey,entrance?,via?,avoid?} 绑定实际到达入口或避让房间。无值字段省略，via 与 avoid 是非空房间 ID 数组，via 需要入口。
    waiting_services 每项 {room,serves}，候诊室 ID 和服务房间 ID 数组。
    reviews 逐条评议关键预测候选 {a,b,decision,reason}，decision 用 accept 或 reject。"""
    brief, prediction = state.get("brief"), state.get("prediction")
    if not brief or not prediction or prediction.get("brief_digest") != fingerprint(brief):
        return "缺少本版房表对应的预测，请取得当前房表并重新预测。", None
    if not state.get("site"):
        return "缺少场地及入口条件，请 Lead 核实。", None
    organization = dict(links=links, entrances=entrances, strategy=strategy, method=prediction["method"],
                        reviews=reviews, brief_digest=prediction["brief_digest"])
    if journey_routes:
        organization["journey_routes"] = journey_routes
    if waiting_services:
        organization["waiting_services"] = waiting_services
    try:
        require(strategy.strip(), "需说明组织策略")
        problem = read(state["site"], brief, organization)
        proposed = dict(rooms=brief["rooms"], openings=links, entrances=list(problem.entries))
        access = check_access({"geometry": proposed}, state.get("access_rules", []))
        if not access["ok"]:
            return "不满足委托的通行条件，请检查入口和人员权限。" + _json(access["failed"]), None
        service = assess(state, organization)
        if service["errors"]:
            return "未落实已采纳的通行或传递窗要求。请核对授权门路和开口类型。" + _json(service["errors"]), None
        remaining = _review(prediction["candidates"], reviews, links)
        measurements, conflict = check_area(problem)
        conflict = conflict or organization_conflict(problem, single_box=True)
        if conflict:
            return "组织存在冲突。请调整或反馈。" + _json(dict(conflict=conflict, **measurements)), None
    except (Denied, ValueError, KeyError, TypeError, OverflowError) as error:
        return f"拓扑未提交。请检查字段及两端通行权限。{str(error)[:220]}", None
    note = "请核对声明权限未通达或窗口与人员门的区别。" + _json(service["warnings"]) if service["warnings"] else ""
    return (f"拓扑已提交。{len(links)} 条关系，{len(entrances)} 个入口，"
            f"已评议 {len(reviews)} 对，未评议 {remaining} 对。待布局求解。{note}", {"topology": organization})


TOOLS = [*RESEARCH_TOOLS, prediction_dictionary, predict_access, publish_topology]
