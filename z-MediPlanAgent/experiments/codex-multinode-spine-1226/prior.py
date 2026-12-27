"""Historical soft ranking for the multinode experiment. No model prediction or layout IO."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite, log
from pathlib import Path
from statistics import mean
import sys

HERE = Path(__file__).resolve()
PROFILE = HERE.with_suffix(".json")
SPLIT_HASH = "960e619a73f45e19de3a7ef544e2e596cd6683a15bb893a2de2d179e06dade72"
WORK_TYPES = {"office", "staff_support", "service_work_area", "nurse_station"}


def segments(plan):
    """Staff-facing circulation proxy. A reviewed personnel edge is required at both ends."""
    groups = {o["id"] for o in plan["organizations"] if len(o["members"]) > 1
              and o["kind"] not in {"shared_anchor", "single_named_anchor_not_group"}}
    rows = {r["space_id"]: r for r in plan["room_assignments"]}
    adjacent = defaultdict(set)
    for i, j in plan["original_reviewed_access_edges"]:
        adjacent[i].add(j)
        adjacent[j].add(i)
    for key, row in rows.items():
        if row["source_type"] != "corridor":
            continue
        near = [rows[j] for j in adjacent[key]]
        degree = sum(n["source_type"] == "corridor" for n in near)
        served = {n.get("candidate_organization_id") for n in near} & groups
        if degree and served and any(n["source_type"] in WORK_TYPES for n in near):
            geom = row["geometry"]
            yield len(served), degree, geom["oriented_long_px"] / geom["oriented_short_px"]


def training_sources(split, run):
    train = split["partitions"]["train"]
    excluded = set(split["partitions"]["test"]) | set(split["partitions"]["val"])
    if train != run["partitions"]["train"]["sample_ids"] or set(train) & excluded:
        raise ValueError("Training split mismatch")
    sources = {}
    for source, ids in split["source_groups"].items():
        if not set(ids).intersection(train):
            continue
        if set(ids) - set(train):
            raise ValueError("Training source also present outside training")
        for sid in ids:
            if sid in sources or not sid.isdigit():
                raise ValueError("Invalid training source")
            sources[sid] = source
    if sorted(sources) != sorted(train):
        raise ValueError("Training plans missing from source groups")
    return sources


def summary(by_source, index):
    """Each source gets one vote distributed over its eligible segments."""
    raw = Counter()
    mass = Counter()
    for rows in by_source.values():
        for row in rows:
            value = row[index]
            raw[value] += 1
            mass[value] += 1 / len(rows)
    return {
        "raw": {str(i): raw[i] for i in sorted(raw)},
        "share": {str(i): round(mass[i] / len(by_source), 9) for i in sorted(mass)},
    }


def aspect_quartiles(by_source):
    samples = sorted((aspect, 1 / len(rows)) for rows in by_source.values()
                     for _, _, aspect in rows)
    quartiles = []
    cumulative = 0
    for ratio, weight in samples:
        cumulative += weight
        while len(quartiles) < 3 and cumulative >= len(by_source) * (len(quartiles) + 1) / 4:
            quartiles.append(round(ratio, 6))
    return quartiles


def build():
    """Open individual organization records only after verifying the frozen train whitelist."""
    if str(HERE.parents[2]) not in sys.path:
        sys.path.insert(0, str(HERE.parents[2]))
    from tools.medigraph import DATASETS, FROZEN_RUN, REPO

    run_bytes = (FROZEN_RUN / "run.json").read_bytes()
    run = json.loads(run_bytes)
    raw = (DATASETS / "splits.json").read_bytes()
    if sha256(raw).hexdigest() != SPLIT_HASH or run["split_sha256"] != SPLIT_HASH:
        raise ValueError("Unrecognized frozen split")
    sources = training_sources(json.loads(raw), run)
    root = REPO / "p-平面标注与数据处理" / "organization-history-v1-20261225"
    by_source = defaultdict(list)
    included = 0
    corridors = 0
    fingerprint = sha256()
    for sid, source in sorted(sources.items()):
        content = (root / "full" / sid / "organization.json").read_bytes()
        fingerprint.update(f"{sid} {sha256(content).hexdigest()}\n".encode())
        plan = json.loads(content)
        if (plan["sample_id"], plan["source_group"], plan["schema"]) != (
            sid, source, "historical_organization_review.v1"
        ):
            raise ValueError(f"Mismatched history record for training sample {sid}")
        corridors += sum(r["source_type"] == "corridor" for r in plan["room_assignments"])
        entries = list(segments(plan))
        if entries:
            by_source[source].extend(entries)
            included += 1
    return {
        "schema": "multinode-history/1",
        "organization_root": root.relative_to(REPO).as_posix(),
        "split_seed": run["seed"],
        "split_sha256": SPLIT_HASH,
        "run_sha256": sha256(run_bytes).hexdigest(),
        "train_records_sha256": fingerprint.hexdigest(),
        "population": dict(train_plans=len(sources), train_sources=len(set(sources.values())),
                           training_corridors=corridors, profile_plans=included,
                           profile_sources=len(by_source),
                           eligible_segments=sum(map(len, by_source.values()))),
        "proxy": "Corridor with reviewed walkable links to another corridor, a work type "
                 "and at least one historical multi-room group. Not a verified staff-only route.",
        "work_types": sorted(WORK_TYPES),
        "statistics": "One vote per source, divided equally among eligible segments. "
                      "Historical groups include observed regions and inferred candidates. "
                      "No fixed shape, metre calibration, threshold or extra door is inferred.",
        "loads": summary(by_source, 0),
        "degrees": summary(by_source, 1),
        "aspect_quartiles": aspect_quartiles(by_source),
    }


@lru_cache(maxsize=1)
def _profile():
    profile = json.loads(PROFILE.read_text(encoding="utf8"))
    if profile["schema"] != "multinode-history/1" or profile["split_sha256"] != SPLIT_HASH:
        raise ValueError("Profile not based on frozen training split")
    return profile


def penalty(loads, lengths_m=(), widths_m=(), degrees=()):
    """Low = preferred, never a feasibility check. Optional dimensions use only their ratio."""
    loads, lengths, widths, degrees = map(tuple, (loads, lengths_m, widths_m, degrees))
    if not loads or len(lengths) != len(widths) or (lengths and len(lengths) != len(loads)):
        raise ValueError("Provide one load and optionally a pair of dimensions for every node")
    if degrees and len(degrees) != len(loads):
        raise ValueError("Provide one corridor degree per node")
    if any(v < 0 or not isfinite(v) or int(v) != v for v in loads + degrees):
        raise ValueError("Use nonnegative counts")
    if any(v <= 0 or not isfinite(v) for v in lengths + widths):
        raise ValueError("Use positive lengths")
    p = _profile()

    def surprise(field, values):
        # One pseudo-source for a finite score even outside the observed frequency table.
        shares = p[field]["share"]
        n = p["population"]["profile_sources"]
        return mean(-log((1 + n * shares.get(str(int(v)), 0)) / (n + 1)) for v in values)

    terms = [surprise("loads", loads)]
    if degrees:
        terms.append(surprise("degrees", degrees))
    if lengths:
        reference = p["aspect_quartiles"][1]
        terms.append(mean(abs(log(max(a, b) / min(a, b) / reference)) for a, b in zip(lengths, widths)))
    return mean(terms)


if __name__ == "__main__":
    result = build()
    PROFILE.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(result["population"], result["aspect_quartiles"])
