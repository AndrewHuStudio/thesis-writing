"""Rebuild the fixed comparison matrix. All proposals, including rejections, keep their receipts."""

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from experiments.layout12.commissions import questions
from tools.layout14.generate import generate

BASE = Path("workspace/acceptance/layout14")


def write(path, obj):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8"
    )


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def one(root, raw, form, mode, stitch=True, central=False):
    label = "-".join([raw["id"], form, mode, "seam" if stitch else "solo"]) + ("-central" if central else "")
    out = root / label
    out.mkdir(parents=True, exist_ok=True)
    write(out / "request.json", raw)
    t = time.monotonic()
    res = generate(raw, form, mode, stitch, central)
    for key, name in [
        ("case", "input"),
        ("plan", "r01"),
        ("report", "review01"),
        ("check", "check"),
        ("trials", "trials"),
    ]:
        if res[key] is not None:
            write(out / (name + ".json"), res[key])
    summary = {
        "label": label,
        "ok": res["ok"],
        "issues": res["issues"],
        "elapsed": round(time.monotonic() - t, 3),
    }
    if res["plan"]:
        summary.update(pitch=res["plan"]["grid"]["pitch"], digest=res["plan"]["digest"])
    write(out / "result.json", summary)
    return summary


def jobs(stage):
    requests = questions()
    if stage == "probe":
        for name in ["Base", "Medium", "Campus", "Regional"]:
            for form in ["forum", "street", "ring", "elbow", "court", "twin"]:
                yield requests[name], form, "fixed"
        yield requests["Base"], "forum", "free"
        yield requests["Medium"], "forum", "free"
    elif stage == "compare":
        for name in ["Base", "Mixed", "Medium", "Large", "Campus", "Regional"]:
            for mode in ["free", "fixed", "joint"]:
                for stitch in [False, True]:
                    yield requests[name], "forum", mode, stitch
            if name in ("Medium", "Large", "Campus", "Regional"):
                yield requests[name], "forum", "joint", True, True
    elif stage == "forms":
        for name in ["Base", "Medium", "Campus", "Regional"]:
            for form in ["street", "court", "elbow", "ring", "twin"]:
                yield requests[name], form, "joint"
        for name in ["Skew", "Narrow", "Garden", "Equipment", "Special", "More"]:
            yield requests[name], "court" if name == "Garden" else "forum", "joint"
    else:
        raise ValueError(stage)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("stage")
    p.add_argument("batch")
    p.add_argument("-j", type=int, default=10)
    args = p.parse_args()
    root = BASE / "runs" / args.batch
    root.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.j) as pool:
        work = {pool.submit(one, root, *j): j[0]["id"] + j[1] + j[2] for j in jobs(args.stage)}
        records = []
        for task in as_completed(work):
            try:
                r = task.result()
            except Exception:
                print("FAILED", work[task], flush=True)
                raise
            print(r["label"], r["elapsed"], r["ok"], len(r["issues"]), r["issues"][:3], flush=True)
            records.append(r)
        write(root / "summary.json", sorted(records, key=lambda r: r["label"]))


if __name__ == "__main__":
    main()
