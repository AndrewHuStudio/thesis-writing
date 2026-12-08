"""Predeclared synthetic briefs and independent design checks for Topology 03-B."""

from experiments.topology03a import confirmed


SOURCES = {
    "zones": "https://www.cfm.va.gov/til/dManual/dmID.pdf#page=34",
    "staff": "https://cfm.va.gov/cfm/til/dGuide/dgUrgCare.pdf#page=35",
}

GROUPS = {"public": "公共服务组", "clinical": "门诊诊疗组", "diagnostic": "检查取药组", "support": "医护与后勤组"}

# id, label, group, type, level, zone, count, unit net m²
SMALL = (
    ("entry", "患者入口", "public", "entrance", "open_space", "Z14", 1, 12),
    ("hallway", "公共走廊", "public", "corridor", "open_space", "Z14", 1, 36),
    ("register", "挂号分诊", "public", "registration", "semi_open_space", "Z01", 1, 12),
    ("wait", "门诊候诊", "clinical", "hall", "open_space", "Z01", 1, 26),
    ("exam", "普通诊室", "clinical", "consultation", "room", "Z02", 2, 15),
    ("treat", "处置室", "clinical", "treatment", "room", "Z04", 1, 18),
    ("nurse", "护士工作站", "clinical", "nurse_station", "semi_open_space", "Z02", 1, 10),
    ("toilet", "患者卫生间", "public", "toilet", "room", "Z01", 1, 8),
)

MULTI = SMALL[:3] + (
    ("wait", "普通门诊候诊", "clinical", "hall", "open_space", "Z01", 1, 40),
    ("exam", "普通诊室", "clinical", "consultation", "room", "Z02", 3, 16),
    ("treat", "门诊处置室", "clinical", "treatment", "room", "Z04", 2, 20),
    ("nurse", "护士工作站", "clinical", "nurse_station", "semi_open_space", "Z02", 1, 14),
    SMALL[-1],
    ("diag_wait", "检查候诊", "diagnostic", "hall", "open_space", "Z01", 1, 30),
    ("lab", "采样室", "diagnostic", "laboratory", "room", "Z03", 1, 18),
    ("image", "影像检查室", "diagnostic", "imaging", "room", "Z03", 1, 32),
    ("pharmacy", "门诊取药窗口", "diagnostic", "pharmacy_counter", "semi_open_space", "Z05", 1, 20),
    ("staff_entry", "医护兼洁供入口", "support", "entrance", "open_space", "Z14", 1, 10),
    ("staff_hall", "医护走廊", "support", "corridor", "open_space", "Z14", 1, 32),
    ("clean", "洁物存储间", "support", "sterile_supply", "room", "Z12", 1, 10),
    ("soiled", "污物暂存间", "support", "waste_handling", "room", "Z12", 1, 10),
    ("service_hall", "污物转运走廊", "support", "corridor", "open_space", "Z14", 1, 22),
    ("service_entry", "污物转运出口", "support", "entrance", "open_space", "Z14", 1, 10),
)
SMALL_ACCESS = (("entry", "hallway"), ("hallway", "register"), ("hallway", "wait"), ("wait", "exam"))
SMALL_SEPARATE = (("entry", "exam"), ("hallway", "exam"), ("exam", "toilet"), ("exam", "treat"))

PATIENT = ("patient-consult", "patient", ("entry", "hallway", "wait", "exam"), True)
PATIENT_TREAT = ("patient-treatment", "patient", ("entry", "hallway", "wait", "treat"), True)
CASE_DEFINITIONS = {
    "primary": {
        "label": "基层全科门诊", "spaces": SMALL, "site": (950, 530, 330),
        "access": SMALL_ACCESS, "separate": SMALL_SEPARATE,
        "flows": (PATIENT, PATIENT_TREAT),
        "relations": (("wait", "treat"), ("hallway", "toilet"), ("wait", "nurse")),
        "professional_avoid": (("wait", "toilet"), ("register", "exam"), ("entry", "treat")),
        "brief_flow": "患者从入口经公共走廊及门诊候诊到各普通诊室与处置室。挂号和患者卫生间由公共区服务。"
                      "宜使护士站能联系候诊，保持诊室私密，避免挂号或卫生间成为诊疗穿行节点。",
    },
    "multi": {
        "label": "多组团综合门诊", "spaces": MULTI, "site": (2800, 1700, 940),
        "access": SMALL_ACCESS + (("staff_entry", "staff_hall"), ("staff_hall", "nurse"),
                                 ("diag_wait", "lab"), ("diag_wait", "image"),
                                 ("service_hall", "service_entry"), ("soiled", "service_hall")),
        "separate": SMALL_SEPARATE + (("clean", "soiled"), ("wait", "soiled"), ("hallway", "staff_hall"),
                                      ("hallway", "service_hall"), ("staff_hall", "service_hall")),
        "flows": (PATIENT, PATIENT_TREAT,
                  ("patient-lab", "patient", ("entry", "hallway", "diag_wait", "lab"), True),
                  ("patient-image", "patient", ("entry", "hallway", "diag_wait", "image"), True),
                  ("patient-pharmacy", "patient", ("entry", "hallway", "pharmacy"), True),
                  ("staff-nurse", "staff", ("staff_entry", "staff_hall", "nurse"), True),
                  ("supply-clean", "clean_supply", ("staff_entry", "staff_hall", "clean"), True),
                  ("waste-out", "soiled_material", ("soiled", "service_hall", "service_entry"), True)),
        "relations": (("wait", "treat"), ("hallway", "toilet"), ("hallway", "diag_wait"),
                      ("hallway", "pharmacy"), ("staff_hall", "clean")),
        "professional_avoid": (("wait", "toilet"), ("register", "exam"), ("entry", "treat"),
                               ("diag_wait", "staff_hall"), ("diag_wait", "service_hall"),
                               ("clean", "service_hall"), ("pharmacy", "service_hall")),
        "brief_flow": "患者由患者入口经公共走廊及所属候诊到各普通诊室、各处置室、采样室和影像检查室，"
                      "由公共走廊联系取药。医护从医护兼洁供入口经医护走廊到护士站，洁供沿同入口及走廊到洁物存储间。"
                      "污物从暂存间经污物转运走廊到专用出口。患者流线避开医护和污物走廊，污物转运避开候诊及洁物存储。",
    },
}


def case_input(case):
    spaces = case["spaces"]
    brief = {
        "summary": f"合成单层{case['label']}。{case['brief_flow']}",
        "project_revision": None, "open_questions": [],
        "site": dict(zip(("site_m2", "buildable_footprint_m2", "target_gross_floor_m2"),
                         map(confirmed, case["site"]), strict=True)),
        "groups": [{"id": key, "name": GROUPS[key]} for key in dict.fromkeys(row[2] for row in spaces)],
        "rooms": [{"id": key, "name": label, "group_id": group, "count": confirmed(count),
                   "unit_net_m2": confirmed(area)} for key, label, group, _, _, _, count, area in spaces],
        "requirements": [{"id": "R-flow", "kind": "circulation", "entity_ids": [],
                          "description": case["brief_flow"], "priority": "required",
                          "status": "user_confirmed", "basis": "合成项目流线任务"}],
        "relationships": [{"from_id": a, "to_id": b, "relation": kind, "status": "user_confirmed",
                           "basis": "合成项目明确空间关系"}
                          for kind, pairs in (("direct_access", case["access"]), ("separate", case["separate"]))
                          for a, b in pairs],
    }
    semantics = [{"room_id": key, "semantics": {"type": kind, "level": level, "known": "confirmed",
                  "scope": "outpatient", "functional_zone": zone}} for key, _, _, kind, level, zone, _, _ in spaces]
    rubric = {key: case[key] for key in ("access", "separate", "flows", "relations", "professional_avoid")}
    return brief, semantics, rubric | {"sources": SOURCES}
