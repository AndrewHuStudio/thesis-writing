"""Evaluation-only feasibility witnesses. Never imported by tools or by the task launcher."""

from shapely import box, union_all
from shapely.affinity import scale
from tools.layout_contract import INPUT_FIELDS
from tools.layout_design import Snapshot, polygon_data, project_input, identify
from tools.layout_generation import place_door, straight_segments
from tools.layout_quality import assess
from tools.layout_use import room_witnesses
from tools.layout_journeys import service


def reference(label, inputs, topology):
    # These separate, hand-dimensioned feasibility proofs are for the evaluation set only.
    db = dict(
        project=(1, inputs["project"]), design_brief=(1, inputs["brief"]), spatial_topology=(1, topology)
    )
    snapshot = Snapshot(lambda keys: db)
    request, _, project = project_input(
        snapshot, dict(project_revision=1, brief_revision=1, topology_revision=1)
    )
    shapes = {}
    external = {}

    def entry(key, x, y, vertical=True):
        k = "topology:" + key + ":1"
        shapes[k] = box(x, y, x + 3, y + 3)
        outside = x if key == "west" else x + 3
        external[k] = [[outside, y + 0.9], [outside, y + 2.1]] if vertical else [[x + 0.9, y], [x + 2.1, y]]

    def room(token):
        return "brief:" + token + ":1"

    def wing(k, x, y, sign=-1, depth=5):
        shapes[room("wait" + k)] = box(x - 4.5, y, x + 4.5, y + sign * 3)
        base = y + sign * 3
        if depth == 5:
            schedules = [
                [f"clinic{k}:{n}" for n in indices] + [extra + k + ":1"]
                for indices, extra in [([1, 2, 3], "store"), ([4, 5, 6], "office")]
            ]
        else:
            schedules = [
                [f"clinic{k}:{n}" for n in (1, 2, 3)],
                [f"clinic{k}:{n}" for n in (4, 5)] + [f"store{k}:1", f"office{k}:1"],
            ]
        span = 0
        for side, keys in zip((-1, 1), schedules):
            at = 0
            for key in keys:
                end = round(at + round((18 if "clinic" in key else 15) / depth, 3), 3)
                shapes["brief:" + key] = box(
                    x + side * 1.5,
                    round(base + sign * at, 3),
                    x + side * (1.5 + depth),
                    round(base + sign * end, 3),
                )
                at = end
            span = max(span, at)
        shapes["topology:local" + k + ":1"] = box(x - 1.5, base, x + 1.5, round(base + sign * span, 3))

    if label == "T0":
        entry("west", 1, 11.5)
        main = box(4, 11.5, 37, 14.5)
        for k, y, sign in (("A", 14.5, 1), ("B", 11.5, -1)):
            start = 4
            for name, size in (
                [("wait" + k + ":1", 5.4)]
                + [(f"clinic{k}:{i}", 3.6) for i in range(1, 7)]
                + [("store" + k + ":1", 3), ("office" + k + ":1", 3)]
            ):
                stop = round(start + size, 3)
                shapes["brief:" + name] = box(start, y, stop, y + sign * 5)
                start = stop
    elif label in ("T0b", "T3"):
        entry("west", 1, 18)
        if label == "T3":
            entry("east", 70, 18)
        main = box(4, 18, 70 if label == "T3" else 60, 21)
        wing("A", 15, 18)
        wing("B", 58, 18)
    elif label == "T1":
        entry("west", 1, 18)
        main = box(4, 18, 37.5, 21)
        wing("A", 13, 18)
        wing("B", 36, 18)
    elif label in ("T2", "reordered"):
        entry("west", 1, 14.5)
        main = union_all([box(4, 14.5, 7, 29.5), box(4, 26.5, 43, 29.5)]).simplify(0)
        wing("A", 13.5, 26.5)
        wing("B", 41.5, 26.5)
    elif label == "hold":
        entry("south", 30.5, 1, False)
        shapes["topology:lobby:1"] = box(30.5, 4, 33.5, 7)
        main = box(6, 7, 53, 10)
        for k, x in zip("ABC", [7.5, 19.5, 51]):
            wing(k, x, 10, 1, 4.5)
    else:
        raise ValueError(label)
    shapes["topology:main:1"] = main
    types = {v["id"]: v["semantics"]["type"] for v in topology["instances"]}
    openings = [dict(from_id=k, to_id=None, segment=v) for k, v in external.items()]
    for row in topology["instance_plan"]["relations"]:
        a, b = row["from_id"], row["to_id"]
        wall = scale(shapes[a].boundary.intersection(shapes[b].boundary), 1000, 1000, origin=(0, 0))
        coords = place_door(straight_segments(wall), 1200)
        openings.append(dict(from_id=a, to_id=b, segment=[[x / 1000, y / 1000] for x, y in coords]))
    spaces = [
        dict(id=v["id"], room_id=v["room_id"], polygon=polygon_data(shapes[v["id"]]))
        for v in topology["instances"]
    ]
    floor = identify(
        dict(schema_version=1, geometry_review="unverified", spaces=spaces, openings=openings, **request)
    )
    floor, _, _ = room_witnesses(floor, types, True)
    result = assess(snapshot, floor, [])
    return dict(reference=floor, checks=result["summary"], journeys=service(floor, result, project))
