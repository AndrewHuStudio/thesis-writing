"""Authored outpatient programs and topology scenarios for offline layout experiments."""

from collections import defaultdict
from dataclasses import dataclass
from functools import partial
from itertools import product

from shapely import Polygon

from core.artifacts import validate_value
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF
from tools.layout_contract import TOPOLOGY_KEY
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.space_instances import expand_instances
from tools.spatial_topology import SPATIAL_TOPOLOGY


@dataclass(frozen=True)
class Room:
    code: str
    name: str
    kind: str
    count: int
    area: int
    flows: tuple = ()


CLINICS = ("内科", "外科", "儿科", "全科", "妇科", "皮肤科", "眼科", "耳鼻喉科")
MAIN, REAR = "main_spine", "work_spine"
ENTRY = {"patient": "public_entry", "staff": "staff_entry", "clean_supply": "service_entry",
         "soiled_material": "service_entry"}
BASIS = ["program"]


def clinic_rooms(count, scale):
    return [
        Room("exam", "诊室", "consultation", count, 18 if scale == 1 else 22, ("patient", "staff")),
        Room("treat", "处置室", "treatment", 1, (26, 30, 34)[scale - 1], ("patient", "staff")),
        Room("prep", "准备室", "medication_preparation", 1, (13, 16, 20)[scale - 1], ("staff",)),
        Room("nurse", "护士工作站", "nurse_station", 1, (14, 20, 25)[scale - 1], ("staff",)),
        *([Room("clean", "洁物间", "sterile_supply", 1, 16, ("clean_supply",)),
           Room("dirty", "污物暂存", "waste_handling", 1, 14, ("soiled_material",))] if scale > 1 else []),
        *([Room("consult", "专科检查室", "examination", 1, 27, ("patient", "staff")),
           Room("observation", "观察室", "observation", 1, 32, ("patient", "staff"))] if scale == 3 else []),
    ]


def front_rooms(scale):
    return [
        Room("reg", "挂号及咨询", "registration", 1, (25, 38, 55)[scale - 1], ("patient",)),
        Room("rx", "门诊药房", "pharmacy_counter", 1, (35, 52, 85)[scale - 1], ("patient",)),
        Room("wc", "公共卫生间", "toilet", 1 if scale < 3 else 2, (17, 24, 36)[scale - 1], ("patient",)),
        *([Room("triage", "预检分诊", "triage", 1, 24, ("patient",)),
           Room("cash", "收费及结算", "registration", 1, 28, ("patient",))] if scale > 1 else []),
        *([Room("education", "健康宣教室", "education", 1, 38, ("patient",)),
           Room("wheelchair", "辅助设施服务点", "service", 1, 25, ("patient",))] if scale == 3 else []),
    ]


def support_rooms(scale):
    return [
        Room("supply", "总洁物库", "storage", 1, (17, 30, 43)[scale - 1], ("staff",)),
        Room("change", "员工更衣", "staff_support", 1 if scale < 3 else 2, (18, 22, 34)[scale - 1], ("staff",)),
        *([Room("office", "综合办公", "office", 1, 28, ("staff",)),
           Room("equip", "设备间", "equipment_room", 1, 26, ("staff",)),
           Room("waste", "门诊污物间", "waste_handling", 1, 20, ("soiled_material",))] if scale > 1 else []),
        *([Room("cleaning", "保洁间", "building_services", 1, 20, ("staff",)),
           Room("stock", "物资接收", "hospital_logistics", 1, 48, ("clean_supply",))] if scale == 3 else []),
    ]


def technical_rooms(kind, scale):
    if kind == "imaging":
        return [
            Room("us", "超声检查", "imaging", 2, 28 if scale == 2 else 34, ("patient", "staff")),
            Room("image", "影像扫描", "imaging", 1 if scale == 2 else 2, 48, ("patient", "staff")),
            Room("control", "控制室", "service_work_area", 1, 18, ("staff",)),
            Room("prep", "检查准备", "patient_preparation", 1, 21, ("patient",)),
            Room("change", "患者更衣", "auxiliary_room", 1 if scale == 2 else 2, 13, ("patient",)),
        ]
    return [
        Room("sample", "采样室", "examination", 3, 22, ("patient", "staff")),
        Room("lab", "标本处理", "laboratory", 2, 40, ("staff",)),
        Room("ecg", "心电检查", "examination", 2, 23, ("patient", "staff")),
        Room("clean", "检测耗材库", "storage", 1, 18, ("clean_supply",)),
        Room("dirty", "标本转运间", "hospital_logistics", 1, 23, ("soiled_material",)),
    ]


def judgment(value):
    return {"value": value, "status": "project_record", "basis": "人工编制的离线测试场景，非实际工程批准条件"}


def region(exterior, note):
    return {"polygon": {"exterior": exterior, "holes": []},
            "origin": {"kind": "test_assumption", "reference": note}}


def site_definition(scale):
    width, depth, inset, notch, gross = ((48, 34, 3, 7, 680), (104, 59, 4, 14, 2350),
                                       (184, 98, 6, 26, 7000))[scale - 1]
    boundary = region([[0, 0], [width, 0], [width, depth - notch // 2],
                       [width - notch, depth - notch // 2], [width - notch, depth], [0, depth]],
                      "独立设定的台阶形合成用地边界")
    buildable = region([[inset, inset], [width - inset, inset], [width - inset, depth - notch // 2 - inset],
                        [width - notch - inset, depth - notch // 2 - inset],
                        [width - notch - inset, depth - inset], [inset, depth - inset]], "假设退让后的可建范围")
    entries = {"public_entry": [0, round(depth * .33)], "staff_entry": [width, round(depth * .54)]}
    if scale > 1:
        entries["service_entry"] = [0, round(depth * .72)]
    return boundary, buildable, entries, gross


class Program:
    """Build a formal program and its explicit instance handoff from a clinical test scenario."""
    def __init__(self):
        self.groups, self.rooms, self.nodes, self.relations, self.paths = [], [], [], [], []
        self.public, self.work, self.public_transit, self.work_transit = {MAIN}, {REAR}, {MAIN}, {REAR}
        self.service_targets = set()

    def group(self, identifier, name):
        self.groups.append({"id": identifier, "name": name})

    def node(self, group, identifier, name, kind, count=1, area=None):
        room_id = identifier if area is not None else None
        if area is not None:
            self.rooms.append({"id": identifier, "name": name, "group_id": group, "count": judgment(count),
                               "unit_net_m2": judgment(area)})
        level = "open_space" if kind in {"corridor", "hall", "entrance"} else "room"
        self.nodes.append({"id": identifier, "name": name, "group_id": group, "room_id": room_id,
                           "quantity": count,
                           "semantics": {"type": kind, "level": level, "known": "confirmed",
                                         "scope": "outpatient", "functional_zone": "unknown"}, "basis_ids": BASIS})

    def edge(self, start, end, kind="access"):
        self.relations.append({"id": f"r{len(self.relations) + 1:03d}", "from_id": start, "to_id": end,
                               "kind": kind, "via_ids": [], "basis_ids": BASIS})

    def rooms_on(self, group, name, specs, adjacent, patient_path, staff_path, service_enabled):
        for room in specs:
            key = f"{group}_{room.code}"
            self.node(group, key, f"{name}{room.name}", room.kind, room.count, room.area)
            self.edge(adjacent, key)
            if patient_path:
                self.public.add(key)
            if staff_path:
                self.work.add(key)
            for kind in room.flows:
                if kind == "patient" and patient_path:
                    self.paths.append((kind, [*patient_path, key]))
                elif kind == "staff" and staff_path:
                    self.paths.append((kind, [*staff_path, key]))
                elif service_enabled and staff_path and kind in {"clean_supply", "soiled_material"}:
                    self.service_targets.add(key)
                    route = [ENTRY[kind], *staff_path[1:], key]
                    self.paths.append((kind, route if kind == "clean_supply" else route[::-1]))

    def cluster(self, group, name, specs, wait_area, services, through=True, pairs=()):
        self.group(group, name)
        gate, branch = f"{group}_wait", f"{group}_branch"
        self.node(group, gate, name + "候诊厅", "hall", area=wait_area)
        self.node(group, branch, name + "科内走廊", "corridor")
        self.edge(MAIN, gate)
        self.edge(gate, branch)
        self.public.update((gate, branch))
        self.public_transit.update((gate, branch))
        rear = None
        if through:
            self.edge(branch, REAR)
            self.work.update((gate, branch))
            self.work_transit.add(branch)
            rear = [ENTRY["staff"], REAR, branch]
        self.rooms_on(group, name, specs, branch, [ENTRY["patient"], MAIN, gate, branch], rear, services)
        for first, second in pairs:
            self.edge(f"{group}_{first}", f"{group}_{second}")
        if {"clean", "dirty"} <= {row.code for row in specs}:
            self.edge(f"{group}_clean", f"{group}_dirty", "separate")

    def topology(self):
        instances = defaultdict(list)
        for row in expand_instances(self.nodes, {})["instances"]:
            instances[row["node_id"]].append(row["id"])
        relations = [{"from_id": a, "to_id": b, "kind": row["kind"]} for row in self.relations
                     for a, b in product(instances[row["from_id"]], instances[row["to_id"]])]
        flows, routes = [], []
        for index, (kind, route) in enumerate(self.paths, 1):
            identifier = f"flow{index:03d}"
            flows.append({"id": identifier, "kind": kind, "route": route, "description": "人工实验流线",
                          "basis_ids": BASIS})
            routes.extend({"flow_id": identifier, "route": list(path)}
                          for path in product(*(instances[key] for key in route)))
        def assignment(identifier, entry, targets, transit):
            return {"id": identifier, "entrance_node_ids": [entry], "target_node_ids": sorted(targets),
                    "transit_node_ids": sorted(transit), "basis_ids": BASIS}

        access = [assignment("public_access", ENTRY["patient"], self.public, self.public_transit),
                  assignment("staff_access", ENTRY["staff"], self.work, self.work_transit)]
        if self.service_targets:
            access.append(assignment("service_access", ENTRY["clean_supply"], self.service_targets, self.work_transit))
        return {"summary": "人工构建的多尺度门诊拓扑", "groups": [row | {"basis_ids": BASIS} for row in self.groups],
                "nodes": self.nodes, "relations": self.relations, "circulation": flows,
                "constraints": [{"id": "lab_width", "kind": "access", "priority": "hard", "entity_ids": [],
                                 "description": "实验开口段至少 1.15 m",
                                 "applies_when": "离线算法实验", "basis_ids": ["width_basis"]}],
                "entrance_assignments": access,
                "basis": [{"id": "program", "kind": "design_judgment", "reference": None,
                           "statement": "人流、医护及物流按测试委托分别指定，禁止凭几何增删通行关系"},
                          {"id": "width_basis", "kind": "brief_requirement", "reference": "lab_opening",
                           "statement": "同一离线实验开口段测量条件适用于全部空间连接"}],
                "open_questions": ["临床工艺、防火、无障碍及其他适用条件需独立专业审查"],
                "instance_plan": {"relations": relations, "circulation": routes, "via": [], "blocking_questions": []}}


def publish_case(store, scale):
    boundary, buildable, entry_points, gross = site_definition(scale)
    program = Program()
    program.group("rail", "公共及后勤交通")
    program.node("rail", MAIN, "门诊主街", "corridor")
    program.node("rail", REAR, "医护及后勤主廊", "corridor")
    for entry, name in (("public_entry", "患者主入口"), ("staff_entry", "医护入口"), ("service_entry", "物流入口")):
        if entry in entry_points:
            program.node("rail", entry, name, "entrance")
            program.edge(entry, MAIN if entry == "public_entry" else REAR)
    for index, name in enumerate(CLINICS[:(2, 4, 8)[scale - 1]], 1):
        program.cluster(f"clinic{index:02d}", name, clinic_rooms((2, 3, 5)[scale - 1], scale),
                        (36, 54, 73)[scale - 1], scale > 1, pairs=(("treat", "prep"),))
    if scale > 1:
        program.cluster("imaging", "影像", technical_rooms("imaging", scale), 55 if scale == 2 else 84,
                        True, pairs=(("control", "prep"),))
    if scale == 3:
        program.cluster("technical", "门诊检验", technical_rooms("lab", scale), 76, True)
    program.group("public", "入口公共服务")
    program.rooms_on("public", "", front_rooms(scale), MAIN, [ENTRY["patient"], MAIN], None, False)
    program.group("staff", "员工和后勤支持")
    program.rooms_on("staff", "", support_rooms(scale), REAR, None, [ENTRY["staff"], REAR], scale > 1)
    site_areas = {name: Polygon(value["polygon"]["exterior"]).area
                  for name, value in (("site_m2", boundary), ("buildable_footprint_m2", buildable))}
    brief = {"summary": "离线算法实验任务书，功能面积及约束均为人工编制",
             "site": {name: judgment(area) for name, area in
                      (site_areas | {"target_gross_floor_m2": gross}).items()},
             "groups": program.groups, "rooms": program.rooms,
             "requirements": [{"id": "lab_opening", "kind": "access", "entity_ids": [],
                               "priority": "required", "status": "project_record",
                               "description": "实验对照用：几何开口段量测宽度至少 1.15 m",
                               "basis": "离线测试条件，非规范净门宽"}],
             "relationships": [], "open_questions": ["所有数据均为专项人工实验输入"], "project_revision": 1}
    store.seed({"project": {"origin": "authored_experimental_scenario", "scale": scale}})
    store.commit("scale-brief", key=BRIEF_KEY, expected_revision=0, value=brief,
                 validate=partial(validate_value, BRIEF_KEY, DESIGN_BRIEF), dependencies=DESIGN_BRIEF.dependencies)
    args = {"expected_revision": 0, "brief_revision": 1, "patch": program.topology()}
    store.publish("scale-topology", key=TOPOLOGY_KEY, expected_revision=0, request=args,
                  produce=partial(PUBLISH_TOPOLOGY.run, args),
                  validate=partial(validate_value, TOPOLOGY_KEY, SPATIAL_TOPOLOGY),
                  dependencies=SPATIAL_TOPOLOGY.dependencies)
    anchors = [{"id": f"topology:{key}:1", "point": point,
                "origin": {"kind": "test_assumption", "reference": "设定的实际场地接驳侧与入口角色"}}
               for key, point in entry_points.items()]
    site = {"units": "m", "frame": "试验局部 XY，南侧 y=0", "project_revision": 1, "boundary": boundary,
            "buildable_areas": [buildable], "entrance_anchors": anchors}
    return {"brief_revision": 1, "topology_revision": 1, "site": site}, (f"topology:{MAIN}:1", f"topology:{REAR}:1")
