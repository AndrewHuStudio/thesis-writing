"""Reproduce the Layout14 drawing audit, with dimension evidence kept apart from wall proxies."""

import json
from collections import Counter, defaultdict
from io import BytesIO

import networkx as nx
import numpy as np
import shapely as sh
from PIL import Image

from core.workspace import ACCEPTANCE, ROOT
from experiments.layout11.survey import digest, inputs, load_case
from experiments.layout11.survey_access import PUBLIC
from experiments.layout11.survey_geometry import door_spans
from experiments.layout12.survey_measure import through_public
from tools.layout12.priors import SPLITS_SHA

OUT = ACCEPTANCE / "layout14/precedents"
SURVEY = ACCEPTANCE / "layout12/survey/plans.json"
SURVEY_HASH = "9f8c8485ee77bcf4a17aecffe92e63a7ed2bd6c0f437c7b59e13bc20906ddb56"

# Each axis record contains the crop in original pixels, endpoint ticks and the
# written chain in millimetres. x/y refer to image directions, not geographic axes.
CHAINS = {
    "03": [
        ((238, 231, 1739, 576), [308, 424, 536, 649, 763, 877, 992, 1106], [8100] * 7),
        ((93, 490, 395, 1796), [596, 710, 822, 934, 1044, 1157, 1270, 1384, 1496, 1611, 1725], [8100] * 10),
    ],
    "06": [
        ((2522, 315, 3632, 687), [2604, 2787, 2970, 3155, 3339, 3525], [7800] * 5),
        ((228, 1547, 506, 2054), [1625, 1826, 1998], [8400, 7200]),
    ],
    "12": [
        ((237, 188, 1405, 710), [311, 370, 430, 548, 667, 786, 903, 1021, 1138], [3900] * 2 + [7800] * 6),
        ((1, 1050, 175, 1685), [1143, 1267, 1356, 1445, 1564], [8400, 6000, 6000, 8100]),
    ],
    "15": [
        ((1549, 3060, 2293, 3250), [1622, 1715, 1806, 1897, 1987, 2077, 2165], [8100] * 6),
        ((2155, 630, 2409, 1056), [701, 793, 884, 974], [8100] * 3),
    ],
    "22": [
        ((477, 176, 1972, 577), [561, 755, 948, 1141, 1334, 1530, 1726, 1924], [7800] * 7),
        ((292, 431, 669, 896), [491, 620, 829], [5000, 8100]),
    ],
    "24": [
        (
            (185, 2529, 1812, 3009),
            [279, 453, 628, 803, 980, 1163, 1341, 1518, 1705],
            [8100] * 4 + [8400, 8100, 8100, 8400],
        ),
        ((18, 269, 469, 2195), [352, 532, 708, 883, 1058, 1231, 1404, 1578, 1749, 1922, 2092], [8100] * 10),
    ],
    "26": [
        ((260, 1, 1666, 495), [382, 556, 776, 976, 1152, 1375, 1579], [6600, 8300, 7500] * 2),
        ((15, 489, 469, 1524), [577, 787, 997, 1208, 1417], [8100] * 4),
    ],
}
# Evidence refers only to the indicated segment. A visible column somewhere on
# the plan is insufficient for a claim about a particular chain of dimensions.
EXAMPLES = {
    "02": ("none", (231, 126, 1312, 790), "儿科局部有墙及点状符号，未读出配套轴跨数值。"),
    "03": ("inferred", (890, 410, 2190, 1136), "上沿与左沿均见8100，诊室隔墙约每半跨重复。无完整轴号佐证。"),
    "06": (
        "inferred",
        (816, 3750, 1472, 4550),
        "上沿有连续7800，南侧弧形房间排布独立估算，不能外推局部柱位。",
    ),
    "12": ("inferred", (130, 2000, 1520, 2588), "上沿可读3900和7800，南翼可见连续窄开间及相邻宽间。"),
    "15": ("inferred", (104, 1288, 813, 1660), "右、下边尺寸仅用于比例校核。诊室用途域未确认，单列。"),
    "17": ("none", (106, 1607, 1610, 2541), "局部有柱符号，无可复核的双向尺寸依据。"),
    "22": (
        "inferred",
        (561, 455, 1703, 1149),
        "上沿54600分七段。两跨内约五间，走道两侧成组，端部见护士站。楼层待核。",
    ),
    "24": ("explicit", (245, 1245, 1093, 1792), "A至J轴合计65400。1至11轴有柱符号。仅作结构参照，楼层待核。"),
    "26": ("explicit", (220, 2313, 1556, 2810), "横向尺寸与柱列对位，竖向连续8100。楼层待核。"),
}


def calibrate(record, axis):
    rect, ticks, values = record
    if not (len(ticks) == len(values) + 1 and values and min(values) > 0):
        raise ValueError("Malformed dimension chain")
    if ticks[0] < rect[axis] or ticks[-1] >= rect[axis + 2]:
        raise ValueError("Calibration outside crop")
    scale = (ticks[-1] - ticks[0]) * 1000 / sum(values)
    residuals = np.diff(ticks) * 1000 / np.array(values) / scale - 1
    if scale <= 0 or max(abs(residuals)) > 0.06:
        raise ValueError("Check dimension tick alignment")
    return {
        "crop_px": rect,
        "ticks_px": ticks,
        "segments_mm": values,
        "total_mm": sum(values),
        "px_per_m": scale,
        "max_relative_local_scale_change": round(float(max(abs(residuals))), 5),
    }


def metric(box, sides, scale):
    """Require both directional rulers and unambiguous evidence on the door-bearing side."""
    directions = {s in {"left", "right"} for s in sides}
    if len(directions) != 1 or not scale:
        return None
    x, y, u, v = box
    dx, dy = (u - x) / scale[0], (v - y) / scale[1]
    front, depth = (dy, dx) if True in directions else (dx, dy)
    return {"front_m": round(front, 3), "depth_m": round(depth, 3)}


def quartiles(items):
    if not items:
        return None
    return [round(float(x), 3) for x in np.quantile(items, [0.25, 0.50, 0.75])]


def clinic(item):
    return item["eligible"] and item["scope"] == "outpatient" and item["kind"] == "consultation"


def complete(row):
    return row["floor"] == "首层" and row["category"] == "A" and row["status"] == "accepted"


def metric_summary(records):
    return {
        "n": len(records),
        **{key: quartiles([r[key] for r in records]) for key in ("front_m", "depth_m")},
    }


def host_pairs(entries):
    """Opposite door orientations on one host are clues, not proof of a straight two-sided aisle."""
    result = {}
    for host, named in sorted(entries.items()):
        sides = {s for k, s in named}
        result[host] = {
            "consultations": sorted({k for k, s in named}),
            "opposed": {"left", "right"} <= sides or {"top", "bottom"} <= sides,
            "by_side": {s: sorted(k for k, side in named if side == s) for s in sorted(sides)},
        }
    return result


def structures(row, ann, scale):
    ids = {n["id"]: n for n in row["objects"]}
    shapes = {s["id"]: sh.Polygon(s["polygon_px"]) for s in ann["spaces"]}
    if set(ids) != set(shapes):
        raise ValueError("Unmatched space IDs")
    types = {key: obj["kind"] for key, obj in ids.items()}
    graph = nx.Graph()
    graph.add_nodes_from(ids)
    graph.add_edges_from(row["edges"]["access"])
    spaces = {k for k, n in ids.items() if n["eligible"] and n["level"] == "room"}
    spans = door_spans(ann["relations"], graph, shapes, types, spaces, row["u_px"])
    doors, hosts = defaultdict(set), defaultdict(set)
    for d in spans:
        k = d["room"]
        doors[k].add(d["side"])
        if clinic(ids[k]) and ids[k]["front"] is not None:
            hosts[d["host"]].add((k, d["side"]))
    metrics = []
    for key, sides in sorted(doors.items()):
        obj = ids[key]
        if obj["front"] is None:
            continue
        box = shapes[key].bounds
        dims = metric(box, sides, scale)
        if dims:
            metrics.append(
                {
                    "plan": row["id"],
                    **{k: obj[k] for k in ("id", "name", "kind", "scope")},
                    "box_px": box,
                    "door_sides": sorted(sides),
                    **dims,
                }
            )
    waiting = [k for k, n in ids.items() if "waiting" in n["tags"]]
    distances = through_public(graph, {k for k, t in types.items() if t in PUBLIC}, waiting)
    consult = {k for k, n in ids.items() if clinic(n)}
    pairs = []
    walls = {tuple(sorted(pair)) for pair in row["edges"]["shared_wall"]}
    for a, b in row["wall_candidates"]:
        if a not in spaces or b not in spaces or not {a, b} & consult:
            continue
        if a not in consult:
            a, b = b, a
        ratio = ids[b]["area"] / ids[a]["area"]
        pairs.append(
            {
                "clinic": a,
                "other": b,
                "other_kind": types[b],
                "ratio": round(ratio, 4),
                "explicit_wall": tuple(sorted([a, b])) in walls,
                "access": graph.has_edge(a, b),
                "same_zone": ids[a]["zone"] == ids[b]["zone"]
                and ids[a]["zone"] not in {"unknown", "not_applicable"},
            }
        )
    result = {
        "id": row["id"],
        "floor": row["floor"],
        "category": row["category"],
        "status": row["status"],
        "strict": complete(row) and row["main_share"] >= 0.9,
        "main_share": row["main_share"],
        "consultations": sorted(consult),
        "with_axis": sorted(k for k in consult if ids[k]["front"] is not None),
        "shared_walls": row["edges"]["shared_wall"],
        "proxy_contacts": pairs,
        "door_hosts": host_pairs(hosts),
        "waiting": waiting,
        "hops_from_waiting": {k: distances.get(k) for k in sorted(consult)},
        "public_area_fraction": row["public_area"],
        "branches": row["branches"],
        "same_zone_groups": [p for p in row["patches"] if consult.intersection(p["members"])],
    }
    return result, metrics


def aggregate(plans):
    hosts = [h for plan in plans for h in plan["door_hosts"].values()]
    pairs = [p for plan in plans for p in plan["proxy_contacts"]]
    hops = [h for plan in plans for h in plan["hops_from_waiting"].values() if h is not None]
    return {
        "plans": len(plans),
        "plans_with_consultations": sum(bool(p["consultations"]) for p in plans),
        "consultations": sum(len(p["consultations"]) for p in plans),
        "with_axis": sum(len(p["with_axis"]) for p in plans),
        "raw_shared_walls_all_types": sum(len(p["shared_walls"]) for p in plans),
        "consultation_room_contact_candidates": len(pairs),
        "with_explicit_wall": sum(p["explicit_wall"] for p in pairs),
        "with_access": sum(p["access"] for p in pairs),
        "same_zone": sum(p["same_zone"] for p in pairs),
        "other_kinds": Counter(p["other_kind"] for p in pairs),
        "other_at_least_1_5x": sum(p["ratio"] >= 1.5 for p in pairs),
        "other_at_most_two_thirds": sum(p["ratio"] <= 2 / 3 for p in pairs),
        "hosts": len(hosts),
        "opposing_hosts": sum(h["opposed"] for h in hosts),
        "consultations_per_host": quartiles([len(h["consultations"]) for h in hosts]),
        "plans_with_named_waiting": sum(bool(p["waiting"]) for p in plans),
        "consultations_reached_from_waiting": len(hops),
        "hops_when_reachable": quartiles(hops),
        "public_area_fraction": quartiles([p["public_area_fraction"] for p in plans]),
        "branches": quartiles([p["branches"] for p in plans]),
    }


def save(path, data):
    """Identical reruns are harmless. A changed evidence batch needs another destination."""
    if path.exists():
        if path.read_bytes() != data:
            raise FileExistsError(f"Evidence already exists with different contents: {path}")
    else:
        with path.open("xb") as output:
            output.write(data)


def crop(image, rect, path):
    stream = BytesIO()
    image.crop(tuple(rect)).save(stream, format="PNG")
    save(path, stream.getvalue())


def overlay(key, rect, ann, nodes, path):
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        ),
        f'<image xlink:href="{key}_rooms.png" width="{w}" height="{h}"/>',
        f'<g transform="translate({-x0} {-y0})">',
    ]
    for s in ann["spaces"]:
        node = nodes[s["id"]]
        poly = sh.Polygon(s["polygon_px"])
        cx, cy = poly.representative_point().coords[0]
        if not (x0 <= cx < x1 and y0 <= cy < y1):
            continue
        color = "#006bbe" if node["kind"] == "consultation" else "#006953"
        if node["kind"] in PUBLIC:
            color = "#995600"
        pts = " ".join(f"{x},{y}" for x, y in s["polygon_px"])
        parts += [
            f'<polygon points="{pts}" stroke="{color}" stroke-width="1.5" fill="none"/>',
            (
                f'<text x="{cx:.1f}" y="{cy:.1f}" font-size="10" text-anchor="middle" '
                f'fill="{color}" stroke="white" paint-order="stroke" stroke-width="3">{s["id"]}</text>'
            ),
        ]
    for relation in ann["relations"]:
        if relation["type"] != "access":
            continue
        for op in relation.get("openings", []):
            x, y = op["position_px"]
            if x0 <= x < x1 and y0 <= y < y1 and op["kind"] == "door":
                parts.append(f'<circle cx="{x}" cy="{y}" r="3" fill="#e11b2d" stroke="white"/>')
    save(path, ("\n".join(parts) + "</g></svg>\n").encode())


def evidence(sample, row, ann, out):
    key = row["id"]
    grade, rect, note = EXAMPLES[key]
    scales = [calibrate(rec, axis) for axis, rec in enumerate(CHAINS.get(key, []))]
    if (grade == "none") != (not scales):
        raise ValueError("Missing or inconsistent calibration evidence")
    with Image.open(ROOT.parent / sample["files"]["image"]["path"]) as image:
        if image.size != (ann["image"]["width"], ann["image"]["height"]):
            raise ValueError("Image and annotation size mismatch")
        crop(image, rect, out / f"{key}_rooms.png")
        overlay(key, rect, ann, {n["id"]: n for n in row["objects"]}, out / f"{key}_rooms.svg")
        for label, record in zip("xy", scales):
            crop(image, record["crop_px"], out / f"{key}_{label}.png")
    entry = {
        "title": row["title"],
        "floor": row["floor"],
        "status": row["status"],
        "grade": grade,
        "note": note,
        "rooms_crop_px": rect,
        "dimensions": dict(zip("xy", scales)),
        "files": {k: v for k, v in sample["files"].items() if k in ("image", "annotation")},
    }
    return entry, tuple(c["px_per_m"] for c in scales)


def main(out=OUT):
    samples, reviewed, zones, parts, info = inputs()
    raw = SURVEY.read_bytes()
    if digest(raw) != SURVEY_HASH or info["sources"]["splits.json"] != SPLITS_SHA:
        raise ValueError("Recheck the frozen survey and partition before use")
    rows = {r["id"]: r for r in json.loads(raw) if r["split"] == "train"}
    if set(rows) != {k for k, part in parts.items() if part == "train"} or not EXAMPLES.keys() <= rows.keys():
        raise ValueError("Training sample mismatch")
    out.mkdir(parents=True, exist_ok=True)
    records, images, measured = [], {}, []
    for sample in samples:
        key = sample["sample_id"]
        if key not in rows:
            continue
        ann = load_case(sample, reviewed[key], zones[key])
        row = rows[key]
        scale = None
        if key in EXAMPLES:
            images[key], scale = evidence(sample, row, ann, out)
        plan, metrics = structures(row, ann, scale)
        if key in CHAINS:
            typical = [
                m
                for m in metrics
                if m["kind"] == "consultation"
                and m["scope"] == "outpatient"
                and m["name"] in {"诊室", "门诊诊室"}
            ]
            images[key]["ordinary_outpatient"] = metric_summary(typical)
            images[key]["first_floor_confirmed"] = complete(row)
            images[key]["coherent"] = row["main_share"] >= 0.9
            images[key]["all_consultations_by_scope"] = {
                scope: metric_summary(
                    [m for m in metrics if m["scope"] == scope and m["kind"] == "consultation"]
                )
                for scope in sorted({m["scope"] for m in metrics if m["kind"] == "consultation"})
            }
        records.append(plan)
        measured.extend(metrics)
    summary = {
        "dataset": info["dataset"],
        "partition_seed": info["partition_seed"],
        "splits_sha256": SPLITS_SHA,
        "source_survey": str(SURVEY.relative_to(ROOT).as_posix()),
        "source_survey_sha256": SURVEY_HASH,
        "inputs_sha256": info["sources"],
        "audited_examples": images,
        "all_train": aggregate(records),
        "strict_train": aggregate([p for p in records if p["strict"]]),
        "interpretation": [
            "所有统计只用训练集。图例为目的性抽样，分级只针对已检查的局部尺寸链，其余图纸未作柱网结论。",
            "explicit 表示可读尺寸与轴线或柱列对应，inferred 仅按可读尺寸推测模数，none 表示缺少可核尺度。",
            "x、y 按原图横纵方向分别标定。门面沿门所在边，进深垂直该边。米值为轮廓估计，不能替代净尺寸或结构施工依据。",
            "ordinary_outpatient 限已确认、门位方向唯一、用途域为普通门诊、名称为诊室或门诊诊室。各分位数组均依次为 Q1、中位数、Q3。",
            "strict_train 限首层、A 类、accepted、最大连续片占比至少 0.9。组团按功能域与通行或几何接近关系识别。",
            "几何接触沿用 Layout11 距离 0.05u、接触长度至少 0.4u，u 为案内尺度。只计已确认房间且至少一侧为门诊诊疗类。",
            "同一公共空间上的相向开门只作双侧布置线索。候诊步数只经公共空间并沿复核 access 边计算。缺失不表示不可达。",
            "SVG 蓝色为诊疗类、棕色为公共空间、绿色为其他标注，红点为原标注门位。配套 PNG 保留原图裁切。",
        ],
    }
    for name, data in (("summary", summary), ("rooms", measured), ("plans", records)):
        save(
            out / f"{name}.json",
            (json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode(),
        )
    print(len(records), "train plans,", len(images), "examples,", len(measured), "scaled rooms")
    print(json.dumps(summary["strict_train"], ensure_ascii=False))


if __name__ == "__main__":
    main()
