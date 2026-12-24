"""Researcher-authored graphs. No coordinates, door positions or layout answers."""

from layout_engine.traffic import VERSION, validate_graph

PUBLIC = ["patient", "staff"]
STAFF = ["staff"]


def node(name, group, kind="room", **attrs):
    return dict(name=name, group=group, kind=kind, transit=kind == "traffic", **attrs)


def graph(key, nodes, edges, source, basis):
    rows = []
    for i, (typ, a, b, roles, *opts) in enumerate(edges, 1):
        rows.append(
            dict(
                id=f"{key}-{i:02}",
                type=typ,
                a=a,
                b=b,
                roles=roles,
                level="must",
                source=source,
                basis=basis,
            )
            | (opts[0] if opts else {})
        )
    return validate_graph(dict(version=VERSION, id=key, nodes=nodes, relations=rows))


def imaging_example():
    nodes = {
        "wait": node("候诊分配", "shared", "waiting", distribution=True),
        "back": node("医护通道", "shared", "traffic"),
    }
    nodes["wait"]["transit"] = True
    edges = [("interface", "wait", "@public", PUBLIC), ("interface", "back", "@staff", STAFF)]
    for i in range(3):
        room, control = f"scan{i}", f"control{i}"
        nodes[room] = node("机房", str(i))
        nodes[control] = node("控制", str(i))
        edges.extend(
            [
                ("door", "wait", room, PUBLIC),
                ("serves", "wait", room, ["patient"]),
                ("door", room, control, STAFF),
                ("door", "back", control, STAFF),
            ]
        )
    return graph("demo", nodes, edges, "research", "三机房独立表达测试")


# Scope includes only the shared interfaces used by the unit. S020 continues to other specialties.
# Roles on source drawings are interpretations. They do not certify real access control.
READINGS = {
    "69": (
        "共享大厅内科",
        [20, 22, 23, 24],
        [20],
        [20],
        [(20, 22), (20, 23), (20, 24)],
        [],
        [],
        [],
        [(20, 22), (20, 23), (20, 24)],
        [(20, "public")],
    ),
    "28": (
        "双机共控 CT",
        [44, 45, 49, 50, 51, 57],
        [44, 45, 57],
        [45],
        [],
        [(45, 44)],
        [(45, 57), (49, 57), (50, 57), (51, 57), (50, 49), (50, 51), (44, 50)],
        [],
        [],
        [(45, "public"), (57, "staff")],
    ),
    "44": (
        "中西药发放",
        [5, 18, 19, 20, 21, 31, 34],
        [5, 31],
        [],
        [],
        [(31, 5)],
        [(5, 21), (21, 18), (21, 19), (21, 20), (5, 34)],
        [(31, 21)],
        [(31, 21)],
        [(31, "public"), (21, "staff")],
    ),
    "107": (
        "药房工作区 300–306",
        [88, 89, 90, 91, 92, 93, 94, 112],
        [94, 112],
        [94],
        [(94, 93)],
        [(112, 94)],
        [(93, 88), (88, 89), (88, 90), (88, 91), (88, 92)],
        [],
        [(94, 93)],
        [(112, "public")],
    ),
    "70": (
        "儿科输液与诊疗",
        [19, 20, 21, 22, 23, 24, 25, 26, 27, 29],
        [21, 22, 29],
        [21, 22],
        [(22, 19), (22, 20), (22, 23), (22, 24), (22, 25), (21, 26)],
        [(29, 22), (22, 21)],
        [(22, 27)],
        [(29, 27)],
        [(21, 26), (22, 24), (22, 23)],
        [(29, "public")],
    ),
}


def sample(sid):
    import json
    from .traffic_samples import assets, source, DATASETS

    files = assets()[sid]
    raw = json.loads(source(files, "annotation").read_bytes())

    def ident(n):
        return f"S{n:03}"

    rooms = {r["id"]: r for r in raw["spaces"]}
    label, keys, paths, wait, doors, opened, work, windows, service, ports = READINGS[sid]
    nodes = {}
    for n in keys:
        k = ident(n)
        kind = "waiting" if n in wait else "traffic" if n in paths else "room"
        shared = (sid, n) in {
            ("69", 20),
            ("28", 44),
            ("28", 45),
            ("28", 57),
            ("44", 31),
            ("107", 112),
            ("70", 29),
        }
        nodes[k] = node(rooms[k]["name"], "shared" if shared else label, kind, shared=shared)
        nodes[k]["transit"] = n in paths
    access = next(
        r
        for r in map(
            json.loads, (DATASETS / "access_review/direct_access.jsonl").read_bytes().splitlines()
        )
        if r["sample_id"] == sid
    )
    observed = {frozenset(pair) for pair in access["access"] if set(pair) <= nodes.keys()}
    expected = {frozenset(map(ident, pair)) for pair in doors + opened + work}
    if expected != observed:
        raise ValueError((sid, expected ^ observed))
    edges = []
    for typ, pairs, roles in [
        ("door", doors, PUBLIC),
        ("open", opened, PUBLIC),
        ("door", work, STAFF),
        ("window", windows, ["patient"]),
        ("serves", service, ["patient"]),
    ]:
        for a, b in pairs:
            pair = {ident(a), ident(b)}
            rel = next((r for r in raw["relations"] if {r["source"], r["target"]} == pair), {})
            if typ == "window" and rel.get("type") != "service":
                raise ValueError(pair)
            basis = rel.get("id", "复核通行边")
            if typ == "serves":
                basis = "原图功能与候诊界面判读，非通行标签"
            if typ == "door" and (
                any(o["kind"] == "open_passage" for o in rel.get("openings", []))
                or sid == "44"
                and a == 21
            ):
                typ_actual = "open"
            else:
                typ_actual = typ
            edges.append(
                (
                    typ_actual,
                    ident(a),
                    ident(b),
                    roles,
                    dict(
                        basis=basis,
                        evidence="located" if rel.get("openings") else "concept",
                        role_basis="研究解释，非门禁记录",
                    ),
                )
            )
    for n, role in ports:
        edges.append(
            (
                "interface",
                ident(n),
                "@" + role,
                STAFF if role == "staff" else PUBLIC,
                dict(source="research", basis="截取单元对外接口，非建筑外门复原"),
            )
        )
    return graph(sid, nodes, edges, "drawing/" + sid, label)
