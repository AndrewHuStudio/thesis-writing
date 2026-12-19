"""One explicit commission across all boundary variations, plus site-only controls."""

from copy import deepcopy
from math import cos, pi, sin

import shapely as sh

from experiments.layout12.commissions import questions, region


def lots():
    return {
        "Slender": ([(0, 0), (67, 0), (67, 158), (0, 158)], (31, 0)),
        "Elbow": ([(0, 0), (133, 0), (133, 60), (65, 60), (65, 125), (0, 125)], (54, 0)),
        "Fork": (
            [(0, 0), (140, 0), (140, 110), (89, 110), (89, 55), (51, 55), (51, 110), (0, 110)],
            (140, 38),
        ),
        "Trap": ([(0, 0), (134, 0), (98, 99), (27, 99)], (65, 0)),
        "Diagonal": ([(0, 44), (44, 0), (151, 66), (113, 124)], (22, 22)),
        "Polygon": ([(0, 30), (48, 0), (118, 9), (136, 48), (92, 100), (30, 102), (0, 80)], (136, 48)),
        "Notch": (
            [
                (0, 0),
                (129, 0),
                (129, 47),
                (94, 47),
                (94, 81),
                (116, 81),
                (116, 110),
                (0, 110),
                (0, 74),
                (29, 74),
                (29, 38),
                (0, 38),
            ],
            (75, 110),
        ),
        "Curve": (
            [(round(71 + 71 * cos(i * pi / 40), 5), round(56 + 56 * sin(i * pi / 40), 5)) for i in range(80)],
            (0, 56),
        ),
    }


def parcel(points, gate, setback=5):
    land = sh.Polygon(points)
    build = land.buffer(-setback, join_style="mitre")
    assert build.geom_type == "Polygon" and land.boundary.distance(sh.Point(gate)) < 1e-5
    return {
        "boundary": region([list(x) for x in points]),
        "buildable_areas": [region([list(x) for x in list(build.exterior.coords)[:-1]])],
        "entrance_anchors": [{"id": "main", "primary": True, "point": list(gate), "role": "patient"}],
    }


def inputs():
    cases = questions()
    table = {k: cases[k] for k in ["Base", "Medium", "Large", "Campus", "Regional", "Small"]}
    for name, (points, gate) in lots().items():
        raw = deepcopy(cases["Medium"])
        site = raw["project"]["layout_site"] = parcel(points, gate)
        site["units"] = "m"
        raw["id"] = name
        raw["ground_required"] = ["骨科", "儿科"]
        table[name] = raw
    for name in ["Elbow", "Curve", "Slender"]:
        site = deepcopy(table[name]["project"]["layout_site"])
        del site["units"]
        site["entrance_anchors"] = [site["entrance_anchors"][0]["point"]]
        table[name + "Auto"] = site
    table["Turn"] = deepcopy(table["Elbow"])
    table["Turn"]["project"]["layout_site"]["entrance_anchors"][0]["point"] = [0, 82]
    table["Inset"] = deepcopy(table["Elbow"])
    table["Inset"]["project"]["layout_site"]["buildable_areas"] = parcel(*lots()["Elbow"], setback=8)[
        "buildable_areas"
    ]
    return table
