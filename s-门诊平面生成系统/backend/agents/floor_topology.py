"""Produce a reviewable topology for an approved floor program."""

from domain.access_candidates import model_inventory
from domain.floor_draft import accept_topology_input, fingerprint
from domain.floor_topology import draft_edges, floor_checks, floor_nodes, known_edges
from domain.inputs import DesignError
from domain.topology_graph import SCHEMA, require_current
from integrations.ai import ask_json
from integrations.models import infer_access, model_source, RELATION_WEIGHTS


INSTRUCTION = """按需求包设计首层空间拓扑，返回 JSON 对象 circulation、edges 和 note。
所有已确认空间和场地入口已经有节点。每条公共走廊、医护通道、推床通道、楼梯和电梯各对应一个节点，
每个节点可连多个空间。使用独立门、邻近、交接窗口和连续可通行路径表达不同关系。
circulation 每项为 [新ID, 中文名, 类型, 所属部门ID或空字符串]，新ID 以 @ 开头，
类型用 public_corridor、staff_corridor、stretcher_corridor、elevator、stairs。
edges 每项为 [起点ID, 终点ID, 类型, 通行人群数组]。类型用 access、staff_door、near、transfer_window、service_frontage。
access 可用 patient、staff、stretcher、clean_supply、used_supply。staff_door 只能是 staff。其余非通行关系人群用 []。
优先满足已确认的任务书和核实的条文，案例仅为参考。GCN 候选用于排序，不可以覆盖必需关系及流线排除条件。
有反馈时在旧方案上修改。资料不足请在 note 中明确，勿虚构规范、面积或坐标，勿把组级关系展开为所有实例之间的门。"""


def floor_candidates(nodes, vocabulary):
    rooms, _ = model_inventory([n for n in nodes if n["kind"] == "room"], vocabulary)
    if len(rooms) < 2:
        return []
    scores = infer_access(rooms, vocabulary)
    return sorted(scores, key=lambda row: (-row["score"], row["pair"]))[:len(rooms)]


def floor_proposal(api, packet, nodes, candidates, feedback, previous):
    departments = packet["departments"]
    scope = packet["area_account"]
    raw = ask_json(api, INSTRUCTION, dict(
        project={key: packet["project"].get(key) for key in ("hospital_type", "floor", "beds")},
        area_scope={key: scope[key] for key in ("scheduled_net_m2", "footprint_m2") if key in scope},
        departments=[{key: row[key] for key in ("id", "name")} for row in departments],
        nodes=[[node[key] for key in ("id", "name", "kind")] + [node.get("department"), node.get("target_net_m2")]
               for node in nodes],
        site_entries=[{key: row[key] for key in ("id", "name", "description")} for row in packet["site"]["entries"]],
        conditions=packet["relations"], routes=packet["route_tasks"], standards=packet["standards"],
        cases=[{key: case[key] for key in ("title", "name", "takeaway") if key in case}
               for case in packet.get("case_references", ())],
        candidates=candidates, feedback=feedback, previous=(
            {key: previous[key] for key in ("nodes", "edges")} if previous else None)), structured_brief=True)
    if any(not isinstance(raw.get(key), list) for key in ("circulation", "edges")):
        raise DesignError("模型未返回完整的空间和关系草案。")
    extra, edges = draft_edges(raw, nodes, {row["id"] for row in departments})
    note = raw["note"][:600] if isinstance(raw.get("note"), str) else ""
    return extra, edges, dict(source="apiyi", model=api[2], note=note)


def design_floor(request, vocabulary, api, emit):
    packet = accept_topology_input(request["packet"])
    previous = request.get("previous")
    feedback = request.get("feedback")
    if previous is not None:
        require_current(previous, "floor", packet["checksum"])
    if feedback is not None and (not isinstance(feedback, str) or not feedback.strip() or len(feedback) > 2000):
        raise DesignError("请输入 1–2,000 字的拓扑修改意见。")
    if feedback and (previous is None or api is None):
        raise DesignError("拓扑修改需要当前图谱和可用的 AI 模型。")
    nodes = floor_nodes(packet)
    departments = packet["departments"]
    emit("topology", "running", tools=["access_gcn"])
    try:
        candidates = floor_candidates(nodes, vocabulary)
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        candidates = []
        emit("topology", "degraded", reason=f"关系模型不可用。{exc}")
    model = model_source("access_gcn", RELATION_WEIGHTS) if candidates else {}
    advice = dict(source="pending", reason="需要 AI 草拟整层交通组织。")
    edges = known_edges(packet, nodes)
    if api:
        emit("topology", "running", tools=["ai_topology_advice"])
        try:
            extra, edges, advice = floor_proposal(api, packet, nodes, candidates, feedback, previous)
            nodes.extend(extra)
        except DesignError as exc:
            if feedback:
                raise
            advice.update(source="failed", error=str(exc))
            emit("topology", "degraded", reason=str(exc))
    emit("topology", "running", tools=["validate_topology"])
    checks = floor_checks(packet, nodes, edges, advice["source"] == "apiyi")
    graph = dict(schema_version=SCHEMA, scope="floor", input_revision=packet["checksum"],
                 revision=previous["revision"] + 1 if previous else 1, nodes=nodes, edges=edges,
                 departments=[{key: row[key] for key in ("id", "name")} for row in departments],
                 checks=checks, candidates=candidates, model=model, advice=advice)
    return graph | {"checksum": fingerprint(graph)}
