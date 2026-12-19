"""Reissue the same placements against the post-Layout17 frontage change. Keep frozen evidence intact."""

from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

from experiments.layout14.batch import read, write
from tools.layout15.measure import schedule
from tools.layout17.generate import evaluate
from tools.layout17.measure import facts
from tools.layout17.topology import intent, program

from .analysis import inspect, issued, names
from .survey import BASE


def profile(p):
    data = schedule(p)["rooms"]
    rooms = [r for r in p["rooms"] if r.get("sector") == "store"]
    boxes = [r["box"] for r in rooms]
    axis = next(i for i in range(4) if len({b[i] for b in boxes}) == 1)
    levels = {b[(axis + 2) % 4] for b in boxes}
    return {
        "lines": len(levels),
        "offset": round(max(levels) - min(levels), 3),
        "rooms": {r["name"]: data[r["id"]]["sqm"] for r in rooms},
    }


def replay(job):
    folder, name = job
    old = issued(name)
    p = old["plan"]
    c = program(old["request"])
    r = evaluate(c, intent(c), p["growth"], p["params"]["reverse"])
    before = profile(p)
    after = profile(r["plan"])
    path = folder / (name + ".json")
    if r["ok"]:
        r.update(request=old["request"], method="aligned", facts=facts(r))
    write(path, r)
    if r["ok"]:
        inspect(read(path))
    return {"name": name, "ok": r["ok"], "issues": r["issues"], "before": before, "after": after}


def main():
    folder = BASE / "alignment" / datetime.now().strftime("%Y%m%d%H%M%S")
    folder.mkdir(parents=True)
    keys = [k for k in names() if not issued(k)["case"]["compact"]]
    keys.sort(key=lambda k: k != "Alt-Slender")
    print(folder.name, flush=True)
    rows = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for result in pool.map(replay, [(folder, k) for k in keys]):
            rows.append(result)
            print(result["name"], result["ok"], result["after"]["lines"], result["issues"][:1], flush=True)
    write(folder / "summary.json", rows)
    if any(not row["ok"] or row["after"]["lines"] != 1 for row in rows):
        raise ValueError("Unresolved facades or issue errors")


if __name__ == "__main__":
    main()
