"""Independent commissioning agent. No design tools or generated plans are read when drawing sites."""

import argparse
import json
from datetime import UTC, datetime
from hashlib import sha256
from math import sqrt
from pathlib import Path
from random import Random

from shapely import Polygon, box

from core.workspace import ACCEPTANCE

BANDS = ((10, 25), (25, 50), (50, 80), (80, 120), (120, 180), (180, 250))
SCALES = ("社区诊所", "小型门诊", "中型门诊组团", "综合门诊", "大型医院门诊首层", "区域医疗中心门诊首层")
SERVICES = (
    "全科",
    "内科",
    "儿科",
    "眼科",
    "外科",
    "骨科",
    "妇科",
    "耳鼻喉科",
    "皮肤科",
    "心内科",
    "康复科",
    "神经内科",
)
GROUPS = (1, 2, 4, 6, 8, 12)
ENTRIES = ("lobby", "team", "supply")


def schedule(scale, rng=None):
    """The detailed client's space inventory. No axes, door hosts or circulation design."""
    rows = []
    count = GROUPS[scale]
    groups = list(SERVICES[:count])
    if rng is not None and count > 2:
        groups[2:] = rng.sample(SERVICES[2:], count - 2)
    for index, group in enumerate(groups):

        def add(name, kind, m2, count=1, group=group):
            rows.append({"group": group, "name": name, "kind": kind, "count": count, "area": m2})

        n = 6 if rng is None else rng.choice([5, 7, 8])
        add("候诊厅", "hall", 48 if rng is None else 12 + 6 * n)
        add("诊室", "consultation", 18 if rng is None else rng.choice([17, 18, 20, 21]), n)
        add("分诊台", "nurse_station", 15)
        add("卫生间", "toilet", 18)
        add("清洁间", "sterile_supply", 15)
        add("污物暂存", "waste_handling", 15)
        add("医护休息室", "staff_support", 18)
        add("库房", "storage", 15)
        add("治疗室", "treatment", 24)
        add("检查室", "examination", 24)
        if index == 0:
            add("挂号收费", "registration", 24)
            add("药房", "pharmacy", 36)
            add("取药区", "pharmacy_counter", 18)
        else:
            add("办公室", "office", 18)
            add("检验室" if index == 1 else "专科检查", "laboratory" if index == 1 else "examination", 30)
            add("处置室", "treatment", 21)
    return rows


def commission(scale, level, rng=None):
    low, high = BANDS[scale]
    subject = f"拟建单层{SCALES[scale]}，实体用房约{low}至{high}间，另计候诊厅和交通。"
    if level == "A":
        return {"request": subject + "希望居民初诊和复诊都方便，请结合场地自主策划并交付平面。"}
    if level == "B":
        names = "、".join(SERVICES[: GROUPS[scale]])
        return {"request": subject + f"请设置{names}、检验和取药服务，缩短就诊步行，医护尽量不穿候诊。"}
    rows = schedule(scale, rng)
    groups = "、".join(r["group"] for r in rows if r["kind"] == "hall")
    detail = "每科设诊室6间各18，以下各1间，候诊厅48、"
    if rng is not None:
        counts = "、".join(
            f"{r['group']}{r['count']}间各{r['area']}" for r in rows if r["kind"] == "consultation"
        )
        halls = "、".join(f"{r['group']}{r['area']}" for r in rows if r["kind"] == "hall")
        detail = f"诊室按科配置，{counts}。候诊厅每科1处，{halls}。每科另有以下用房各1间，"
    extra = "全科另设挂号收费24、药房36、取药区18，药房和取药区须共墙。"
    if GROUPS[scale] > 1:
        extra += "除全科外，各科另设办公室18、处置室21和专科检查30各1间，内科将其中的专科检查换成检验室30。"
    return {
        "request": subject
        + f"科室有{groups}。以下数字为每间目标净面积（平方米）。"
        + detail
        + "分诊台15、卫生间18、清洁间15、污物暂存15、"
        "医护休息室18、库房15、治疗室24、检查室24。" + extra,
        "schedule": rows,
        "required": [["药房", "取药区"]],
    }


def project(parcel, envelope, points, fixed=(), reference="独立抽取的合成边界、退界、保留区及入口。"):
    def ring(line):
        return [list(p) for p in list(line.coords)[:-1]]

    def region(geom):
        poly = {"exterior": ring(geom.exterior), "holes": [ring(line) for line in geom.interiors]}
        return {"polygon": poly, "origin": {"kind": "test_assumption", "reference": reference}}

    anchors = [
        {
            "id": f"topology:{name}:1",
            "point": list(point),
            "origin": {"kind": "test_assumption", "reference": "实验接近点，非原建筑入口。"},
        }
        for name, point in zip(ENTRIES, points)
    ]
    site = {
        "units": "m",
        "frame": "Local XY, east X north Y",
        "boundary": region(parcel),
        "buildable_areas": [region(envelope)],
        "entrance_anchors": anchors,
    }
    objects = [dict(id=f"fixed{i}", kind=kind, **region(g)) for i, (kind, g) in enumerate(fixed)]
    return {"layout_site": site, "fixed_objects": objects}


def dimensions(rng, scale):
    area = 17 * GROUPS[scale] * rng.uniform(84, 108)
    aspect = rng.uniform(1.13, 1.54)
    return round(sqrt(area * aspect)), round(sqrt(area / aspect)), rng.randint(4, 7)


def live(seed: str):
    """Nine fully synthetic briefs eligible for model runs. No external source geometry."""
    tasks = []
    for scale in (0, 2, 4):
        for level, form in zip("ABC", ("rectangle", "notch", "skew")):
            key = f"L{scale}{level}"
            token = f"{seed}/{key}"
            rng = Random(token)
            w, h, margin = dimensions(rng, scale)
            w, h = w + 2 * margin, h + 2 * margin
            edge = box(0, 0, w, h)
            if form == "notch":
                edge -= box(0.82 * w, 0.75 * h, w, h)
            if form == "skew":
                edge = Polygon([(0, 0), (w, 0), (0.92 * w, h), (0.04 * w, h)])
            points = [
                (w * rng.uniform(0.38, 0.62), 0),
                (w * rng.uniform(0.17, 0.32), h),
                (w * rng.uniform(0.58, 0.74), h),
            ]
            envelope = edge.buffer(-margin, join_style="mitre")
            tasks.append(
                dict(
                    id=key,
                    source="synthetic",
                    scale=scale,
                    level=level,
                    seed=token,
                    form=form,
                    setback_m=margin,
                    project=project(edge, envelope, points),
                    **commission(scale, level),
                )
            )
    return tasks


FORMS = [
    (0, "rectangle"),
    (1, "notch"),
    (2, "skew"),
    (3, "arc"),
    (4, "courts"),
    (5, "urban"),
    (1, "L"),
    (3, "T"),
    (5, "polygon"),
]


def make(seed: str):
    """21 detailed briefs for blind tool validation. The live trial separately covers A/B/C."""
    from .sites import OUTLINES, from_image, synthetic

    tasks = []
    for index, sample in enumerate(OUTLINES):
        for source, code in (("outline_proxy", "O"), ("derived", "D")):
            key = f"{code}{index}"
            token = f"{seed}/{key}"
            rng = Random(token)
            margin = rng.randint(4, 7)
            target = 17 * GROUPS[index] * rng.uniform(84, 108)
            land, face, anchors, fixed, origin = from_image(sample, target, margin, code == "D", rng)
            p = project(land, face, anchors, fixed, "原图外缘代理。红线、退界和米制缩放均为实验条件。")
            if code == "O":
                for row in p["layout_site"]["entrance_anchors"]:
                    row["origin"]["reference"] = "将原图标注入口投影到实验红线，非实测道路接驳点。"
            tasks.append(
                dict(
                    id=key,
                    source=source,
                    scale=index,
                    level="C",
                    seed=token,
                    form=sample,
                    origin=origin,
                    setback_m=margin,
                    project=p,
                    **commission(index, "C"),
                )
            )

    for i, (index, form) in enumerate(FORMS):
        key = f"S{i:02}"
        token = f"{seed}/{key}"
        rng = Random(token)
        w, h, margin = dimensions(rng, index)
        conditions = synthetic(form, w + margin * 2, h + margin * 2, margin, rng)
        tasks.append(
            dict(
                id=key,
                source="synthetic",
                scale=index,
                level="C",
                seed=token,
                form=form,
                setback_m=margin,
                project=project(*conditions),
                **commission(index, "C", rng),
            )
        )
    return tasks


def change(seed: str, plan: dict):
    """The client's first inspection happens after delivery. Draw only from real openings."""
    rng = Random(seed)
    rooms = {r["id"]: r for r in plan["rooms"] if r["kind"] not in ("corridor", "hall")}
    choices = [
        (door["id"], key)
        for door in plan["doors"]
        if door["kind"] == "single"
        for key in door["spaces"]
        if key in rooms
    ]
    if not choices:
        raise ValueError("No single-leaf room door in the delivered plan")
    door_id, key = rng.choice(sorted(choices))
    room = rooms[key]
    wishes = {
        "widen": "搬运物品时门口偏窄，请加宽这道门，实际通行净宽也要增加。",
        "reverse": "原来的门扇开向不方便，请改到另一侧铰接，保留平开方式。",
        "sliding": "开门时希望少占房间空间，请把这道门换成推拉门。",
    }
    action = rng.choice(list(wishes))
    request = (
        f"{room['group']}的{room['name']}（{key}）门 {door_id} 需要调整。"
        + wishes[action]
        + "其余房间的位置和编号请保留，重新检查通行和家具。"
    )
    return {"request": request, "room_id": key, "door_id": door_id, "action": action, "seed": seed}


def issue(folder, kind, seed):
    """Standalone immutable input archive. Experiment runners can use make/live directly."""
    batch = {"live": live, "make": make}[kind](seed)
    folder.mkdir(parents=True, exist_ok=False)
    record = {"kind": kind, "seed": seed, "issued": datetime.now(UTC).isoformat(), "cases": batch}
    data = json.dumps(record, ensure_ascii=False, indent=2).encode()
    (folder / "commissions.json").write_bytes(data)
    (folder / "SHA256").write_text(sha256(data).hexdigest(), "ascii")


def read_case(folder, key):
    data = (folder / "commissions.json").read_bytes()
    if sha256(data).hexdigest() != (folder / "SHA256").read_text("ascii"):
        raise ValueError("The client commission file no longer matches its recorded hash")
    matches = [row for row in json.loads(data)["cases"] if row["id"] == key]
    if len(matches) != 1:
        raise ValueError(f"Unknown or duplicated case {key}")
    return matches[0]


def log_event(folder, key, status, payload):
    if status not in ("timeout", "failed", "rework", "passed"):
        raise ValueError(status)
    read_case(folder, key)
    event = {"case": key, "status": status, "timestamp": datetime.now(UTC).isoformat(), "detail": payload}
    with (folder / "events.jsonl").open("a", encoding="utf8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", help="one directory name under workspace/acceptance/layout10-test-agent")
    verbs = parser.add_subparsers(dest="verb", required=True)
    draw = verbs.add_parser("issue")
    draw.add_argument("kind", choices=("make", "live"))
    draw.add_argument("seed")
    for verb in ("inspect", "change", "timeout", "failed"):
        command = verbs.add_parser(verb)
        command.add_argument("key")
        if verb in ("inspect", "change"):
            command.add_argument("plan", type=Path, help="raw plan JSON")
        else:
            command.add_argument("reason")
        if verb == "change":
            command.add_argument("seed")
    args = parser.parse_args()
    if Path(args.batch).name != args.batch or args.batch in ("", ".", ".."):
        parser.error("Select one batch name")
    folder = ACCEPTANCE / "layout10-test-agent" / args.batch
    if args.verb == "issue":
        issue(folder, args.kind, args.seed)
        print(folder / "commissions.json")
        return
    if args.verb in ("failed", "timeout"):
        log_event(folder, args.key, args.verb, {"reason": args.reason})
        return
    from .audit_site import check

    case = read_case(folder, args.key)
    content = args.plan.read_bytes()
    plan = json.loads(content)
    result = check(case, plan)
    status = "passed" if result["ok"] else "failed"
    if args.verb == "change" and result["ok"]:
        result["revision_request"] = change(args.seed, plan)
        status = "rework"
    result["plan_sha256"] = sha256(content).hexdigest()
    log_event(folder, args.key, status, result)
    print(json.dumps(result, ensure_ascii=False))
    if not result["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
