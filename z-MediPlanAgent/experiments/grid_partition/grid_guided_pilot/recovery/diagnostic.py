from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "controlled"))
from paired import *
from pilot import aim, reach, adj, internal, loss, linked
from contrast import stage


def diagnostic():
    changes = json.loads((OUT / "trial/cut_changes.json").read_bytes())["changes"]
    ids = {c["draw"] for c in changes if c["axis"] == c["area"] == "coarse"}
    rows = []
    for i, plate, grid, tree in draws():
        if i not in ids:
            continue
        for flag in (False, True):
            zones = partition(tree, plate, grid, flag)
            stats = Counter()

            def profile(f, event, value):
                if event != "return" or f.f_code.co_name != "valid" or value:
                    return
                context = f.f_locals
                if "open_parts" not in context:
                    return
                if "get" not in context:
                    stats["turn"] += 1
                elif "rr" in context and p.shared(context["get"](context["a"]), context["rr"]) <= 0:
                    stats["peer"] += 1
                elif "rr" not in context and context["outside"]:
                    stats["entrance"] += 1
                else:
                    stats["internal"] += 1

            prior = {}
            rng = random.Random(SEED + BLOCK + i)
            for h in sorted(members, key=lambda k: -len(members[k])):
                stats.clear()
                sys.setprofile(profile)
                result = build(h, zones, plate, grid, prior, rng, TRIES, True, stats)
                sys.setprofile(None)
                if not result:
                    r = zones[h]
                    rows.append(
                        dict(
                            draw=i,
                            axis=flag,
                            failed=h,
                            sides=[r[j + 2] - r[j] for j in range(2)],
                            stats=stats,
                        )
                    )
                    break
                prior.update(result[1])
    print(Counter(x["failed"] for x in rows), sum((x["stats"] for x in rows), Counter()))
    write(ROOT / "diagnosis.json", rows)


if __name__ == "__main__":
    diagnostic()
