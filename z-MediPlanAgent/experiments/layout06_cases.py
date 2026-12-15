"""Constructed programmes and design decisions. No plan coordinates enter these contracts."""

from copy import deepcopy
from shapely import box, union_all

from experiments.layout05_cases import fact, instance_plan
from tools.layout_design import polygon_data

REFERENCE = "Layout06 构造条件单。以 55 号的分科、候诊和库房类型为参考，数量、面积与用地均为试验设定。"
BASIS = ["intent"]
RANK = [
    "delivery_gate",
    "complete_assigned_journeys",
    "longest_m",
    "median_m",
    "cross_hall_roundtrip_m",
    "traffic_share",
    "exterior_approach_m",
    "candidate",
]
POLICY = dict(
    version="06.1",
    criterion="metric-schematic-2",
    order=RANK,
    precision=3,
    grid_m=1,
    connector_m=3,
    depths_mm=[5000, 4500],
    maximum_directions=3,
    max_pairs=6000,
    max_routes=48,
    expansions=25000,
    live_steps=140,
    extension=70,
    model="deepseek-v4.1-flash-1017/hs14",
    worker_count=1,
)


def site(width, height, anchors, build=None, court=None):
    def region(g):
        return dict(polygon=polygon_data(g), origin=dict(kind="project_record", reference=REFERENCE))

    red = box(0, 0, width, height)
    footprint = build if build is not None else box(1, 1, width - 1, height - 1)
    points = [
        dict(id=f"topology:{name}:1", point=point, origin=region(red)["origin"])
        for name, point in anchors.items()
    ]
    project = dict(
        layout_site=dict(
            units="m",
            frame="Local XY, southwest origin, east X north Y",
            boundary=region(red),
            buildable_areas=[region(footprint)],
            entrance_anchors=points,
        ),
        fixed_objects=[] if court is None else [dict(id="garden", kind="court", **region(court))],
    )
    return project


def programme(project, pockets=True, count=2, foyer=False, clinics=6):
    project = deepcopy(project)
    site = project["layout_site"]
    outer = site["boundary"]["polygon"]["exterior"]
    from shapely import Polygon

    groups = []
    rooms = []
    nodes = []
    paths = []
    pairs = []
    units = []
    entrances = [a["id"].split(":")[1] for a in site["entrance_anchors"]]
    scopes = {
        k: dict(
            id="for_" + k,
            entrance_node_ids=[k],
            target_node_ids=[],
            transit_node_ids=["main"],
            basis_ids=BASIS,
        )
        for k in entrances
    }

    def node(key, name, kind, g="access", qty=1, area=None):
        if area is not None:
            rooms.append(dict(id=key, name=name, group_id=g, count=fact(qty), unit_net_m2=fact(area)))
        nodes.append(
            dict(
                id=key,
                name=name,
                room_id=key if area else None,
                group_id=g,
                quantity=qty,
                semantics=dict(
                    type=kind,
                    level="open_space" if kind in ("entrance", "corridor", "hall") else "room",
                    known="unknown",
                    scope="outpatient",
                    functional_zone="unknown",
                ),
                basis_ids=BASIS,
            )
        )

    node("main", "公共交通", "corridor")
    for entry in entrances:
        node(entry, "门诊入口" if entry == entrances[0] else "分区入口", "entrance")
        if foyer:
            node("lobby", "前室", "hall")
            pairs.extend([(entry, "lobby"), ("lobby", "main")])
            scopes[entry]["transit_node_ids"].append("lobby")
        else:
            pairs.append((entry, "main"))
    project["minimum_waiting_seats"] = 4 * count
    for i, label in enumerate(["全科", "专科", "复诊"][:count]):
        g = chr(65 + i)
        groups.append(dict(id=g, name=label))
        e = entrances[i % len(entrances)]
        route = [e] + (["lobby"] if foyer else []) + ["main"]
        hall, branch = "wait" + g, "local" + g
        node(hall, label + "候诊", "hall", g, 1, 27)
        units.append(dict(hall=f"brief:{hall}:1", serves=["clinic" + g], minimum_seats=4))
        pairs.append(("main", hall))
        paths.append((route + [hall], "patient"))
        scopes[e]["target_node_ids"].append(hall)
        if pockets:
            node(branch, label + "区廊", "corridor", g)
            pairs.append((hall, branch))
            route.extend([hall, branch])
            scopes[e]["transit_node_ids"].extend([hall, branch])
        for token, kind, name, n, area in [
            ("clinic", "consultation", "诊室", clinics, 18),
            ("store", "storage", "库房", 1, 15),
            ("office", "office", "办公室", 1, 15),
        ]:
            key = token + g
            node(key, label + name, kind, g, n, area)
            pairs.append((route[-1], key))
            paths.append((route + [key], "patient" if kind == "consultation" else "staff"))
            scopes[e]["target_node_ids"].append(key)
    project["waiting_units"] = units
    project["prohibited_transit"] = [
        f"brief:{r['id']}:{i+1}"
        for r in rooms
        if not r["id"].startswith("wait")
        for i in range(r["count"]["value"])
    ]
    brief = dict(
        summary=REFERENCE,
        project_revision=1,
        groups=groups,
        rooms=rooms,
        relationships=[],
        requirements=[],
        open_questions=[],
        site=dict(
            site_m2=fact(Polygon(outer).area),
            buildable_footprint_m2=fact(Polygon(site["buildable_areas"][0]["polygon"]["exterior"]).area),
            target_gross_floor_m2=dict(value=None, status="pending", basis="不核总建面"),
        ),
    )
    patch = dict(
        nodes=nodes,
        summary=REFERENCE,
        groups=[dict(**g, basis_ids=BASIS) for g in groups + [dict(id="access", name="公共")]],
        relations=[
            dict(id=f"door{i}", kind="access", from_id=a, to_id=b, via_ids=[], basis_ids=BASIS)
            for i, (a, b) in enumerate(pairs)
        ],
        circulation=[
            dict(id=f"flow{i}", kind=k, route=p, basis_ids=BASIS, description="按服务范围通行")
            for i, (p, k) in enumerate(paths)
        ],
        constraints=[],
        entrance_assignments=list(scopes.values()),
        basis=[
            dict(
                id="intent",
                kind="design_judgment",
                reference=None,
                statement="分区候诊衔接区廊，缩小跨区穿行范围" if pockets else "共用交通，缩短候诊区间距离",
            )
        ],
        open_questions=[],
    )
    patch["instance_plan"] = instance_plan(patch)
    return dict(project=project, brief=brief, patch=patch, source="constructed")


def matrix():
    regular = site(74, 26, {"west": [0, 13]})
    lobes = union_all([box(1, 1, 21, 25), box(21, 18, 29, 22), box(29, 1, 49, 25)])
    cases = dict(
        T0=programme(regular, False),
        T0b=programme(regular),
        T1=programme(site(50, 26, {"west": [0, 20]}, lobes)),
        T2=programme(site(54, 32, {"west": [0, 16]}, court=box(21, 6, 33, 26))),
        T3=programme(site(74, 26, {"west": [0, 13], "east": [74, 13]})),
    )
    permuted = deepcopy(cases["T2"])
    for k in ["rooms", "groups"]:
        permuted["brief"][k].reverse()
    for k in ["nodes", "groups", "relations", "circulation"]:
        permuted["patch"][k].reverse()
    permuted["patch"]["instance_plan"] = instance_plan(permuted["patch"])
    cases["reordered"] = permuted
    return cases


def reserve():
    return programme(
        site(66, 39, {"south": [32, 0]}, court=box(26, 21, 40, 34)), count=3, foyer=True, clinics=5
    )
