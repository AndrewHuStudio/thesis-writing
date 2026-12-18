"""Same-input test series. Store failures alongside reviewed physical models."""

from concurrent.futures import ProcessPoolExecutor

from experiments.layout12.commissions import questions
from experiments.layout14.batch import write
from tools.layout14.staff import protected
from tools.layout15.generate import generate

from .survey import BASE


def jobs():
    for q in ("Base", "Mixed", "Medium", "Campus"):
        for flag in (True, False):
            yield q, "fold", flag
    for q in ("Small", "Business", "Large", "Regional"):
        yield q, "fold", True
    for f in ("bay", "court", "cross"):
        yield "Base", f, True
        yield "Medium", f, True

    for q in ("Base", "Mixed", "Medium", "Large", "Campus", "Regional"):
        yield q, "linked", True


def one(args):
    q, f, flag = args
    label = q + "-" + f + ("" if flag else "-load")
    raw = questions()[q]
    # Fix the same pitch for the ablation. Allow a fallback only for other schemes.
    pitches = (8.4,) if f == "fold" and q in {"Base", "Mixed", "Medium", "Campus"} else (8.4, 8.7, 8.1)
    if f == "linked":
        pitches = (8.4,)
    result = generate(raw, form=f, empirical=flag, pitches=pitches)
    result["request"] = raw
    if result["ok"]:
        result["bypass"] = protected(result["plan"], result["report"])
    write(BASE / "issued" / (label + ".json"), result)
    row = {"label": label, "ok": result["ok"], "issues": result["issues"]}
    print(label, result["ok"], result["issues"][:3], flush=True)
    return row


def main():
    if (BASE / "issued").exists():
        from datetime import datetime

        previous = BASE / datetime.now().strftime("previous-%Y%m%d%H%M%S%f")
        (BASE / "issued").rename(previous)
        if (BASE / "issued.json").exists():
            (BASE / "issued.json").rename(previous / "matrix.json")
    (BASE / "issued").mkdir(parents=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        write(BASE / "issued.json", list(pool.map(one, jobs())))


if __name__ == "__main__":
    main()
