"""Metric commissions for growth. Programmes carry no room positions, hosts or circulation graph."""

from shapely import box, Point, Polygon
from shapely.affinity import scale

from experiments.layout05_cases import fact
from experiments.layout06_cases import site
from experiments.layout07_cases import commission, SUPPORT, PUBLIC
from tools.layout_design import polygon

ORIGIN = "07 B–F 单层构造委托。净面积点值，室外退界后另扣固定物。"
SPECIALTIES = [
    "全科",
    "内科",
    "妇儿",
    "骨科",
    "外科",
    "眼科",
    "耳鼻喉",
    "心血管",
    "神经内科",
    "皮肤科",
    "康复",
    "呼吸",
]
ADDITIONAL = [
    [("骨密度检查", "examination", 24), ("石膏室", "treatment", 30), ("放射检查", "imaging", 45)],
    [("换药", "treatment", 20), ("门诊手术", "operating_room", 36), ("准备室", "patient_preparation", 24)],
    [("验光", "examination", 24), ("暗室", "examination", 18), ("视力检查", "examination", 30)],
    [("听力检查", "examination", 24), ("内镜", "examination", 30), ("雾化", "treatment", 20)],
    [("心超", "imaging", 30), ("动态心电", "examination", 24), ("运动试验", "examination", 30)],
    [("脑电", "examination", 24), ("肌电", "examination", 24), ("神经检查", "examination", 20)],
    [("激光治疗", "treatment", 30), ("光疗", "treatment", 24), ("过敏原检测", "examination", 24)],
    [("康复评定", "examination", 24), ("理疗", "rehabilitation", 36), ("作业治疗", "rehabilitation", 36)],
    [("肺功能", "examination", 30), ("呼吸治疗", "treatment", 24), ("雾化", "treatment", 24)],
]
CASES = {
    "S": (1, 56, 68, 1, "plain"),
    "D": (2, 83, 80, 2, "cut"),
    "T": (3, 106, 88, 3, "plain"),
    "L": (5, 139, 112, 3, "arc"),
    "XL": (7, 162, 128, 3, "courts"),
    "XXL": (10, 186, 142, 3, "cut"),
    "R": (4, 113, 96, 3, "courts"),
}


def parcel(w, h, n, shape, offset=0, margin=6, cut=0.25):
    net = box(margin, margin, w - margin, h - margin)
    fixed = []
    if shape == "arc":
        net = scale(Point(w / 2, h / 2).buffer(1, quad_segs=24), w / 2 - margin, h / 2 - margin)
    if shape == "cut":
        net = net - box(w * (1 - cut), h * 0.56, w, h)
    if shape == "courts":
        for x, y in ((0.38, 0.46), (0.63, 0.62)):
            a, b = round(x * w), round(y * h)
            fixed.append(box(a - 5, b - 6, a + 5, b + 6))
    if shape == "skew":
        net = Polygon(
            [(margin, margin), (w - margin, margin), (w * 0.82, h - margin), (w * 0.17, h - margin)]
        )
    anchors = {"lobby": [w * (0.5 + offset), 0], "team": [w * 0.28, h], "supply": [w * 0.76, h]}
    p = site(w, h, dict(list(anchors.items())[:n]), net)
    s = p["layout_site"]
    for i, g in enumerate(fixed):
        row = site(w, h, {}, net, g)["fixed_objects"][0]
        p["fixed_objects"].append(row | dict(id=f"fixed{i}"))
    for r in [s["boundary"], *s["buildable_areas"], *s["entrance_anchors"], *p["fixed_objects"]]:
        r["origin"]["reference"] = ORIGIN
    return p


def synthetic(groups, project, variation=0):
    site_spec = project["layout_site"]
    entries = site_spec["entrance_anchors"]
    spec = dict(
        engine="district",
        room_types={},
        public_rooms=[],
        mandatory_halls=[],
        entrance_roles=dict(zip((a["id"] for a in entries), ("patient", "staff", "logistics"))),
    )
    project.update(waiting_units=[], minimum_waiting_seats=0, joint_program=spec, prohibited_transit=[])
    project["layout_interfaces"] = [
        dict(
            id="dispense",
            kind="service",
            from_id="brief:p1A:1",
            to_id="brief:p2A:1",
            origin=dict(kind="project_record", reference=ORIGIN),
        )
    ]

    def confirmed(x):
        return fact(x) | dict(status="project_record", basis=ORIGIN)

    brief = dict(
        summary=ORIGIN,
        project_revision=1,
        groups=[],
        rooms=[],
        relationships=[],
        requirements=[],
        open_questions=[],
        site=dict(
            site_m2=confirmed(polygon(site_spec["boundary"]).area),
            buildable_footprint_m2=confirmed(polygon(site_spec["buildable_areas"][0]).area),
            target_gross_floor_m2=dict(value=None, status="pending", basis="不核含墙总建面"),
        ),
    )
    for i in range(groups):
        name = SPECIALTIES[i]
        g = chr(65 + i)
        brief["groups"].append(dict(id=g, name=name))

        def add(prefix, title, kind, area, quantity=1, public=False):
            key = prefix + g
            brief["rooms"].append(
                dict(
                    id=key, group_id=g, name=title, count=confirmed(quantity), unit_net_m2=confirmed(area)
                )
            )
            spec["room_types"][key] = kind
            if public:
                spec["public_rooms"].append(key)
            if kind != "hall":
                project["prohibited_transit"].extend(f"brief:{key}:{j+1}" for j in range(quantity))
            return key

        n = 5 + (i + variation) % 3
        hall = add("wait", name + "候诊", "hall", 54 + 6 * (n - 5))
        clinics = [
            add("clinic", name + "诊室", "consultation", 18, n),
            add("first", name + "初诊", "consultation", 18, 2),
        ]
        for j, (label, t, area) in enumerate((PUBLIC + ADDITIONAL)[i]):
            add(f"p{j}", label, t, area, public=True)
        for j, (label, t, area) in enumerate(SUPPORT):
            add(f"s{j}", name + label, t, area)
        add("store", name + "库房", "storage", 15)
        add("office", name + "办公室", "office", 15)
        if groups >= 5:
            # First-floor links to vertical circulation are part of the requested schedule.
            if i % 2 == 0:
                add("lift", name + "电梯厅", "vertical_core", 30, public=True)
                add("stair", name + "楼梯", "vertical_core", 24, public=True)
            if i % 3 == 0:
                add("watch", name + "留观", "observation", 36)
                add("drug", name + "配药", "medication_preparation", 18)
        project["waiting_units"].append(dict(hall=f"brief:{hall}:1", serves=clinics, minimum_seats=n + 1))
        project["minimum_waiting_seats"] += n + 1
    return dict(brief=brief, project=project)


def job(label):
    if label in ("M", "N", "H"):
        case = commission(label)
        case.pop("patch")
        case["project"]["joint_program"]["engine"] = "district"
        return case
    n, *site_args = CASES[label]
    return synthetic(n, parcel(*site_args))
