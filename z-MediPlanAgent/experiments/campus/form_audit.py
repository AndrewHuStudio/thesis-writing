"""Independent check of every displayed room, route and drawing revision."""

from statistics import median
import sys
from shapely import box, union_all
from layout_engine.form_lines import spans, edges, bands
from layout_engine.validation import measure, fingerprint
from .scale_run import local_env, offline, load, write
from .form_probe import source, geometry
from .form_sources import ROOT07
from .concept_metrics import routes


def inspect(p, data):
    i = data["intent"]
    plan = data["plan"]
    check = measure(p, i, plan)
    if check["errors"]:
        raise ValueError(check["errors"][:6])
    boxes = plan["boxes"]
    exterior, links = edges(spans(boxes))
    graph = i["graph"]
    consultations = {}
    for k, room in p["rooms"].items():
        if "诊室" not in room["name"]:
            continue
        r = boxes[k]
        x, y = sorted([round(r[j + 2] - r[j] - 0.2, 2) for j in (0, 1)])
        consultations[k] = dict(short=x, depth=y, net=check["areas"][k], aspect=round(y / x, 3))
    depths = {}
    for u, keys in bands(graph).items():
        r = union_all([box(*boxes[k]) for k in keys])
        x, y, z, t = r.bounds
        depths[u] = dict(keys=keys, bounds=r.bounds, short=round(min(z - x, t - y), 2), axis_m2=round(r.area, 2))
    outline = geometry(boxes)
    assert outline
    envelope = dict(
        corners=len(outline) - 1,
        vertices=outline,
        axis_m2=round(union_all([box(*b) for b in boxes.values()]).area, 2),
        gross=check["footprint"],
        net_rooms=round(sum(check["areas"][k] for k in p["rooms"]), 2),
    )
    delivery = routes(p, plan, check)
    assert set(delivery) == {t["id"] for t in p["trips"]} and all(t["points"] for t in delivery.values())
    return dict(
        plan_id=check["plan_id"],
        actual=check["areas"],
        rooms=len(p["rooms"]),
        trips=delivery,
        consultation=consultations,
        median_aspect=median(v["aspect"] for v in consultations.values()),
        groups=depths,
        grid=plan["grid"],
        posts=len(plan["columns"]),
        envelope=envelope,
        common_walls=[dict(a=a, b=b, axis=j, length=w / 10) for a, b, j, w in links],
        courts=plan["courts"],
        entry_faces=[
            dict(id=d["id"], point=d["point"], width=d["width"])
            for d in plan["doors"]
            if d["kind"] == "interface"
        ],
    )


def pair(folder, label):
    p, original, seed = source(label)
    file = load(folder / (label + ".json"))
    study = file["study"]
    trial = study["trials"][0]
    if trial["errors"]:
        raise ValueError(trial["errors"])
    i = study["intent"]
    assert original["intent"]["graph"] == i["graph"] and file["project"] == fingerprint(p)
    assert i["building"] == original["intent"]["building"]
    new = dict(intent=i, plan=trial["plan"])
    before, after = [inspect(p, d) for d in (original, new)]
    assert before["plan_id"] == file["source_plan"] and after["plan_id"] == file["geometry"]
    assert fingerprint(measure(p, i, new["plan"])) == fingerprint(trial["check"])
    assert set(trial["check"]["area_deviations"]) == set(p["rooms"]) | {i["gates"]["main"]}
    solver = study["search"][-1]["solver"]
    edited = [k for k in p["rooms"] if original["plan"]["boxes"][k] != trial["plan"]["boxes"][k]]
    local = [k for u in solver["accepted"] for k in solver["units"][u]["changed"] if k in p["rooms"]]
    return dict(
        before=before,
        after=after,
        source=file["source_binding"],
        seed=seed,
        seconds=trial["seconds"],
        changed=edited,
        partitions=local,
        retained=solver["retained"],
        scope=trial["usage_scope"],
        envelope_changes=solver.get("flank"),
        deviations=trial["check"]["area_deviations"],
    )


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    name = sys.argv[1]
    if not name.isalnum():
        raise ValueError(name)
    folder = ROOT07 / name
    result = {label: pair(folder, label) for label in ("small", "medium", "large")}
    write(folder / "comparison.json", result)
    for label, r in result.items():
        print(label, r["after"]["plan_id"], len(r["changed"]), len(r["partitions"]))
