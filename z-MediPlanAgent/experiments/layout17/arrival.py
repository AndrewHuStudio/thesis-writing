"""Post-freeze selection experiment with a visible outdoor approach and full travel costs."""

from concurrent.futures import ProcessPoolExecutor
from math import dist

from experiments.layout14.batch import read, write
from tools.layout17.generate import evaluate
from tools.layout17.grow import search
from tools.layout17.measure import facts, penalty
from tools.layout17.tiles import Pose
from tools.layout17.topology import intent, program

from .analysis import inspect, issued
from .blind import verify
from .survey import BASE


def quality(f, g):
    # Price both outdoor legs at the full distance. Retain traffic, staff and dirty-path losses.
    return round(penalty(f, g) + 1.65 * f["main_approach_m"], 3)


def alternative(k):
    old = issued(k)
    c = program(old["request"])
    g = intent(c)
    plans = search(c, g, 10)
    main = next(a["point"] for a in g["entrances"] if a.get("primary"))

    def key(p):
        x, y = Pose(**p["poses"][0]).pt(7, -14)
        a = x + p["dx"], y + p["dy"]
        return p["score"] + 4 * dist(a, main) + max(0, p["spine"] - 45)

    best = old
    tested = []
    seen = set()
    for t in sorted(plans, key=key):
        if t["signature"] in seen:
            continue
        seen.add(t["signature"])
        record = {"seed": t["seed"], "signature": t["signature"], "score": key(t)}
        tested.append(record)
        try:
            r = evaluate(c, g, t)
        except ValueError as e:
            record["issues"] = [str(e)]
        else:
            record["issues"] = r["issues"]
            if r["ok"]:
                f = facts(r)
                r.update(facts=f, method="Layout17 arrival study", request=old["request"])
                value = quality(f, g)
                record.update(quality=value, exterior=f["main_approach_m"], interior=f["walks_m"])
                if not f["waste_public"] and value < quality(best["facts"], g):
                    best = r
        if len(tested) >= 7:
            break
    write(BASE / "arrival" / (k + ".json"), best | {"trials": tested})
    data = inspect(read(BASE / "arrival" / (k + ".json")))
    return {
        "id": k,
        "changed": best is not old,
        "before": old["facts"]["main_approach_m"],
        "after": data["main_approach_m"],
        "walks_m": data["walks_m"],
        "staff": data["staff_wait"],
        "circulation": data["circulation"],
        "straight": data["straight_m"],
        "waste": data["waste_public"],
    }


def main():
    verify()
    keys = [k["id"] for k in read(BASE / "sensitivity.json")["results"]]
    (BASE / "arrival").mkdir(exist_ok=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(alternative, keys))
    print(results)
    write(BASE / "arrival.json", results)


if __name__ == "__main__":
    main()
