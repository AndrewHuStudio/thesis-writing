"""Immutable per-attempt receipts. Do not overwrite a completed or interrupted batch."""

import argparse
import json
import platform
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from time import perf_counter

from core.workspace import ACCEPTANCE, ROOT
from tools.layout12.generate import explore
from tools.layout12.program import develop

from .commissions import questions, resized

OUT = ACCEPTANCE / "layout12"
FORMS = ["forum", "gallery", "pocket", "cross", "court", "elbow", "street"]


def dump(path, obj):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf8"
    )


def read(path):
    return json.loads(path.read_bytes())


def snapshot(folder):
    files = {}
    with zipfile.ZipFile(folder / "source.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for pattern in (
            "tools/layout12/*.py",
            "experiments/layout12/*.py",
            "prompts/layout12*.md",
            "docs/layout12/priors.json",
            "tests/test_layout12*.py",
            "tools/layout10/*.py",
            "tools/layout11/*.py",
            "experiments/layout10/*.py",
            "core/*.py",
        ):
            for p in sorted(ROOT.glob(pattern)):
                key = p.relative_to(ROOT).as_posix()
                files[key] = sha256(p.read_bytes()).hexdigest()
                z.write(p, key)
    obj = {
        "at": datetime.now(UTC).isoformat(),
        "python": platform.python_version(),
        "versions": {k: version(k) for k in ["networkx", "shapely", "numpy", "langgraph"]},
        "source": files,
        "solver_seed_meaning": "first deterministic composition variant",
    }
    dump(folder / "freeze.json", obj)
    return obj


def run_one(task):
    folder, key, request, mode, forms, tries, limit = task
    target = folder / key
    target.mkdir()
    dump(target / "request.json", request)
    started = perf_counter()
    record = {
        "id": key,
        "mode": mode,
        "forms": forms,
        "tries": tries,
        "limit": limit,
        "seed": 0,
        "ok": False,
        "at": datetime.now(UTC).isoformat(),
    }
    attempts = []

    def capture(row, plan, report):
        n = len(attempts) + 1
        dump(target / f"trial{n:02}.json", {"plan": plan, "report": report})
        attempts.append(row)
        dump(target / "journal.json", attempts)

    try:
        case = develop(request, use_priors=mode != "off")
        dump(target / "input.json", case)
        data = explore(case, forms=forms, tries=tries, limit=limit, capture=capture)
        for i, (plan, report) in enumerate(zip(data["plans"], data["reports"], strict=True), 1):
            dump(target / f"r{i:02}.json", plan)
            dump(target / f"review{i:02}.json", report)
        record.update(
            ok=bool(data["plans"]),
            selected=[p["digest"] for p in data["plans"]],
            passed=sum(r["ok"] for r in attempts),
            count=len(attempts),
        )
    except ValueError as exc:
        record.update(error=str(exc))
    record["elapsed"] = round(perf_counter() - started, 3)
    dump(target / "result.json", record)
    return record


def suite(kind):
    if kind in {"historic", "heldout"}:
        return {p.parent.name: read(p) for p in sorted((ACCEPTANCE / "layout11" / kind).glob("*/input.json"))}
    items = questions()
    if kind == "off":
        return items
    if kind == "open":
        items["Resize"] = resized(items["Base"])
        return items
    if kind == "model":
        from tools.layout12.predict import predict

        fixed = read(ACCEPTANCE / "layout11/historic/Y09/input.json")
        case = develop(fixed)
        return {model: fixed | {"prediction": predict(case, model)} for model in ["Frequency", "MLP", "GCN"]}
    if kind == "blind":
        return read(OUT / "blind" / "requests.json")
    raise ValueError("Unknown suite")


def run(batch, mode, questions, forms=FORMS, tries=2, limit=2, jobs=5):
    folder = OUT / "runs" / batch
    folder.mkdir(parents=True)
    snapshot(folder)
    dump(folder / "requests.json", questions)
    tasks = [(folder, k, v, mode, forms, tries, limit) for k, v in questions.items()]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(run_one, tasks))
    dump(folder / "results.json", results)
    print(
        batch,
        sum(x["ok"] for x in results),
        "/",
        len(results),
        "failures",
        [r["id"] for r in results if not r["ok"]],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batch")
    parser.add_argument("mode")
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--tries", type=int, default=2)
    parser.add_argument("--limit", type=int, default=2)
    parser.add_argument("--forms", nargs="+", default=FORMS)
    args = parser.parse_args()
    run(args.batch, args.mode, suite(args.mode), args.forms, args.tries, args.limit, args.jobs)
