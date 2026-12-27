"""A commission contains no rooms. Only Analyst can instantiate the function vocabulary."""

from collections import Counter, defaultdict
from math import ceil
import re
from core.tools import ToolError, object_schema, SHORT_TEXT
from layout_engine.site import approach_face, anchors
from layout_engine.validation import fingerprint
from .group_brief import PROJECT, BASE, POS, seq, current, make
from .group_design import number
from .clinical import conditions, reference
from .clinical_program import predict
from .traffic_intent import internal_rooms
from .campus_patterns import site_brief

# Vocabulary and scopes. The live analyst chooses quantities, expected area bands and capacity.
SPECIALTIES = {"全科": "GP", "内科": "IM", "外科": "SU", "耳鼻喉科": "ENT", "眼科": "EYE", "骨科": "ORT"}
PUBLIC = {
    "分诊": "triage",
    "挂号收费": "registration",
    "问询": "service",
    "便民服务": "retail_service",
    "公共卫生间": "toilet",
    "无障碍卫生间": "toilet",
    "综合候诊": "hall",
    "自助服务": "service",
}
CATEGORIES = [
    ("PUB", "Z01", PUBLIC),
    (
        "DX",
        "Z03",
        {
            "影像候诊": "hall",
            "CT机房": "imaging",
            "CT控制": "service_work_area",
            "DR机房": "imaging",
            "摄片控制": "service_work_area",
            "超声": "examination",
            "心电": "examination",
            "阅片": "service_work_area",
            "更衣准备": "patient_preparation",
        },
    ),
    (
        "LAB",
        "Z03",
        {
            "采血候诊": "hall",
            "采血": "examination",
            "标本接收": "laboratory",
            "检验": "laboratory",
            "洗消": "service_work_area",
        },
    ),
    (
        "CARE",
        "Z04",
        {
            "治疗": "treatment",
            "换药": "treatment",
            "处置": "treatment",
            "观察": "observation",
            "护理候诊": "hall",
            "护士站": "nurse_station",
            "输液": "treatment",
            "配液": "medication_preparation",
        },
    ),
    (
        "RX",
        "Z05",
        {
            "取药等候": "hall",
            "取药": "pharmacy_counter",
            "调剂": "pharmacy",
            "药库": "storage",
            "药事咨询": "service",
        },
    ),
    (
        "TEAM",
        "Z11",
        {
            "医护工作": "office",
            "医护更衣": "staff_support",
            "休息": "staff_support",
            "值班": "staff_support",
            "会议": "conference",
        },
    ),
    (
        "OPS",
        "Z12",
        {
            "医疗物资": "storage",
            "清洁物资": "storage",
            "保洁": "staff_support",
            "污物暂存": "waste_handling",
            "污洗": "waste_handling",
        },
    ),
    (
        "MEP",
        "Z13",
        {"设备间": "building_services", "配电": "building_services", "消防控制": "building_control"},
    ),
    (
        "CORE",
        "Z14",
        {
            "客梯": "vertical_core",
            "医护梯": "vertical_core",
            "污物专梯": "vertical_core",
            "楼梯": "vertical_core",
            "候梯厅": "hall",
        },
    ),
]
HOSPITAL = "分诊 超声 检验 护士站 观察 取药等候 取药 调剂 药库 医疗物资 设备间 污洗".split()
STAFF = {
    "护士站",
    "CT控制",
    "摄片控制",
    "配液",
    "医护梯",
    "污物专梯",
    "阅片",
    "标本接收",
    "检验",
    "洗消",
    "调剂",
    "药库",
}
PROGRAM = object_schema(
    **BASE,
    project_revision=POS,
    peak_hour=POS,
    escorts=number(0, 3),
    lobby_minutes=POS,
    visit_minutes=POS,
    lobby=number(5, 500),
    rows=seq(SHORT_TEXT, 1, 95),
    boundary=SHORT_TEXT,
    arrival=SHORT_TEXT,
    workflows=SHORT_TEXT,
    assumptions=SHORT_TEXT,
    distribution=SHORT_TEXT,
    journeys=seq(SHORT_TEXT, 1, 10),
)


def vocabulary(p):
    c = p["commission09"]
    entries = {
        name: (group, zone, kind)
        for group, zone, items in CATEGORIES
        for name, kind in items.items()
        if group != "CORE" or c["beds"] > 0
    }
    for sp in c["specialties"]:
        for suffix, kind in {
            "诊室": "consultation",
            "候诊": "hall",
            "工作": "staff_support",
            "检查": "examination",
            "处置": "treatment",
            "治疗": "treatment",
        }.items():
            entries[sp + suffix] = (SPECIALTIES[sp], "Z02", kind)
    if not c["beds"]:
        entries["慢病随访"] = ("GP", "Z02", "consultation")
        entries = {
            k: v
            for k, v in entries.items()
            if v[0] != "RX" and k not in {"CT机房", "CT控制", "DR机房", "摄片控制"}
        }
    required = "挂号收费 公共卫生间 采血 心电 治疗 医护工作 医护更衣 清洁物资 污物暂存".split()
    required += [k + "诊室" for k in c["specialties"]]
    if c["beds"]:
        required += HOSPITAL
    else:
        required += ["慢病随访", "处置", "换药"]
    if "CT" in c["functions"]:
        required += "问询 便民服务 CT机房 CT控制 DR机房 摄片控制 休息 客梯 楼梯".split()
    if "治疗处置" in c["functions"]:
        required += ["处置"]
    return entries, required


def facts(p):
    c = p["commission09"]
    entries, required = vocabulary(p)
    tax, _, stats = reference()
    return dict(
        task=c,
        site=dict(
            buildable=p["layout_site"]["buildable_areas"][0]["polygon"]["exterior"],
            approaches={k: ["WSEN"[approach_face(p, k)], v] for k, v in anchors(p).items()},
        ),
        minimum_functions=required,
        optional=sorted(entries.keys() - set(required)),
        building_aspects={
            k: [stats[k]["buildings"], stats[k]["building_median"]]
            for k in ("consultation", "hall", "treatment", "examination")
            if k in stats
        },
        scope="最小功能覆盖含本轮模拟采用的操作配套假设，并非规定房间总数。必须有候诊。训练集首层临床空间长短比仅供理解类型，不是面积依据。",
        policy=(
            "普通诊所标准2022第三项，诊室、治疗室、处置室独立，治疗、处置各至少10平方米，另设观察则至少15。"
            if not c["beds"]
            else "综合医院建筑设计标准2025年2月局部修订。未提供可核实的设备表和专科净空，不要声称条文数值。"
        ),
    )


def prescribe(a, p):
    entries, required = vocabulary(p)
    rooms = {}
    by = defaultdict(list)
    counter = Counter()
    records = [re.split(r"[\s,，|/]+", line.strip()) for line in a["rows"]]
    names = [r[0] for r in records]
    errors = []
    if set(names) & {"门厅", "大厅", "门诊大厅"}:
        errors.append("删掉门厅行与行程中的门厅，lobby已单独表达入口")
    unknown = sorted(set(names) - entries.keys())
    if unknown:
        errors.append("以下不在词表，请删或改 " + str(unknown))
    missing = sorted(set(required) - set(names))
    if missing:
        errors.append("补全最小用途 " + str(missing))
    bad = []
    for parts in records:
        try:
            if len(parts) != 5 or not (
                1 <= int(parts[1]) <= 30
                and 3 <= float(parts[2]) <= float(parts[3]) <= 500
                and 1 <= int(parts[4]) <= 300
            ):
                bad.append(parts[0])
        except ValueError:
            bad.append(parts[0])
    if bad:
        errors.append("名称 间数 低端 高端 每间席位，低端至少3，不能零面积或零席位 " + str(bad))
    singles = [
        u[0]
        for u in records
        if len(u) == 5 and u[0] in entries and entries[u[0]][2] == "consultation" and u[4] != "1"
    ]
    if singles:
        errors.append(
            "本轮按独立问诊单元建模，每间一席，末列填写1，多席按独立问诊间数策划，并非每小时接诊量 "
            + str(singles)
        )
    invalid = {
        k
        for line in a["journeys"]
        for k in re.split(r"[ →,，、/]+", line.strip())
        if k not in names or k in STAFF
    }
    if invalid:
        errors.append("行程只填前台实际房名，删除说明或非到访点 " + str(sorted(invalid)))
    if errors:
        raise ToolError("schedule", "重交完整 rows。" + "。".join(errors))
    for line in a["rows"]:
        parts = re.split(r"[\s,，|/]+", line.strip())
        if len(parts) != 5 or parts[0] not in entries:
            raise ToolError("row", line + " 格式需 词表名称 间数 下限 上限 每间席位，不能省略任何项")
        key = parts[0]
        try:
            count = int(parts[1])
            lo = float(parts[2])
            hi = float(parts[3])
            places = int(parts[4])
        except ValueError:
            raise ToolError("row", "后四项只写数字 " + line)
        if not (1 <= count <= 30 and 3 <= lo <= hi <= 500 and 1 <= places <= 300):
            raise ToolError("row", line)
        if key in by:
            raise ToolError("row", "同一用途合并一行 " + key)
        svc, zone, kind = entries[key]
        if key == "综合候诊" and "GP" in [SPECIALTIES[s] for s in p["commission09"]["specialties"]]:
            svc = "GP"
        # Planning allowances until a device schedule and local code review are available.
        width = {"CT机房": 5.4, "DR机房": 4.8, "无障碍卫生间": 2.2, "客梯": 2.5, "楼梯": 3.0}.get(
            key,
            3.1 if kind in ("consultation", "treatment", "examination", "observation", "imaging") else 2.4,
        )
        for idx in range(count):
            counter[svc] += 1
            k = svc + f"{counter[svc]:02}"
            by[key].append(k)
            area = round((lo + hi) * 0.5, 2)
            rooms[k] = dict(
                service=svc,
                zone=zone,
                kind=kind,
                activity=key,
                places=places,
                area=area,
                range_m2=[lo, hi],
                cap=max(hi, width**2, area * 1.6),
                short=width,
                name=key + (str(idx + 1) if count > 1 else ""),
            )
    missing = set(required) - by.keys()
    if not any(v["kind"] == "hall" and "候诊" in v["name"] for v in rooms.values()):
        missing.add("候诊类至少一项")
    if len(by.get("取药等候", [])) > len(by.get("取药", [])):
        raise ToolError("counter", "同一药事单元采用共享取药等候，请用席位表达规模")
    if missing:
        raise ToolError("scope", "缺功能 " + str(sorted(missing)))
    for key, other in [("CT机房", "CT控制"), ("DR机房", "摄片控制")]:
        if len(by.get(key, [])) != len(by.get(other, [])):
            raise ToolError("pair", key + " 与 " + other + " 需一机一控")
    if a["peak_hour"] > 2000 or a["dwell_minutes"] > 120:
        raise ToolError("load", "复核门诊峰小时与门厅停留假设")
    return rooms, by


def journeys(a, rooms, by):
    trips = []

    def add(role, stops):
        if not stops:
            return
        trips.append(
            dict(
                id=f"J{len(trips)+1:02}",
                role=role,
                gate=role if role in ("waste", "staff", "logistics") else "main",
                stops=["@", *stops, "@"],
            )
        )

    for line in a["journeys"]:
        words = re.split(r"[ →,，、/]+", line.strip())
        if any(k not in by or k in STAFF or rooms[by[k][0]]["zone"] in ("Z11", "Z12", "Z13") for k in words):
            raise ToolError("trips", "仅患者实际访问的本版房名用空格分开 " + line)
        add("patient", [by[k][0] for k in words])
    # All patient destinations are verified independently. Additional journeys exercise all departments.
    consult = [k for k, r in rooms.items() if r["kind"] == "consultation" and r["activity"].endswith("诊室")]
    for key in dict.fromkeys(rooms[k]["service"] for k in consult):
        dest = next(k for k in consult if rooms[k]["service"] == key)
        if not any(dest in t["stops"] for t in trips):
            add("patient", [by["挂号收费"][0], dest])

    def first(*keys):
        return [by[k][0] for k in keys if k in by]

    add("staff", first("医护更衣", "医护工作") + consult[:1] + first("护士站", "治疗"))
    add("logistics", [k for k, r in rooms.items() if r["activity"] in ("清洁物资", "医疗物资", "药库")])
    add(
        "waste",
        first("采血", "换药" if "换药" in by else "治疗")
        + [k for k, r in rooms.items() if r["activity"] in ("污物暂存", "污洗", "污物专梯")],
    )
    # Beyond the normal rounds, trace actual hand-offs at the doors. These are staff
    # visits and do not grant specimen transport through a patient-only opening.
    for purpose, chain in [
        ("标本交接", ("采血", "标本接收", "检验")),
        ("护理观察", ("护士站", "观察", "治疗")),
        ("药事作业", ("药库", "调剂", "取药")),
    ]:
        stops = first(*chain)
        if len(stops) > 1:
            add("staff", stops)
            trips[-1]["purpose"] = purpose
    return trips


def program(a, read, *, capacity=False):
    p = current(read, PROJECT, a["project_revision"])
    if "lobby_minutes" in a:
        if a["lobby_minutes"] >= a["visit_minutes"]:
            raise ToolError(
                "duration", "lobby_minutes 是短时经过门厅的分钟数，应少于本层完整就诊 visit_minutes，请复核。"
            )
        a = a | dict(dwell_minutes=a["lobby_minutes"])
    rooms, by = prescribe(a, p)
    trips = journeys(a, rooms, by)
    people = ceil(a["peak_hour"] * (1 + a["escorts"]) * a["dwell_minutes"] / 60)
    assumptions = {k: a[k] for k in ("peak_hour", "escorts", "dwell_minutes", "lobby")}
    if "lobby_minutes" in a:
        assumptions.update(lobby_minutes=a["lobby_minutes"], visit_minutes=a["visit_minutes"])
    brief = assumptions | dict(
        occupants=people,
        sharing=a["distribution"],
        decision=a["decision"],
        room_net=sum(r["area"] for r in rooms.values()),
        per_person=round(a["lobby"] / people, 2),
        adjust=[],
    )
    if capacity:
        from .demand13 import assess

        brief["consultation"] = assess(a["peak_hour"], rooms, a.get("capacity"))
    pp = p | dict(
        rooms=rooms, services=sorted({r["service"] for r in rooms.values()}), brief=brief, trips=trips
    )
    if capacity:
        from .planning_balance import ledger

        brief["balance"] = ledger(pp)
    clinical = conditions(pp, [], "capacity") | dict(requirements=[])
    prediction = predict(rooms)
    from .access_policy import require_ready
    require_ready(prediction)
    b = make(
        {PROJECT: a["project_revision"]},
        problem=pp,
        sharing=a["distribution"],
        waiting=a["workflows"],
        decision=a["decision"],
        prediction=prediction,
        clinical=clinical,
        criteria=a["distribution"],
        analysis={k: a[k] for k in ("boundary", "arrival", "workflows", "assumptions")},
        context=site_brief(pp),
        staff_only=sorted(k for k, r in rooms.items() if r["activity"] in STAFF),
        proposed=dict(
            rows=a["rows"],
            journeys=a["journeys"],
            adoption="仅模拟测试自动采用，待设计确认",
            source=fingerprint(p),
        ),
    )
    b["patient_destinations"] = sorted(set(rooms) - internal_rooms(b))
    return b
