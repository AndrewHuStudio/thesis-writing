"""Synthetic development questions. No fitted generation parameters or frozen blind cases."""

from copy import deepcopy

from tools.layout12.program import develop

DEPTS = [
    "内科",
    "眼科",
    "儿科",
    "外科",
    "骨科",
    "全科",
    "皮肤科",
    "神经内科",
    "口腔科",
    "耳鼻喉科",
    "心内科",
    "妇科",
    "消化内科",
    "康复科",
]


def region(points):
    return {"polygon": {"exterior": points, "holes": []}}


def request(label, count=2, size=6, shape="ortho", *, access="shared"):
    w = 96 if count < 4 else 124 if count <= 7 else 155 if count <= 10 else 192
    h = 92 if count < 4 else 124 if count <= 7 else 146
    if count == 1:
        w, h = 61, 55
    if shape == "narrow":
        w, h = 71, 115
    boundary = [[0, 0], [w, 0], [w, h], [0, h]]
    edge = [[5, 5], [w - 5, 5], [w - 5, h - 5], [5, h - 5]]
    fixed = []
    if shape == "notch":
        boundary = [[0, 0], [w, 0], [w, h - 31], [w - 35, h - 31], [w - 35, h], [0, h]]
        edge = [[5, 5], [w - 5, 5], [w - 5, h - 36], [w - 40, h - 36], [w - 40, h - 5], [5, h - 5]]
    if shape in {"skew", "obstacle"}:
        boundary = [[0, 0], [w - 17, 0], [w, 19], [w, h - 24], [w - 33, h], [0, h]]
        edge = [[5, 5], [w - 21, 5], [w - 5, 23], [w - 5, h - 28], [w - 37, h - 5], [5, h - 5]]
    if shape == "obstacle":
        fixed = [dict(kind="existing", **region([[14, 29], [34, 29], [34, 42], [14, 42]]))]
    if shape == "garden":
        x, y = w / 2, h / 2
        fixed = [
            dict(kind="court", **region([[x - 5, y - 4], [x + 5, y - 4], [x + 5, y + 4], [x - 5, y + 4]]))
        ]
    groups = {g: size for g in DEPTS[:count]}
    anchors = [{"id": "main", "role": "patient", "point": [w * 0.5, 0], "primary": True}]
    if access != "shared":
        anchors += [{"id": "staff", "role": "staff", "point": [0, h * 0.69]}]
    if access in {"split", "multi", "clinical"}:
        anchors += [
            {"id": "in", "role": "logistics", "point": [w * 0.42, h]},
            {"id": "out", "role": "waste", "point": [w, h * 0.63]},
        ]
    if access in {"multi", "clinical"}:
        anchors += [{"id": "side", "role": "patient", "point": [w, h * 0.33], "groups": [DEPTS[-1 + count]]}]
    if access == "clinical":
        anchors += [{"id": "eye", "role": "specialty", "point": [0, h * 0.47], "groups": ["眼科"]}]
    optional = []
    if access == "adaptive":
        optional = [
            {"id": "east", "point": [w, h * 0.6], "roles": ["logistics", "waste"]},
            {"id": "north", "point": [w * 0.3, h], "roles": ["waste"]},
            {"id": "west", "point": [0, h * 0.32], "roles": ["patient"], "groups": [DEPTS[0]]},
        ]
    site = {
        "units": "m",
        "frame": "XY east / north",
        "boundary": region(boundary),
        "buildable_areas": [region(edge)],
        "entrance_anchors": anchors,
        "optional_anchors": optional,
    }
    return {
        "id": label,
        "project": {"layout_site": site, "fixed_objects": fixed},
        "departments": groups,
        "floors": 3 if count > 1 else 1,
        "pharmacy": count > 1,
        "imaging": count >= 2,
        "lab": count >= 3,
        "specialties": {"眼科": "眼底检查", "儿科": "儿保检查", "骨科": "骨科检查"} if count >= 2 else {},
    }


def questions():
    samples = [
        request("Small", 1, 3),
        request("Base", 2, 6, access="staff"),
        request("Skew", 2, 6, "skew", access="staff"),
        request("Narrow", 2, 6, "narrow", access="staff"),
        request("Garden", 2, 6, "garden", access="staff"),
        request("Mixed", 3, 6, "notch", access="split"),
        request("Equipment", 4, 7, "obstacle", access="adaptive"),
        request("Special", 4, 7, "skew", access="clinical"),
        request("Medium", 5, 7, access="multi"),
        request("Large", 7, 7, "skew", access="adaptive"),
        request("Campus", 10, 8, "ortho", access="multi"),
        request("Regional", 13, 8, "skew", access="adaptive"),
    ]
    other = deepcopy(samples[1])
    other.update(id="Business", departments={"儿科": 5, "骨科": 6, "外科": 4}, imaging=False, lab=True)
    samples.append(other)
    more = deepcopy(samples[1])
    more.update(id="More", departments={"内科": 8, "眼科": 6})
    samples.append(more)
    less = deepcopy(samples[1])
    less.update(id="Less", departments={"内科": 4, "眼科": 4})
    samples.append(less)
    return {s["id"]: s for s in samples}


def resized(req):
    case = develop(req)
    r = next(v for v in case["schedule"] if v["kind"] == "storage")
    r["area"] = min(r["max_area"], r["area"] + 2)
    r.update(adjustable=False)
    case["id"] = "Resize"
    return case
