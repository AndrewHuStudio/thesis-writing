"""Additional M check. Stop starting legacy studies at the measured C time budget."""

from itertools import permutations
import json
from time import monotonic
from .compare import preference, evaluate
from .sites import ROOT, frozen


def run():
    p = frozen("M")
    original = json.loads((ROOT / "M-joint.json").read_bytes())
    records = original["records"]
    seconds = sum(t["reviewed_seconds"] for t in records["C"])
    org = records["AB"][0]["intent"]
    prior = records["AB"]
    used = sum(t["reviewed_seconds"] for t in prior)
    others = [g["name"] for g in org["groups"] if g["name"] != org["first"]]
    extra = []
    start = monotonic()
    for ids in permutations(others):
        if monotonic() - start + used >= seconds or len(extra) >= 30:
            break
        order = [org["first"], *ids]
        if any(t["control"]["order"] == order for t in prior):
            continue
        control = prior[len(extra) % 3]["control"] | dict(order=order)
        extra.append(evaluate(p, org, control))
    rows = prior + extra
    best = min((i for i, t in enumerate(rows) if not t["errors"]), key=lambda i: preference(rows[i]))
    return dict(target=seconds, used=monotonic() - start + used, best=best, rows=rows)


if __name__ == "__main__":
    out = ROOT / "M-time.json"
    if out.exists():
        raise FileExistsError(out)
    data = run()
    out.write_text(json.dumps(data, ensure_ascii=False), "utf8")
    print(data["used"], len(data["rows"]), data["best"], data["rows"][data["best"]]["usage"]["journeys"])
