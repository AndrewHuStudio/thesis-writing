"""One additional full consultation. Reissue the project, brief, options, topology and floor."""

from copy import deepcopy
from shapely import union_all
from tools.layout_design import polygon
from .run import Store, write, design, issue, commission, ROOT


def exercise(folder, label, ordinal):
    folder.mkdir(parents=True, exist_ok=False)
    store = Store(folder / "project.sqlite3")
    log = []
    case = commission(label)
    out = folder / "before"
    out.mkdir()
    options = design(store, out, case, 1, log)
    candidates = sorted(options["comparison"], key=lambda m: (m["policy"] != "local", m["cost"]))
    choice = candidates[ordinal - 1]
    old = issue(store, out, case, 1, 1, choice, log)
    latest = deepcopy(case)
    p, b = latest["project"], latest["brief"]
    b["project_revision"] = 2
    row = next(r for r in b["rooms"] if r["id"] == "clinicA")
    row["count"]["value"] += 1
    p["prohibited_transit"].append(f'brief:clinicA:{row["count"]["value"]}')
    out = folder / "after"
    out.mkdir()
    options = design(store, out, latest, 2, log)
    stale = store.describe(["floor_layout"])["floor_layout"][2]
    local = next((m for m in options["comparison"] if m.get("local")), None)
    if not local:
        raise ValueError(options["journal"].get("local"))
    new = issue(store, out, latest, 2, 2, local, log)

    def walls(r):
        return {s["id"]: polygon(s) for s in r["floor"]["spaces"]}

    def doors(r):
        return {
            (d["from_id"], d["to_id"], tuple(map(tuple, d["segment"]))) for d in r["floor"]["openings"]
        }

    a, c = walls(old), walls(new)
    changed = [k for k in a if not a[k].equals(c[k])]
    # Same requirements in a fresh store, no inherited topology or candidate numbering.
    from .run import experiment, get

    rebuilt = deepcopy(latest)
    rebuilt["brief"]["project_revision"] = 1
    experiment(folder / "rebuilt", rebuilt, all_candidates=False)
    global_issue = get(folder / "rebuilt" / "r01.json")
    full = walls(global_issue)
    result = dict(
        rebuilt=global_issue["proof"],
        rebuilt_moved=[k for k in a if k.startswith("brief:") and not a[k].equals(full[k])],
        rebuilt_lost_openings=len(doors(old) - doors(global_issue)),
        rebuilt_affected_m2=union_all(
            [a[k] ^ full[k] for k in a] + [full[k] for k in full.keys() - a.keys()]
        ).area,
        prior_floor_stale=stale,
        original=old["proof"],
        replacement=new["proof"],
        added=sorted(c.keys() - a.keys()),
        moved_rooms=[k for k in changed if k.startswith("brief:")],
        changed=changed,
        retained=len(a) - len(changed),
        lost_openings=len(doors(old) - doors(new)),
        new_openings=len(doors(new) - doors(old)),
        affected_m2=union_all([a[k] ^ c[k] for k in changed] + [c[k] for k in c.keys() - a.keys()]).area,
    )
    write(folder / "change.json", result)
    return result


if __name__ == "__main__":
    import sys

    exercise(ROOT / sys.argv[1], sys.argv[2], int(sys.argv[3]))
