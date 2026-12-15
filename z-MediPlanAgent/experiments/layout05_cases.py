"""Fixed programming inputs. All dimensions are synthetic unless the survey adapter says otherwise."""

from copy import deepcopy
from itertools import product

from tools.space_instances import expand_instances

BASIS = "Layout05 构造任务条件单。仅用于受控试验。"
ORIGIN = dict(kind="project_record", reference=BASIS)


def site(width, depth, second=False, obstacle=False):
    def polygon(x, y, w, h):
        return dict(
            polygon=dict(exterior=[[x, y], [x + w, y], [x + w, y + h], [x, y + h]], holes=[]), origin=ORIGIN
        )

    anchors = [dict(id="topology:west:1", point=[0, depth / 2], origin=ORIGIN)]
    if second:
        anchors.append(dict(id="topology:east:1", point=[width, depth / 2], origin=ORIGIN))
    return dict(
        layout_site=dict(
            units="m",
            frame="本地西南角为原点，东向 X，北向 Y",
            boundary=polygon(0, 0, width, depth),
            buildable_areas=[polygon(1, 1, width - 2, depth - 2)],
            entrance_anchors=anchors,
        ),
        fixed_objects=[dict(id="court", kind="court", **polygon(width / 2, 1, 5, 3))] if obstacle else [],
        minimum_waiting_seats=4,
    )


def fact(value):
    return dict(value=value, status="user_confirmed", basis=BASIS)


def program(n, variant="A", factor=None):
    rooms = []
    second, multi, groups = (factor == v for v in ("second_entry", "two_units", "clusters"))
    width = {"A": 4 * n + 6, "B": round(2.7 * n + 5), "C": round(2.16 * n + 6), "D": round(2.4 * n + 7)}[
        variant
    ]
    depth = round(66 * n / (width - 2), 2) + 2
    project = site(width, depth, second, factor == "court")
    stores = max(1, round(n / 6))
    offices = max(1, round(n / 5))
    clinics = n - 3 - stores - offices

    def add(key, name, count, area, kind, group="general"):
        rooms.append(
            (dict(id=key, name=name, group_id=group, count=fact(count), unit_net_m2=fact(area)), kind)
        )

    split = multi or groups
    add("consult", "普通诊室", clinics // 2 if split else clinics, 18, "consultation")
    if split:
        add("consultB", "专科诊室", clinics - clinics // 2, 18, "consultation", "special")
    add("store", "库房", stores, 15, "storage")
    add("office", "办公室", offices, {"A": 15, "B": 16, "C": 17, "D": 16.5}[variant], "office")
    add("waiting", "候诊", 1, 27 if multi else 36, "hall")
    if multi:
        add("waitingB", "专科候诊", 1, 27, "hall", "special")
        project["waiting_units"] = [
            dict(hall="brief:waiting:1", serves=["consult"], minimum_seats=4),
            dict(hall="brief:waitingB:1", serves=["consultB"], minimum_seats=4),
        ]
    units = [dict(id="general", name="全科")]
    if split:
        units.append(dict(id="special", name="专科"))
    brief = dict(
        summary=BASIS,
        site=dict(
            site_m2=fact(width * depth),
            buildable_footprint_m2=fact((width - 2) * (depth - 2)),
            target_gross_floor_m2=dict(value=None, status="pending", basis="不指定总建面"),
        ),
        groups=units,
        rooms=[r for r, _ in rooms],
        requirements=[],
        relationships=[],
        open_questions=[],
        project_revision=1,
    )
    extra = [("west", "入口", "entrance"), ("spine", "主廊", "corridor")]
    if second:
        extra.append(("east", "工作入口", "entrance"))
    if groups:
        extra.extend([("local", "全科廊", "corridor"), ("localB", "专科廊", "corridor")])
    spec = [(key, name, kind, "support", None, 1) for key, name, kind in extra]
    spec.extend((r["id"], r["name"], kind, r["group_id"], r["id"], r["count"]["value"]) for r, kind in rooms)
    basis = ["task"]
    nodes = [
        dict(
            id=k,
            name=name,
            room_id=rid,
            group_id=group,
            quantity=count,
            basis_ids=basis,
            semantics=dict(
                type=kind,
                level="open_space" if kind in ("entrance", "hall", "corridor") else "room",
                known="unknown",
                scope="outpatient",
                functional_zone="unknown",
            ),
        )
        for k, name, kind, group, rid, count in spec
    ]
    axes = ["west"] + (["east"] if second else [])
    branches = ["local", "localB"] if groups else []
    pairs = [(key, "spine") for key in axes + branches]
    paths = []
    for row, kind in rooms:
        key = row["id"]
        route = ["east" if second and kind in ("storage", "office") else "west", "spine"]
        if groups and kind == "consultation":
            route.append("local" if key == "consult" else "localB")
        pairs.append((route[-1], key))
        paths.append((route + [key], "staff" if kind in ("storage", "office") else "patient"))
    assignments = []
    for axis in axes:
        assignments.append(
            dict(
                id="for_" + axis,
                entrance_node_ids=[axis],
                basis_ids=basis,
                target_node_ids=[path[-1] for path, _ in paths if path[0] == axis],
                transit_node_ids=["spine", *branches],
            )
        )
    patch = dict(
        summary=BASIS,
        nodes=nodes,
        groups=[g | dict(basis_ids=basis) for g in units + [dict(id="support", name="入口交通")]],
        constraints=[],
        open_questions=[],
        entrance_assignments=assignments,
        basis=[dict(id="task", kind="design_judgment", reference=None, statement=BASIS)],
        relations=[
            dict(id=f"A{i}", from_id=a, to_id=b, kind="access", via_ids=[], basis_ids=basis)
            for i, (a, b) in enumerate(pairs)
        ],
        circulation=[
            dict(id=f"P{i}", kind=kind, route=path, description=BASIS, basis_ids=basis)
            for i, (path, kind) in enumerate(paths)
        ],
    )
    patch["instance_plan"] = instance_plan(patch)
    return dict(project=project, brief=brief, patch=patch, source="constructed", factor=factor)


def instance_plan(patch, previous=None):
    nodes = patch["nodes"]
    instances = expand_instances(nodes, previous or {})["instances"]

    def expand(seq):
        return product(*[[r["id"] for r in instances if r["node_id"] == k] for k in seq])

    return dict(
        relations=[
            dict(from_id=a, to_id=b, kind=e["kind"])
            for e in patch["relations"]
            if e["kind"] in ("access", "separate")
            for a, b in expand([e["from_id"], e["to_id"]])
        ],
        circulation=[
            dict(flow_id=f["id"], route=list(path))
            for f in patch["circulation"]
            for path in expand(f["route"])
        ],
        via=[
            dict(relation_id=f["id"], route=list(path))
            for f in patch["relations"]
            if f["kind"] == "via"
            for path in expand([f["from_id"], *f["via_ids"], f["to_id"]])
        ],
        blocking_questions=[],
    )


def matrix():
    cases = {"S10": program(10)}
    for n in [20, 35, 50]:
        for variant in "ABC":
            cases[f"S{n}{variant}"] = program(n, variant)
    for factor in ("second_entry", "two_units", "clusters", "court"):
        cases[f"S20_{factor}"] = program(20, "A", factor)
    for n in (60, 61):
        cases[f"S{n}"] = program(n)
    return cases


def holdout():
    return {"transfer": program(29, "D", "two_units")}
