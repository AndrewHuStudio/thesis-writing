"""Synthetic benchmark v1. All areas are research assumptions in m², not regulations."""

import json
from pathlib import Path
from core.workspace import ACCEPTANCE
from layout_engine.validation import fingerprint
from tools.commission_input import complete

ROOT = ACCEPTANCE / "spatial-20261221"
SITES = {
    "S": (36, 30, 30, 22, 16, {"全科": 3}),
    "M": (72, 54, 60, 42, 48, {"内科": 5, "外科": 4, "儿科": 4}),
    "L": (112, 88, 96, 70, 105, {"内科": 9, "外科": 8, "儿科": 7, "老年": 6, "五官": 6}),
}


def rectangle(x, y, w, h):
    return dict(polygon=dict(exterior=[[x, y], [x + w, y], [x + w, y + h], [x, y + h]]))


def project(size):
    w, h, b, d, lobby, counts = SITES[size]
    i = "SML".index(size)
    points = {
        "A": [round(w * [0.34, 0.58, 0.42][i]), 0],
        "B": [0, round(h * 0.45)],
        "C": [w, round(h * 0.62)],
        "D": [round(w * 0.75), h],
        "E": [round(w * 0.27), h],
    }
    roads = [
        "南社区步道，西公交，东侧巷",
        "南城市干道，西慢行，东家庭落客",
        "南广场，西公交，东儿科与无障碍落客",
    ][i]
    p = dict(
        layout_site=dict(
            units="m",
            boundary=rectangle(0, 0, w, h),
            buildable_areas=[rectangle((w - b) / 2, (h - d) / 2, b, d)],
            entrance_anchors=[dict(id=k, point=v) for k, v in points.items()],
        ),
        commission=f"{size} 首层。{roads}。A南、B西、C东供公众，北D/E分供医护物资和污物。"
        "坐标东x北y。房间净面积、候诊席数、行程已冻结。重视首次到达、候诊至诊疗、检查回诊、取药回程与洁污交叉。",
        approaches={"public": ["A", "B", "C"], "work": ["D", "E"]},
        scale=counts,
        minimum_lobby=lobby,
        pharmacy=True,
        lab=bool(i),
        imaging=bool(i),
        rooms={},
        trips=[],
        seats={},
    )
    rooms = p["rooms"]

    def add(k, name, kind, service, area, zone, short=2.8, scope="outpatient"):
        rooms[k] = dict(
            name=name,
            kind=kind,
            area=area,
            short=short,
            cap=round(area * 1.55 + 3, 2),
            zone=f"Z{zone:02}",
            scope=scope,
            service=service,
        )

    def trip(k, role, *stops):
        p["trips"].append(dict(id=k, role=role, stops=["@", *stops, "@"]))

    add("R", "挂号收费", "registration", "公共", 12 + 8 * i, 1)
    add("P", "取药", "pharmacy_counter", "药事", 13 + 8 * i, 5)
    add("Q", "调剂药房", "pharmacy", "药事", 16 + 14 * i, 5)
    add("U", "无障碍卫生间", "toilet", "公共", 9, 1, 2.4)
    add("N", "分诊咨询", "triage", "公共", 10 + 6 * i, 1)
    add("O", "医护更衣", "staff_support", "保障", 12 + 10 * i, 11)
    add("K", "清洁库", "storage", "保障", 10 + 7 * i, 12)
    add("Z", "污物暂存", "waste_handling", "保障", 9 + 4 * i, 12, 2.5)
    add("X", "采血检查", "examination", "检查", 14 + 9 * i, 3)
    if i:
        add("Y", "检验室", "laboratory", "检查", 25 * i, 3)
        add("I", "影像检查", "examination", "影像", 38 * i, 3, 4)
        add("V", "楼梯电梯核", "vertical_core", "公共", 32 * i, 14, 4)
        add("F", "母婴室", "service", "儿科", 12, 1)
        add("J", "公共卫生间", "toilet", "公共", 19 * i, 1)
        add("G", "设备间", "equipment_room", "保障", 16 * i, 13)
        trip("upper", "upper", "V")
        trip("family", "family", "F", "W3", "C31", "U")
        trip("lab", "staff", "O", "Y", "X", "I")
    if i == 2:
        for k, name, kind, service, a, z in [
            ("VA", "诊区交通核", "vertical_core", "公共", 46, 14),
            ("US", "超声", "examination", "检查", 28, 3),
            ("EC", "心电图", "examination", "检查", 22, 3),
            ("CT", "CT机房", "examination", "影像", 55, 3),
            ("IC", "影像操作", "office", "影像", 22, 3),
            ("B", "输液", "treatment", "治疗", 78, 4),
            ("H", "留观", "observation", "治疗", 48, 4),
            ("A", "配液", "medication_preparation", "治疗", 22, 4),
            ("D", "轮椅借用", "service", "公共", 18, 1),
            ("L", "消毒供应", "sterile_supply", "保障", 36, 12),
            ("M", "行政值班", "office", "保障", 26, 11),
            ("T", "诊区卫生间", "toilet", "公共", 32, 1),
        ]:
            add(k, name, kind, service, a, z)
        trip("senior", "family", "D", "W4", "C41", "EC", "P", "D")
        trip("infusion", "diagnosis", "R", "W1", "C12", "P", "B", "H")
        trip("scan", "diagnosis", "W2", "C22", "CT", "US", "C22")
        trip("sterile", "logistics", "L", "A", "B")
        trip("upper2", "upper", "VA")
    for n, (dept, count) in enumerate(counts.items(), 1):
        wait = f"W{n}"
        seats = count * 4 if i else 10
        p["seats"][dept] = seats
        add(wait, dept + "候诊", "hall", dept, round(1.8 * seats, 1), 1, 3.2)
        add(f"T{n}", dept + "处置", "treatment", dept, 16 + 4 * i, 4)
        for j in range(1, count + 1):
            k = f"C{n}{j}"
            add(k, f"{dept}诊室{j}", "consultation", dept, 13 + 2 * i, 2, 3)
            extra = ["I" if i and n == 2 else "X", k] if j % 3 == 1 else [f"T{n}"] if j % 3 == 2 else []
            trip(k, "patient", *(["R"] if j % 2 else []), wait, k, *extra, "P")
        trip(f"staff{n}", "staff", "O", f"C{n}1", f"T{n}", "O")
        trip(f"supply{n}", "logistics", "K", f"T{n}")
        trip(f"waste{n}", "waste", f"T{n}", "Z")
    trip("drug", "logistics", "K", "Q", "P")
    trip("desk", "main_counter", "R", "P")
    complete(p, {})
    return p


def frozen(size):
    path = ROOT / (size + ".json")
    data = json.loads(path.read_text("utf8"))
    digest = json.loads(Path(__file__).with_name("freeze.json").read_text("utf8"))
    if fingerprint(data) != digest[size]:
        raise ValueError("Benchmark changed")
    return data


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    digests = {}
    for size in SITES:
        p = project(size)
        path = ROOT / (size + ".json")
        if not path.exists():
            path.write_text(json.dumps(p, ensure_ascii=False, indent=2), "utf8")
        assert json.loads(path.read_text("utf8")) == p
        digests[size] = fingerprint(p)
        print(size, len(p["rooms"]), len(p["trips"]), sum(r["area"] for r in p["rooms"].values()))
    record = Path(__file__).with_name("freeze.json")
    if not record.exists():
        record.write_text(json.dumps(digests, indent=2) + "\n", "utf8")
    for size in SITES:
        frozen(size)
