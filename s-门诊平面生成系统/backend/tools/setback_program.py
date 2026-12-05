"""Editable ordinary outpatient single-zone schedule for an otherwise empty brief."""
from math import floor

from domain.construction_scale import floor_area, room_budget
from domain.floor_draft import site_areas
from domain.inputs import DesignError, validate_program


# Concept-design assumptions for this outpatient profile. No clinical standard is implied.
SPACES = (
    ("waiting", "候诊", "hall", 30, 34),
    ("triage", "挂号分诊", "triage", 12, 14),
    ("consult", "诊室", "consultation", 14, 16),
    ("treatment", "处置室", "treatment", 16, 18),
    ("pharmacy", "发药室", "pharmacy_counter", 14, 16),
    ("wc", "卫生间", "toilet", 10, 12),
    ("store", "洁物库", "storage", 8, 10),
    ("staff", "工作人员室", "staff_support", 10, 12),
    ("waste", "污物暂存", "waste_handling", 6, 8),
)


def propose_from_setback(source, scale, vocabulary):
    limits = site_areas(source.get("site_redline"), source["building_setback"])
    gross = floor_area(scale, limits["buildable_area_m2"])
    corridor = round(gross * .28, 2)
    reserve = round(gross * .08, 2)
    net = gross - corridor - reserve
    fixed = sum((lo + hi) / 2 for key, _, _, lo, hi in SPACES if key != "consult")
    consults = floor((net - fixed) / 15 + 1e-8)
    if not 1 <= consults <= 4:
        raise DesignError(f"首层预算为 {gross:g} m²。按当前定位算得 {max(0, consults)} 间诊室；"
                          "请调整房间配置，或使用整层需求草稿编制多个功能区。")
    rooms = []
    for code, name, kind, low, high in SPACES:
        count = consults if code == "consult" else 1
        for i in range(1, count + 1):
            rooms.append(dict(id=f"{code}-{i}", name=f"{i}号{name}" if count > 1 else name, type=kind,
                              min_area_m2=low, max_area_m2=high, source="普通门诊试排假设，可修改"))
    assumptions = ["暂按以普通门诊为主要功能的首层单区配置；其他院级功能另行核定。",
                   "房间净面积按区间中值编制；走廊暂留 28%，墙体及机动暂留 8%。",
                   "入口默认取退线最长边的中点；走廊宽 2.4 m，门洞宽 1.2 m，均为试排设定。",
                   "每间房经走廊可达；房间之间的直接连通须另行指定。"]
    program = validate_program(dict(rooms=rooms, assumptions=assumptions, corridor_width_m=2.4,
                                    door_width_m=1.2, patient_route=["@entry", "consult-1"],
                                    case_name="普通门诊首层"), vocabulary["types"], draft=True)
    budget = room_budget(scale, limits, rooms, corridor, reserve)
    if note := budget["scale"].get("allocation_note"):
        program["assumptions"].append(note)
    return dict(program, floor_budget=budget)
