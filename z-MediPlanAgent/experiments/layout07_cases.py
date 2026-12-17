"""Layout07-A: constructed metric commissions. No surveyed geometry or access graph as input."""

from copy import deepcopy
from shapely import box
from experiments.layout05_cases import instance_plan
from experiments.layout06_cases import programme, site

SOURCE = "Layout07-A 综合门诊构造条件单，米制单层试验，未核含墙总建面及规范。"
NAMES = ["全科", "内科", "妇儿"]
PUBLIC = [
    [
        ("挂号收费", "registration", 24),
        ("门诊药房", "pharmacy", 36),
        ("取药窗口区", "pharmacy_counter", 18),
    ],
    [("采血", "examination", 20), ("检验室", "laboratory", 35), ("心电检查", "examination", 24)],
    [("儿保检查", "examination", 24), ("超声检查", "imaging", 30), ("哺乳室", "auxiliary_room", 15)],
]
SUPPORT = [
    ("分诊台", "nurse_station", 18),
    ("处置室", "treatment", 24),
    ("卫生间", "toilet", 18),
    ("清洁间", "sterile_supply", 15),
    ("污物暂存", "waste_handling", 15),
    ("医护休息", "staff_support", 18),
]


def commission(label="M", mode="gate"):
    if label == "M":
        project = site(110, 84, {"south": [55, 0]}, box(7, 8, 103, 77))
    elif label == "N":
        shape = box(6, 7, 91, 95) - box(50, 7, 91, 35)
        project = site(98, 102, {"west": [0, 57]}, shape, box(39, 45, 52, 60))
    elif label == "H":
        project = site(104, 90, {"north": [64, 90]}, box(7, 6, 98, 84), box(35, 39, 45, 52))
    else:
        raise ValueError(label)
    for item in project["fixed_objects"] + [
        project["layout_site"]["boundary"],
        *project["layout_site"]["buildable_areas"],
        *project["layout_site"]["entrance_anchors"],
    ]:
        item["origin"]["reference"] = SOURCE
    data = programme(project, pockets=mode != "shared", count=3, clinics=4)
    brief, project, patch = (data[k] for k in ("brief", "project", "patch"))
    brief["summary"] = SOURCE
    patch["summary"] = SOURCE
    project["minimum_waiting_seats"] = 18
    project["joint_program"] = dict(room_types={}, public_rooms=[], mandatory_halls=[])
    for i, name in enumerate(NAMES):
        g = chr(65 + i)
        for gr in [brief["groups"][i], patch["groups"][i]]:
            gr["name"] = name
        unit = project["waiting_units"][i]
        unit["minimum_seats"] = 6
        unit["serves"].append("front" + g)
        base = next(x for x in patch["nodes"] if x["id"] == "clinic" + g)
        rr = next(x for x in brief["rooms"] if x["id"] == "clinic" + g)
        rr["count"]["value"] = base["quantity"] = ([5, 4, 4] if label != "H" else [4, 6, 5])[i]
        for row in brief["rooms"]:
            if row["id"] == "wait" + g:
                row["unit_net_m2"]["value"] = [54, 54, 54][i] if label != "H" else [48, 60, 54][i]
        for row in brief["rooms"] + patch["nodes"]:
            if row["group_id"] == g:
                for old in ("全科", "专科", "复诊"):
                    row["name"] = row["name"].replace(old, name)
        flow = next(x for x in patch["circulation"] if x["route"][-1] == base["id"])
        for j, (title, kind, area) in enumerate([("初诊室", "consultation", 18), *PUBLIC[i], *SUPPORT]):
            key = ("front" if not j else f"room{j}") + g
            number = 2 if not j else 1
            room = deepcopy(rr)
            room.update(id=key, name=name + title if not j or j > 3 else title)
            room["count"]["value"] = number
            room["unit_net_m2"]["value"] = area
            brief["rooms"].append(room)
            node = deepcopy(base)
            node.update(id=key, room_id=key, name=room["name"], quantity=number)
            node["semantics"]["type"] = kind
            patch["nodes"].append(node)
            if j in (1, 2, 3):
                project["joint_program"]["public_rooms"].append(key)
            patch["entrance_assignments"][0]["target_node_ids"].append(key)
            patch["relations"].append(
                dict(
                    id="edge" + key,
                    kind="access",
                    from_id=flow["route"][-2],
                    to_id=key,
                    via_ids=[],
                    basis_ids=["intent"],
                )
            )
            patch["circulation"].append(
                dict(
                    id="path" + key,
                    kind="patient" if j in (0, 1, 2, 3, 6) else "staff",
                    route=flow["route"][:-1] + [key],
                    description="按服务范围到达",
                    basis_ids=["intent"],
                )
            )
    for record in [
        *brief["site"].values(),
        *[x[t] for x in brief["rooms"] for t in ("count", "unit_net_m2")],
    ]:
        if record["value"] is not None:
            record.update(status="project_record", basis=SOURCE)
    project["joint_program"]["room_types"] = {
        r["room_id"]: r["semantics"]["type"] for r in patch["nodes"] if r["room_id"]
    }
    project["prohibited_transit"] = [
        f"brief:{r['id']}:{n+1}"
        for r in brief["rooms"]
        if project["joint_program"]["room_types"][r["id"]] != "hall"
        for n in range(r["count"]["value"])
    ]
    if mode == "side":
        halls = {u["hall"].split(":")[1] for u in project["waiting_units"]}
        branches = {e["from_id"]: e["to_id"] for e in patch["relations"] if e["from_id"] in halls}
        for e in patch["relations"]:
            if e["from_id"] == "main" and e["to_id"] in halls:
                e["to_id"] = branches[e["to_id"]]
        for flow in patch["circulation"]:
            path = flow["route"]
            if path[-1] in halls:
                path.insert(-1, branches[path[-1]])
            else:
                flow["route"] = [x for x in path if x not in halls]
        patch["basis"][0]["statement"] = "候诊旁接区廊，服务顺序按各厅核查"
    patch["instance_plan"] = instance_plan(patch)
    return data


if __name__ == "__main__":
    from core.workspace import ACCEPTANCE
    from experiments.layout05_scale import write
    from experiments.layout06_trials import trial
    from tools.layout_geometry.audit import fingerprint
    from experiments.layout07_trials import check_frozen

    root = ACCEPTANCE / "layout07A-20261215"
    fingerprint06 = check_frozen(require_lock=False)
    root.mkdir(parents=True, exist_ok=False)
    data = {k: commission(k) for k in ("M", "N", "H")}
    write(
        root / "freeze.json",
        dict(
            baseline=fingerprint06,
            sources={k: fingerprint([v["project"], v["brief"]]) for k, v in data.items()},
            protocol="06 shared/gate/side. 07 同项目和清单。先通过交付和服务，再对照最长、中位、交通、接近、席位、临外、功能和拓扑。H 最后启用。",
        ),
    )
    for label in ("M", "N"):
        for method in ("shared", "gate", "side"):
            trial(root / "baseline" / label / method, commission(label, method))
