"""Only for algorithm probes. No actions, prompts or inputs to the live designers."""

from .sites import frozen, ROOT
from layout_engine.skeleton import solve
from layout_engine.packing import Conflict
from layout_engine.validation import measure
import json


def concept(p, split=False):
    groups = []
    attaches = {}
    taken = set()

    def add(k, keys, parent):
        keys = [x for x in keys if x in p["rooms"]]
        if keys:
            groups.append(dict(name=k, hubs=[dict(name=k, rooms=keys)]))
            attaches[k] = parent
            taken.update([k, *keys])

    for i, service in enumerate(p["scale"], 1):
        add(
            f"W{i}",
            [
                k
                for k, r in p["rooms"].items()
                if r["service"] == service and r["kind"] != "hall" and k != "F"
            ],
            "FOY" if i == 1 and not split else "STREET",
        )
    add("public", ["R", "P", "Q", "U", "N", "V", "F", "J", "D"], "FOY")
    add("work", ["K", "Z", "O", "G", "M", "L"], "STREET" if split else "FOY")
    add("tech", [k for k in p["rooms"] if k not in taken], "STREET" if split else "FOY")
    centres = [dict(id="FOY", use="hall", area=p["minimum_lobby"], title="前厅")]
    if "STREET" in attaches.values():
        centres.append(dict(id="STREET", use="street", area=40, title="医疗街"))
    return dict(
        first="public",
        groups=groups,
        attach=attaches,
        centres=centres,
        links=[["FOY", "STREET"]] if len(centres) > 1 else [],
        staff_at="work",
        waste_at="work",
        main="A",
        staff="D",
        waste="E",
        entries={},
        direct=[],
        near=[],
        secondary=[],
        court_at="",
    )


CONTROL = dict(axes={}, bias={}, depth=4.5, pitch=7.5, clearance=3.6, court=6, seed=42)

if __name__ == "__main__":
    for size in "SML":
        p = frozen(size)
        o = concept(p, True)
        trace = []
        try:
            plan = solve(p, o, CONTROL, trace)
            print(size, plan["entries"], measure(p, o, plan)["footprint"])
            (ROOT / f"probe-{size}.json").write_text(json.dumps(plan))
        except Conflict as e:
            print(size, e)
        print(trace, flush=True)
