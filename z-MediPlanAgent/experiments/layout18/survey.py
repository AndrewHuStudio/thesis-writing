"""Train-only observations from the reviewed access graph and measured drawing axes."""

import json
from collections import Counter, defaultdict
from statistics import median
from zipfile import ZipFile

from core.workspace import ACCEPTANCE, ROOT
from experiments.layout11.survey import digest, inputs, load_case
from experiments.layout14.precedent import CHAINS, SURVEY, SURVEY_HASH, calibrate, save, structures
from tools.layout12.priors import SPLITS_SHA

OUT = ACCEPTANCE / "layout18/research"
EXAMPLES = {
    "03": (
        (1390, 470, 2220, 1150),
        "晋中市第一人民医院",
        "两条诊廊各接十二间诊室，候诊与护士站在廊口。诊室背向内院或室外，8.1 m 尺寸链可参照，柱位仍需核实。",
    ),
    "06": (
        (2200, 3100, 3560, 4530),
        "鹿邑县第一人民医院",
        "医院街沿中庭两侧通往住院大厅。东南角弧形外墙围合儿科输液区，候诊在其西侧，儿科诊室另接隔离等候室。",
    ),
    "54": (
        (250, 1000, 2310, 3400),
        "埃尔内多学科医疗中心",
        "中央厅连接转向不同的两翼。图左七间全科诊室分接两段通道，图右下八间物理治疗诊室直接面向康复训练厅。",
    ),
}


def host_observations(plan, doors):
    """One host may be shared by several rooms. Require reviewed access to that host."""
    nodes = {r["id"]: r for r in plan["objects"]}
    hosts = defaultdict(set)
    for a, b in plan["edges"]["access"]:
        if nodes[a]["kind"] in {"hall", "corridor"}:
            a, b = b, a
        room = nodes[a]
        if (
            room["eligible"]
            and room["scope"] == "outpatient"
            and room["level"] == "room"
            and (room["kind"], room["zone"]) in {
                ("consultation", "Z02"), ("treatment", "Z02"), ("treatment", "Z04")
            }
            and nodes[b]["kind"] in {"hall", "corridor"}
        ):
            hosts[b].add(a)

    result = []
    for host, members in sorted(hosts.items()):
        keys = sorted(a for a in members if nodes[a]["kind"] == "consultation")
        if not keys:
            continue
        info = doors.get(host, {})
        sides = {s for s, rooms in info.get("by_side", {}).items() if members.intersection(rooms)}
        positioned = sorted(set(info.get("consultations", [])) & set(keys))
        opposed = {"left", "right"} <= sides or {"top", "bottom"} <= sides
        result.append({
            "plan": plan["id"],
            "host": host,
            "room_ids": keys,
            "treatment_ids": sorted(members - set(keys)),
            "waiting": "waiting" in nodes[host]["tags"],
            "exterior": [nodes[a]["perimeter"] for a in keys if nodes[a]["perimeter"] is not None],
            "positioned": positioned,
            "opposed": opposed if len(positioned) >= 2 else None,
            "contacts": sorted([a, b] for a, b in plan["wall_candidates"] if {a, b} <= members),
        })
    return result


def example(sample, ann, plan, scales):
    code = sample["sample_id"]
    crop, title, note = EXAMPLES[code]
    nodes = {r["id"]: r for r in plan["objects"]}
    access = {frozenset(edge) for edge in plan["edges"]["access"]}
    spaces, entrances, openings = [], [], []
    for room in ann["spaces"]:
        r = nodes[room["id"]]
        spaces.append({
            **{k: r[k] for k in ("id", "name", "kind", "zone", "level")},
            "polygon": room["polygon_px"],
        })
    for edge in ann["relations"]:
        if edge["type"] == "entrance":
            entrances.append({
                **{k: edge[k] for k in ("id", "name", "target")},
                "point": edge["position_px"],
            })
        elif edge["type"] == "access" and frozenset((edge["source"], edge["target"])) in access:
            for event in edge.get("openings", []):
                openings.append({
                    "id": event["id"],
                    "kind": event["kind"],
                    "source": edge["source"],
                    "target": edge["target"],
                    "point": event["position_px"],
                })
    return {
        "image": sample["files"]["image"]["path"],
        "width": ann["image"]["width"],
        "height": ann["image"]["height"],
        "px_per_m": scales,
        "crop": crop,
        "title": title,
        "note": note,
        "spaces": spaces,
        "openings": openings,
        "entrances": entrances,
    }


def training_rows(parts, sources):
    if sources["splits.json"] != SPLITS_SHA:
        raise ValueError("Unrecognized source partition")
    if SURVEY.is_file():
        raw = SURVEY.read_bytes()
    else:
        with ZipFile(ROOT / "../docs/layout/layout12/evidence.zip") as z:
            raw = z.read(SURVEY.relative_to(ROOT).as_posix())
    if digest(raw) != SURVEY_HASH:
        raise ValueError("Verify the Layout12 plan survey before computing the prior")
    records = [r for r in json.loads(raw) if r["split"] == "train"]
    plans = {r["id"]: r for r in records}
    if len(records) != 88 or set(plans) != {k for k, p in parts.items() if p == "train"}:
        raise ValueError("Unexpected training references")
    return plans


def dimensions(metrics):
    sheets = defaultdict(list)
    for row in metrics:
        sheets[row["plan"]].append(row)
    estimates = {}
    for attr in ("front_m", "depth_m"):
        estimates[attr] = round(median(median(v[attr] for v in vs) for vs in sheets.values()), 4)
    return {**estimates, "sample_n": len(metrics), "sheets": sorted(sheets)}


def extract():
    samples, access, zones, parts, info = inputs()
    plans = training_rows(parts, info["sources"])
    observed, measured, inputs_used, examples = [], [], {}, {}
    for sample in samples:
        key = sample["sample_id"]
        if key not in plans:
            continue
        plan = plans[key]
        ann = load_case(sample, access[key], zones[key])
        if (plan["floor"] != sample["floor"] or plan["edges"]["access"] != access[key]["access"]
                or {r["id"]: r["zone"] for r in plan["objects"]} != zones[key]):
            raise ValueError("Source mismatch " + key)
        scales = [calibrate(c, i)["px_per_m"] for i, c in enumerate(CHAINS.get(key, []))]
        survey, metrics = structures(plan, ann, scales or None)
        hosts = host_observations(plan, survey["door_hosts"])
        observed.extend(hosts)
        if plan["floor"] == "首层" and plan["status"] == "accepted":
            for row in metrics:
                if (row["kind"] == "consultation" and row["scope"] == "outpatient"
                        and row["name"] in {"诊室", "门诊诊室"} and zones[key][row["id"]] == "Z02"):
                    measured.append(row)
        if key in EXAMPLES:
            examples[key] = example(sample, ann, plan, scales or None)
        inputs_used[key] = {
            "split": "train",
            "floor": plan["floor"],
            "annotation": sample["files"]["annotation"],
            "image": sample["files"]["image"]["sha256"],
            "zones": Counter(zones[key].values()),
            "hosts": len(hosts),
            "clinic_n": len(set(a for h in hosts for a in h["room_ids"])),
        }
    return {
        "version": "layout18.clinic.v1",
        "survey_sha256": SURVEY_HASH,
        "sources": info["sources"],
        "split_seed": info["partition_seed"],
        "taxonomy": info["taxonomy"],
        "plans": inputs_used,
        "hosts": observed,
        "ordinary": measured,
        "dimensions": dimensions(measured),
    }, examples


def main():
    dataset, examples = extract()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in [("examples", examples), ("clinic", dataset)]:
        buf = json.dumps(rows, ensure_ascii=False, indent=2, allow_nan=False, sort_keys=True)
        save(OUT / (name + ".json"), (buf + "\n").encode())
    print(len(dataset["plans"]), len(dataset["hosts"]), dataset["dimensions"])


if __name__ == "__main__":
    main()
