"""Expand a first-pass departmental outline into the existing floor edit contract."""

from domain.inputs import DesignError


OUTLINE = """为本次医院设计拟首层门诊的第一版功能分区、代表性房间及主要流线，供本轮拓扑推演和后续调整。用紧凑 JSON：
{"blocks":[{"id":"短英文编号","name":"板块名","gross_m2":数值,"reason":"设置理由",
"rooms":[["空间编号","房间类型名称",处数或null,单处净面积,"一级功能分区",{"kind":"assumption","reason":"该空间的设置与归类依据"}]]}],
"routes":[{"name":"流线名称","stops":[["活动","空间编号"],["活动","空间编号"]]}],
"pending":[{"question":"待核对事项","impact":"影响"}]}。
blocks 表示业务部门。每个房间按实际用途从 functional_zones 选一级分区。按用户、任务书、场地和案例拟二级空间，逐项注明依据（user/material/case/assumption）；案例为建议。明示要设置房间但未给数量时填 null。按业务决定板块与空间类型，同类房间用处数表示；编号以字母开头且唯一。床位数描述全院规模，门诊量未知时把假设留待核对。
房间数组的第六项始终写 kind 和 reason。用户明确指定该空间时用 user，ref 填 "message" 或 previous_user_requests 的现有键；
引用项目资料时用 material，ref 填 materials 的现有键；直接借鉴某案例时用 case，ref 填 cases 中的 id，另填 quote，逐字摘录该案例 highlight 中支持该空间的一小段。
用户只要求拟定需求时，具体房间仍属设计者待核的推断，用 assumption 并说明 reason。板块引用案例不等于板块内所有房间都来自该案例。
按 geometry 的建筑退线可建面积和已有固定轮廓安排规模，留出交通余量。缺少边界时面积仅作初排估算。
如果 cases 中某段 highlight 直接支持本板块的组织，在板块加 case_id，例如 "case-2"，并在 reason 写明借鉴之处。系统按编号带回所见原文。
其余组织与面积均作暂定建议。流线只使用本版已列的空间编号。首轮优先覆盖功能与空间联系，理由简短，后续能按板块深化。"""


def expand_outline(proposal, excerpts):
    blocks, routes = proposal.get("blocks"), proposal.get("routes")
    if not isinstance(blocks, list) or not blocks or not isinstance(routes, list) or not routes:
        raise DesignError("请提供首层功能板块及主要就诊流线。")
    departments, spaces, journeys = [], [], []
    for block in blocks:
        if not isinstance(block, dict) or not isinstance(block.get("rooms"), list) or not block["rooms"]:
            raise DesignError("每个功能板块须包含所属的代表性空间。")
        reason = block.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise DesignError("请说明板块的设置理由。")
        inferred = dict(kind="assumption", reason=reason)
        basis = inferred
        if ref := block.get("case_id"):
            if not isinstance(ref, str) or ref not in excerpts or not excerpts[ref]:
                raise DesignError("case_id 须引用本轮有原文的案例。")
            basis = dict(kind="case", ref=ref, reason=reason, quote=excerpts[ref])
        departments.append(dict(id=block.get("id"), name=block.get("name"), gross_m2=block.get("gross_m2"),
                                basis=basis))
        for row in block["rooms"]:
            if not isinstance(row, list) or len(row) != 6:
                raise DesignError("房间须列编号、名称、数量、单处净面积、功能分区和该房间的依据。")
            spaces.append(dict(id=row[0], name=row[1], count=row[2], target_net_m2=row[3],
                               department=block.get("id"), functional_zone=row[4], basis=row[5]))
    for route in routes:
        stops = route.get("stops") if isinstance(route, dict) else None
        if not isinstance(stops, list) or len(stops) < 2 or not all(
                isinstance(stop, list) and len(stop) == 2 and all(isinstance(v, str) for v in stop) for stop in stops):
            raise DesignError("每条流线至少需要两步，每步须含活动和空间编号。")
        name = route.get("name")
        steps = [dict(activity=activity, space_ids=[rid]) for activity, rid in stops]
        journeys.append(dict(name=name, instructions=" → ".join(stop[0] for stop in stops),
                             paths=[dict(name=name, steps=steps)],
                             basis=dict(kind="assumption", reason="首轮空间组织推演，服务顺序待核对。")))
    return dict(departments=departments, spaces=spaces, routes=journeys, pending=proposal.get("pending", []))
