"""Fail closed on local pairing, role, measured-cut, route or support drift."""
from hashlib import sha256
import json
import sys

from shapely import union_all
from probe import HERE, project, box, domain, entries, check_posts, passage_errors, walks, review
from layout_engine.floor_check import envelope
from layout_engine.fit_detail import cuts
from layout_engine.openings import exterior_errors


def readback(item):
    p, _, rec = project(item["label"], item["revised"])
    for field in ("seed", "source_sha256", "common_sha256", "compiled_sha256", "graph", "rooms", "sizes"):
        assert rec[field] == item[field], field
    plan = item["assembled"]["plan"]
    post = plan["columns"]
    g, sizes = rec["graph"], rec["sizes"]
    axes = union_all([box(*r) for r in plan["boxes"].values()])
    assert domain(p).covers(axes.buffer(.16, join_style="mitre"))
    assert envelope(plan) == item["assembled"]["enclosure"]
    assert not plan["courts"] and item["summary"]["unassigned_m2"] > 0
    assert not exterior_errors(p, plan | dict(doors=entries(plan)))
    assert plan["boxes"] == item["placement"]["boxes"]
    fitted = cuts(g, item["placement"])
    assert fitted == [{k:v for k,v in d.items() if k != "path"} for d in plan["doors"]]
    errors = []
    assert check_posts(plan, axes, errors) == item["posts"] and not errors
    assert not passage_errors(plan, g, sizes)
    assert all(w + 1e-6 >= sizes[k]["short"] for k,w in item["clear_strip_m"].items())
    site = dict(size=domain(p).bounds[2:], building=True, holes={}, columns=post)
    check = review(g, sizes, site, plan)
    assert set(check["verified"]) >= {d["id"] for d in fitted}
    assert all(issue.startswith("unassigned void") for issue in check["errors"])
    assert check["areas"] == item["review"]["areas"]
    for k in item["rooms"]:
        low, high = sizes[k].get("range_m2", [sizes[k]["area"], sizes[k]["cap"]])
        assert low <= check["areas"][k] <= high, (k, check["areas"][k], low, high)
    w = walks(rec, plan, check)
    assert w == item["walks"] and not w["exposed"]
    for name, stats in w["gates"].items():
        assert stats["own_receiver"]["polyline"]
        if stats["role"] in ("logistics", "waste"):
            assert not any(stats["local_rooms"].values())
    for k, paths in w["clinics"].items():
        assert bool(paths["no_wait"]) == item["revised"]
        assert bool(paths["independent"]) == (item["revised"] and item["label"] == "80-ent")
        assert paths["patient"]["polyline"] and paths["staff"]["polyline"]
        if item["revised"]:
            assert paths["no_wait"]["polyline"]
            assert item["clinical_witness"][k]["staff"] == paths["no_wait"]["via"]
            assert item["clinical_witness"][k]["arrival"] == w["arrivals"]["staff"]["via"]
    print(rec["label"], "new" if rec["revised"] else "old", rec["rooms"], "cuts", len(fitted),
          "columns", len(post), "straight_strip_min", min(item["clear_strip_m"].values()),
          "gaps_m2", item["summary"]["unassigned_m2"], "role_counts", w["counts"], flush=True)


if __name__ == "__main__":
    for group in ("46", "80", "80-ent", "193"):
        path = HERE / sys.argv[1] / f"{group}.json"
        raw = path.read_bytes()
        print(path.name, sha256(raw).hexdigest(), flush=True)
        pair = json.loads(raw)
        assert pair["old"]["common_sha256"] == pair["new"]["common_sha256"]
        for arm in ("old", "new"):
            readback(pair[arm])
    print("8 local readbacks passed; no whole-floor acceptance.")
