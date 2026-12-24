"""Auditable in-sample counts. Never infer department instances from a taxonomy class."""

import json
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from tools.medigraph import DATASETS, REPO, MODEL_DIR


def assets():
    train = json.loads((DATASETS / "splits.json").read_bytes())["partitions"]["train"]
    index = json.loads((DATASETS / "manifest.json").read_bytes())["samples"]
    return {r["sample_id"]: r["files"] for r in index if r["sample_id"] in train}


def source(files, name):
    record = files[name]
    path = REPO / record["path"]
    if sha256(path.read_bytes()).hexdigest() != record["sha256"]:
        raise ValueError(record["path"])
    return path


def labelled_pairs():
    sys.path.insert(0, str(MODEL_DIR / "data_processing"))
    try:
        from research_dataset import ResearchDataset

        dataset = ResearchDataset()
    finally:
        sys.path.pop(0)
    index = assets()
    by_plan = defaultdict(dict)
    for line in (DATASETS / "space_semantics.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        if row["sample_id"] in index:
            by_plan[row["sample_id"]][row["space_id"]] = row
    counts = defaultdict(dict)
    coverage = {}
    for plan in dataset.plans("train"):
        sid = plan.sample_id
        records = by_plan[sid]
        annotation = json.loads(source(index[sid], "annotation").read_bytes())
        annotated = {r["id"]: r["name"] for r in annotation["spaces"]}
        if set(records) != set(plan.space_ids) or not set(records) <= set(annotated):
            raise ValueError(("space alignment", sid))
        source(index[sid], "image")
        coverage[sid] = dict(
            nodes=len(records),
            positive=len(plan.positive_pairs),
            negative=len(plan.negative_pairs),
            excluded=sorted(annotated.keys() - records.keys()),
        )
        for label, pairs in enumerate((plan.positive_pairs, plan.negative_pairs)):
            for i, j in pairs:
                a, b = (records[plan.space_ids[n]] for n in (i, j))
                if a["known"] != "confirmed" or b["known"] != "confirmed":
                    continue
                key = "/".join(sorted([a["type"], b["type"]]))
                counts[key].setdefault(sid, [0, 0])[label] += 1
    result = {}
    for key, rows in counts.items():
        pos, neg = map(sum, zip(*rows.values()))
        result[key] = dict(positive=pos, denominator=pos + neg, plans=rows)
    return dict(seed=dataset.seed, split=dataset.split_sha256, coverage=coverage, types=result)


if __name__ == "__main__":
    from core.workspace import ACCEPTANCE

    with (ACCEPTANCE / sys.argv[1] / "pairs.json").open("x", encoding="utf8") as stream:
        json.dump(labelled_pairs(), stream, ensure_ascii=False, indent=2)
