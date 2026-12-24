"""Planning assumptions and observed dimensions remain separate in every drawing."""

from .cards09 import data
from .campaign09 import BATCH, setup, write, offline
from layout_engine.programme_area import policy
from layout_engine.brief_grid import exterior
from layout_engine.joint_search import operations
from layout_engine.validation import measure, fingerprint
from agents.scale_design import usage
from .concept_metrics import routes
from statistics import median
import sys


def quality(d):
    p, o, b, s, t, plan = (d[k] for k in ("p", "o", "b", "s", "t", "plan"))
    if not plan:
        return {}
    ck = measure(p, s["intent"], plan)
    assert not ck["errors"] and fingerprint(ck) == fingerprint(t["check"])
    roles = usage(ck, p, b)
    gates = exterior(p, plan, o)
    evidence = operations(p, dict(graph=s["intent"]["graph"], concept=s["intent"]["concept"]), plan, ck)
    assert not gates["alerts"] and not evidence["issues"] and not evidence["entry"]["review"]
    clearance = policy(p)["rooms"]
    rooms = {}
    boxes = plan["boxes"]
    for key, r in p["rooms"].items():
        lo, hi = r["range_m2"]
        z = boxes[key]
        area = ck["areas"][key]
        rooms[key] = dict(
            name=r["name"],
            service=r["service"],
            places=r["places"],
            target=[lo, hi],
            area=area,
            difference=round(area - r["area"], 2),
            inside=lo <= area <= hi,
            sides=[round(z[j + 2] - z[j] - 0.2, 2) for j in range(2)],
            screen=clearance[key],
        )
    units = {}
    for k, n in s["intent"]["graph"]["nodes"].items():
        u = n["group"] if n["group"] not in ("public", "back") else k
        units.setdefault(u, []).append(k)
    bands = {}
    for u, ks in units.items():
        spans = [round(max(boxes[k][j + 2] for k in ks) - min(boxes[k][j] for k in ks), 2) for j in (0, 1)]
        bands[u] = dict(spans=spans, members=ks)
    return dict(
        capacity=p["brief"],
        openings=evidence,
        roles=roles,
        entrances=gates,
        rooms=rooms,
        groups=bands,
        journeys=routes(p, plan, ck),
        plan=ck["plan_id"],
        posts=ck.get("posts"),
        net=ck["net"],
        area=ck["footprint"],
        floor=p["gross"],
        reference_pitch=plan["reference_pitch"],
    )


if __name__ == "__main__":
    setup()
    sys.addaudithook(offline)
    for arg in sys.argv[1:]:
        d = data(*arg.split(":"))
        report = quality(d)
        assert report
        write(BATCH / d["label"] / ("quality-" + (d["replay"] or "cold.json")), report)
        print(arg, report["area"], report["roles"])
