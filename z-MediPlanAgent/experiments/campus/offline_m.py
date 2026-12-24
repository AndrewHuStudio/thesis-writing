"""Fresh paired M or isolated reproduction of the archived boundary experiment."""

import json
import sys
from core.workspace import ACCEPTANCE
from layout_engine.building import assemble, reembed, solve
from layout_engine.building_review import audit
from .run import frozen
from .whole_intent import commission


def replay(batch):
    # Recheck a documented finite inventory. Never used as input to fresh design.
    def get(name):
        return json.loads((batch / (name + ".json")).read_bytes())

    p = frozen("M")
    g, s = commission(p, True)
    initial = get("sun1")
    available = {}
    for label in ("solid1", "solid2", "refit"):
        for f in (batch / label).glob("*.json"):
            available.setdefault(f.stem, []).append(json.loads(f.read_bytes()))
    selected = {k: [rows[initial["chosen"][k]]] for k, rows in available.items()}
    selected["E"] = [get("offer1/E")]
    retain = {
        k: r[:4] + [r[4] % 8] if len(r) > 4 else r for k, r in initial["state"].items() if k != "E"
    }
    steps = reembed(p, g, s, selected, retain, "E", [12.2, 14.4], 5)
    print([r["status"] for r in steps])
    assert steps[0]["status"] == "INFEASIBLE" and "boxes" in steps[-1]
    result = assemble(p, g, s, steps[-1], 9)
    assert "staff access W06" in result["errors"]
    from .staff_revision import revise
    from layout_engine.patch_fit import patch

    g, s = revise(g, s)
    # Read the incremental boundary allocations from this experiment only.
    # Recompute every interior cell in these regions, then all openings and posts.
    regions = get("reshaped9.17.8")["raw"]["regions"]
    fitted = patch(p, g, s, steps[-1], regions)
    result = assemble(p, g, s, fitted, 9)
    assert not result["errors"], result["errors"]
    for k, r in retain.items():
        assert steps[-1]["state"][k] == r
    plan = get("finalM")["result"]["plan"]
    check = audit(p, g, s, plan)
    assert not check["errors"] and len(check["verified"]) == len(g["relations"])
    print(len(p["rooms"]), len(plan["doors"]), len(check["verified"]), check["posts"])


def paired(folder):
    folder.mkdir()
    p = frozen("M")
    options = {
        "local": 3,
        "global": 26,
        "pitch": 9,
        "seed": 0,
        "rounds": 8,
        "stretch": 1,
        "clearance": 4,
    }
    for alt in (False, True):
        g, s = commission(p, alt)
        row = solve(p, g, s, options)
        (folder / f"{int(alt)}.json").write_text(
            json.dumps(dict(graph=g, sizes=s, result=row), ensure_ascii=False), "utf8"
        )
        print(alt, row["errors"], row["seconds"], flush=True)


if __name__ == "__main__":
    batch = ACCEPTANCE / sys.argv[1]
    if sys.argv[2] == "replay":
        replay(batch)
    else:
        paired(batch / sys.argv[2])
