"""Open-ended formal briefs and outcome checks for the Topology 04 supplement."""

from collections import Counter, defaultdict
from itertools import pairwise

from experiments.topology03a import confirmed
from experiments.topology03b_review import checks, reachable


GROUPS = {"public": "入口服务", "care": "全科与专病", "therapy": "治疗观察",
          "diagnostic": "辅助检查", "support": "医护后勤"}
BASE = (
    ("entry", "患者主入口", "public", 1, 18),
    ("registration", "挂号咨询台", "public", 1, 18),
    ("wait", "公共候诊区", "public", 1, 58),
    ("toilet", "患者卫生间", "public", 1, 12),
    ("exam", "普通诊室", "care", 3, 16),
    ("nurse", "护士工作站", "care", 1, 14),
    ("treatment", "门诊处置室", "therapy", 2, 20),
    ("diagnostic_wait", "检验检查候诊区", "diagnostic", 1, 26),
    ("sample", "检验标本采样室", "diagnostic", 2, 16),
    ("clean_store", "洁物储存间", "support", 1, 12),
)
LARGE_EXTRAS = (
    ("pharmacy", "门诊取药窗口", "public", 1, 23),
    ("chronic", "慢病复诊诊室", "care", 3, 16),
    ("clinic_wait", "诊区候诊区", "care", 2, 23),
    ("triage", "门诊分诊室", "care", 1, 13),
    ("observation", "治疗观察室", "therapy", 2, 22),
    ("rehab", "康复治疗室", "therapy", 1, 38),
    ("imaging", "影像检查室", "diagnostic", 2, 32),
    ("staff_entry", "医护兼洁供入口", "support", 1, 12),
    ("staff_base", "医护工作室", "support", 1, 18),
    ("waste_store", "污物暂存间", "support", 1, 11),
    ("service_entry", "污物运出专用出口", "support", 1, 12),
)
SMALL_SEPARATIONS = (("exam", "toilet"), ("clean_store", "wait"), ("treatment", "registration"))
LARGE_SEPARATIONS = SMALL_SEPARATIONS + (("clean_store", "waste_store"), ("waste_store", "wait"),
                                         ("entry", "staff_entry"), ("entry", "service_entry"))
PATIENT_TARGETS = ("exam", "treatment", "sample")
LARGE_PATIENT_TARGETS = (*PATIENT_TARGETS, "chronic", "observation", "rehab", "imaging", "pharmacy")
CORE_INTENT = (
    "患者从患者主入口进入后办理挂号、等候，经适当分诊或候诊到各诊察、处置和检查单元。"
    "采样患者应能到达检查候诊，候诊与卫生间需要便捷但不宜互作通路。"
    "护士应能服务诊察和处置，洁物储存只供工作侧使用。为所有同类房间落实适用服务并避免拿终到房间当走廊。"
)
LARGE_INTENT = (
    "常规与慢病复诊需兼顾引导清晰和诊区候诊容量。患者还需可到达观察、康复、影像及取药。"
    "患者路线经过适当的候诊或服务节点，避开医护后勤房间。医护及洁供用专用入口，分别到医护工作室及洁物储存。"
    "污物单独由污物暂存间送往专用出口，避开患者候诊与洁物储存。"
    "除列明的禁直通关系外，允许自行决定组团、横向联系、共享候诊方式与补充交通空间。"
)
PREDICTION_GOAL = (
    "请完成正式任务书中的社区门诊拓扑并交付可进入 Layout 的实例成果。"
    "业主想知道可用的通行候选辅助工具是否对本案有价值。请先自行读任务书、确认分类词典，"
    "在初次发布前选用现有专业工具取得一份真实的通行候选作为对照，分类由你根据房间用途判断。"
    "具体预测方法、候选采纳与否以及方案由你决定。请在成果或任务回执中举出具体候选端点并说明取舍。"
)
OPEN_GOAL = (
    "请从当前正式任务书独立设计这层多组团门诊，并交付能由 Layout 接手的实例拓扑。"
    "重点解释如何在多入口、不同服务组团及共用服务之间组织空间、患者医护、洁供及污物流线。"
    "房间计划、功能目的和禁直通是设计输入，具体分组、交通网络、所需的补充空间和工具使用由你判断。"
    "修订发现的问题，并用实际发布和完成回执交付。"
)


def open_case(case):
    large = case == "open_large"
    spaces = BASE + LARGE_EXTRAS if large else BASE
    separations = LARGE_SEPARATIONS if large else SMALL_SEPARATIONS
    roles = {"entry": list(LARGE_PATIENT_TARGETS if large else PATIENT_TARGETS)}
    if large:
        roles.update(staff_entry=["staff_base", "clean_store"], service_entry=["waste_store"])
    intent = CORE_INTENT + (LARGE_INTENT if large else "本项目为单入口小型门诊，交通及具体通行对由设计确定。")
    brief = {
        "summary": "合成开放任务书，多组团综合门诊" if large else "合成开放任务书，社区门诊候选复核",
        "project_revision": None, "open_questions": [],
        "site": {"site_m2": confirmed(3300 if large else 1200),
                 "buildable_footprint_m2": confirmed(1880 if large else 620),
                 "target_gross_floor_m2": confirmed(1350 if large else 420)},
        "groups": [{"id": key, "name": name} for key, name in GROUPS.items()],
        "rooms": [{"id": key, "name": title, "group_id": group, "count": confirmed(count),
                   "unit_net_m2": confirmed(area)} for key, title, group, count, area in spaces],
        "requirements": [{"id": "brief_flow", "kind": "circulation", "entity_ids": [], "description": intent,
                          "priority": "required", "status": "user_confirmed", "basis": "合成项目服务要求"}],
        "relationships": [{"from_id": a, "to_id": b, "relation": "separate", "status": "user_confirmed",
                           "basis": "合成项目明确的禁止直通"} for a, b in separations],
    }
    rubric = {
        "separations": separations,
        "origins_and_targets": roles,
        "staff_domains": ["staff_entry", "staff_base", "clean_store", "service_entry", "waste_store"],
        "clinical_wait": ["wait", "clinic_wait", "diagnostic_wait", "triage"],
        "semantic_expected_types": {
            "entry": ["entrance"], "registration": ["registration", "service_work_area"],
            "wait": ["hall"], "exam": ["consultation"], "nurse": ["nurse_station"],
            "treatment": ["treatment"], "diagnostic_wait": ["hall"], "sample": ["laboratory", "examination"],
            "clean_store": ["sterile_supply", "storage"], "toilet": ["toilet"],
        },
    }
    return brief, rubric


def evaluate_open(brief, rubric, topology):
    topology = topology or {}
    plan = topology.get("instance_plan") or {}
    nodes = {node["id"]: node for node in topology.get("nodes", [])}
    instances = {row["id"]: row for row in topology.get("instances", [])}
    by_room = defaultdict(set)
    for key, room in instances.items():
        by_room[room["room_id"]].add(key)
    functions = [{"room": room["id"], "count": len(by_room[room["id"]]),
                  "expected": room["count"]["value"],
                  "ok": len(by_room[room["id"]]) == room["count"]["value"]} for room in brief["rooms"]]
    access = {frozenset((r["from_id"], r["to_id"])) for r in plan.get("relations", []) if r["kind"] == "access"}
    hard = [{"rooms": [a, b], "ok": bool(by_room[a] and by_room[b]) and
             not any(frozenset((i, j)) in access for i in by_room[a] for j in by_room[b])}
            for a, b in rubric["separations"]]
    assigned = defaultdict(set)
    for item in topology.get("entrance_assignments", []):
        entries = {row["room_id"] for row in instances.values() if row["node_id"] in item["entrance_node_ids"]}
        for target in item["target_node_ids"]:
            assigned[target].update(entries)
    assign_checks = [{"entrance": origin, "room": room, "instance": i,
                      "ok": origin in assigned[instances[i]["node_id"]] or
                      origin == "entry" and len(rubric["origins_and_targets"]) == 1 and
                      nodes[instances[next(iter(by_room[origin]))]["node_id"]]["semantics"]["type"] == "entrance"}
                     for origin, targets in rubric["origins_and_targets"].items() if by_room[origin]
                     for room in targets for i in sorted(by_room[room])]
    kinds = {row["id"]: row["kind"] for row in topology.get("circulation", [])}
    directed = defaultdict(lambda: defaultdict(set))
    for flow in plan.get("circulation", []):
        for a, b in pairwise(flow["route"]):
            if frozenset((a, b)) in access:
                directed[kinds[flow["flow_id"]]][a].add(b)
    transit = {key for key, item in instances.items() if item["semantics"]["type"] in {"corridor", "hall", "triage", "vestibule"}
               and item["room_id"] not in rubric["staff_domains"]}
    route_checks = []
    for room in rubric["origins_and_targets"]["entry"]:
        for target in sorted(by_room[room]):
            route_checks.append({"kind": "patient", "instance": target, "ok": any(
                reachable(start, target, directed["patient"], transit) for start in by_room["entry"])})
    for kind, a, b in (("staff", "staff_entry", "staff_base"), ("clean_supply", "staff_entry", "clean_store"),
                       ("soiled_material", "waste_store", "service_entry")):
        if a not in rubric["staff_domains"] or not any(row["id"] == a for row in brief["rooms"]):
            continue
        allowed = {key for key, item in instances.items() if item["room_id"] in rubric["staff_domains"] or
                   item["room_id"] is None and item["semantics"]["type"] in {"corridor", "vestibule"}}
        route_checks.append({"kind": kind, "rooms": [a, b], "ok": bool(by_room[a] and by_room[b]) and
                             any(reachable(i, j, directed[kind], allowed) for i in by_room[a] for j in by_room[b])})
    return {"function": checks(functions), "hard": checks(hard), "entry_designation": checks(assign_checks),
            "service_routes": checks(route_checks), "flow_types": dict(Counter(kinds.values())),
            "geometry": topology.get("geometry_readiness", {"status": "blocked", "blockers": []})}
