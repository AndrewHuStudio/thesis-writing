"""Reproduce the offline study from the four-field room schedule.

Run from z-MediPlanAgent with PYTHONPATH=. after extract.py.
Each replay writes to its own directory and cannot overwrite a frozen result.
"""

from datetime import datetime
from hashlib import sha256
import json
import platform
import ortools
import shapely

from scenario import OUT, programme
from partition import generate, offset_shells
from joint import refine
from check import evaluate, check

SEED = 17
BATCHES = [("sample", 16000, 14), ("broader", 102400, 25)]


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def store(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def study(path, resume=False):
    b = programme()

    def obtain(name, generate):
        file = path / (name + ".json")
        if resume:
            return read(file)
        data = generate()
        store(file, data)
        return read(file)

    bases = []
    for tag, draws, tries in BATCHES:
        bases += obtain(tag, lambda: list(generate(b, SEED, draws, tries)))
    trials = {}

    def attempt(key, base, budget, *, reopen=False, start=None, wrap=None):
        def solve():
            p = refine(b, start or base, budget, SEED, reopen=reopen)
            return p if wrap is None else dict(index=wrap, plan=p)

        plan = obtain(key, solve)
        if wrap is not None:
            assert plan["index"] == wrap
            plan = plan["plan"]
        assert plan["budget"] == budget
        record = evaluate(b, [(base, plan)])[0]
        del record["index"]
        record.update(budget=budget, cp=plan["status"], spent=plan["spent"])
        if "audit" in record:
            audit = record["audit"]
            worst = max(
                abs(audit["delta_pp"][k]) / (100 * b["rooms"][k]["share"]) for k in b["interfaces"]
            )
            # Compare both the global area distribution and the worst
            # enclosed space; a smaller residual cannot justify losing a room.
            record["peak"] = round(worst, 5)
            # A counter on a shallow branch competes with through traffic.
            # Proxy only, not a verified queue or actual demand estimate.
            windows = []
            for door in plan["doors"]:
                if door["mode"] != "counter":
                    continue
                j = door["axis"]
                r = next(plan["parts"][k][n] for k, n in door["pair"] if k == door["a"])
                windows.append(door["width"] / (r[j + 2] - r[j]))
            record["counter_pressure"] = max(windows, default=0)
            record["score"] = round(
                audit["redistributed_pp"]
                + 4 * worst
                + 1.5 * audit["entry_offset"]
                + record["counter_pressure"],
                5,
            )
        trials[key] = (base, plan, record)
        return plan

    initial = [attempt(f"review-{i}", row, 0.7) for i, row in enumerate(bases)]
    feasible = [i for i in range(len(bases)) if "audit" in trials[f"review-{i}"][2]]
    if feasible:
        best = min(feasible, key=lambda i: initial[i]["loss"])
        row = bases[best]
        attempt("extended", row, 5, wrap=best)
        longer = attempt("extended14", row, 14, wrap=best)
        if "parts" in longer:
            update = row | {k: longer[k] for k in ("grid", "parts")}
            attempt("polish", row, 3, reopen=True, start=update)
    for i, row in enumerate(bases):
        if "parts" in initial[i]:
            attempt(f"flex-{i}", row, 3, reopen=True)
        for j, variation in enumerate(offset_shells(b, row)):
            attempt(f"offset-{i}-{j}", variation, 0.7)
    return trials


def freeze(path, trials):
    b = programme()
    status = {k: r for k, (_, _, r) in trials.items()}
    store(path / "records.json", status)
    best = min(
        (k for k, v in status.items() if "score" in v), key=lambda key: status[key]["score"], default=None
    )
    if best is None:
        raise RuntimeError("No verified concept")
    base, plan, record = trials[best]
    assert check(b, plan, base) == record["audit"]
    source = sha256((OUT / "program.json").read_bytes()).hexdigest()
    assert source == read(OUT / "provenance.json")["program_digest"]
    data = dict(
        key=best,
        seed=SEED,
        draws=BATCHES,
        workers=1,
        python=platform.python_version(),
        ortools=ortools.__version__,
        shapely=shapely.__version__,
        program_sha256=source,
        brief=b,
        base=base,
        plan=plan,
        audit=record["audit"],
    )
    store(path / "locked.json", data)
    digest = sha256((path / "locked.json").read_bytes()).hexdigest()
    store(path / "lock-digest.json", dict(sha256=digest, locked_at=datetime.now().isoformat()))
    print(best, digest)


if __name__ == "__main__":
    out = OUT / datetime.now().strftime("repeat-%Y%m%d-%H%M%S")
    out.mkdir()
    freeze(out, study(out))
