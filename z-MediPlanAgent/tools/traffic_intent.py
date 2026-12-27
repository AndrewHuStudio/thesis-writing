"""Decode compact relation lists. No room placement or automatic clinical choices."""

import networkx as nx
from core.tools import ToolError, object_schema, SHORT_TEXT
from layout_engine.traffic import validate_graph, VERSION
from layout_engine.clinical_access import ROLE_SETS
from layout_engine.site import anchors, approach_face
from .group_brief import NAME, seq
from .group_design import number
from .clinical import counters

MODES = {
    **ROLE_SETS,
    "open": ["patient", "staff"],
    "window": ["patient"],
    "serves": ["patient"],
    "near": [],
    "different_path": ["patient"],
    "different_group": [],
    "no_wall": [],
    "no_door": [],
    "wall": [],
}
GROUP = object_schema(
    id=NAME,
    rooms=SHORT_TEXT,
    waiting=dict(type="string"),
    through=dict(type="string"),
    distribution=dict(type="string"),
)
HUB = object_schema(
    id=NAME,
    group=NAME,
    name=NAME,
    minimum=number(8, 400),
    maximum=number(8, 500),
    short=number(2.4, 20),
)
LINK = object_schema(id=NAME, a=NAME, targets=SHORT_TEXT, mode={"enum": list(MODES)}, basis=SHORT_TEXT)
GATE = object_schema(node=NAME, gate=NAME)
FIELDS = dict(
    groups=seq(GROUP, 1, 40), hubs=seq(HUB, 0, 50), links=seq(LINK, 1, 250), entrances=seq(GATE, 1, 12)
)


def decode_graph(a, p, local=False):
    nodes = {}
    sizes = {}
    edges = []

    def put(k, v, s):
        if k in nodes:
            raise ToolError("duplicate", k)
        nodes[k] = v
        sizes[k] = s

    for group in a["groups"]:
        rooms = group["rooms"].split()
        wait = set(group["waiting"].split())
        distribute = set(group["distribution"].split())
        through = set(group.get("through", "").split()) | distribute
        if not distribute <= through <= wait <= set(rooms) or group["id"] in {"public", "back"}:
            raise ToolError("group", str(group))
        for k in rooms:
            if k not in p["rooms"]:
                raise ToolError("room", k)
            r = p["rooms"][k]
            put(
                k,
                dict(
                    name=r["name"],
                    group=group["id"],
                    kind="waiting" if k in wait else "room",
                    transit=k in through,
                    distribution=k in distribute,
                ),
                r,
            )
    if set(nodes) != set(p["rooms"]):
        raise ToolError("missing", str(set(p["rooms"]) - set(nodes)))
    groups = {v["group"] for v in nodes.values()}
    for h in a["hubs"]:
        if (
            h["group"] not in groups | {"public", "back"}
            or h["minimum"] > h["maximum"]
            or h["id"] in groups
        ):
            raise ToolError(
                "hub",
                f"{h} 的 group 仅允许 public、back 或下列已定义组 {sorted(groups)}。id 须与组名不同，面积下限须不大于上限。",
            )
        put(
            h["id"],
            dict(kind="traffic", group=h["group"], name=h["name"], transit=True),
            dict(area=h["minimum"], cap=h["maximum"], short=h["short"], aspect=20),
        )
    for item in a["links"]:
        mode = item["mode"]
        typ = "door" if mode in ROLE_SETS else mode
        for k in item["targets"].split():
            edge = dict(
                id=item["id"] + "/" + k,
                a=item["a"],
                b=k,
                type=typ,
                level="must",
                roles=MODES[mode],
                source="topology",
                basis=item["basis"],
            )
            if typ == "near":
                edge["limit"] = 12
            if typ == "open":
                edge["width"] = 1.8
            edges.append(edge)
    from layout_engine.site import anchor_roles,primary_anchor
    gate_roles=anchor_roles(p) if not local else {}
    primary=primary_anchor(p) if not local else "main"
    role_names={"patient":"patient","staff":"work","logistics":"supply","waste":"disposal"}
    for gate in a["entrances"]:
        k = gate["gate"]
        if not local and k not in anchors(p):
            raise ToolError("gate", k)
        roles = {
            "main": MODES["patient"],
            "staff": MODES["work"],
            "logistics": MODES["supply"],
            "waste": MODES["disposal"],
        }
        if not local and gate_roles.get(k) in role_names:
            users=MODES[role_names[gate_roles[k]]]
            expected="public" if gate_roles[k]=="patient" else "back"
            contract=p.get("source_contract",{})
            direct=gate["node"] in contract.get("rooms",{}) and expected=="back" and (
                k in contract["destination_obligations"][gate["node"]]["anchor_ids"].get(gate_roles[k],[]))
            if p.get("commission_contract") and nodes[gate["node"]]["group"]!=expected and not direct:
                raise ToolError("gate_role", k)
        elif k in roles:
            users=roles[k]
        else:
            raise ToolError("gate", k)
        i = 0 if local else approach_face(p, k)
        edges.append(
            dict(
                id="gate/" + k,
                a=gate["node"],
                b="@" + k,
                type="interface",
                level="must",
                face="WSEN"[i],
                width=3 if k == primary and not local else 1.6,
                roles=users,
                source="brief" if not local else "topology",
                basis="到达与实验接口",
            )
        )
        if not local and p.get("commission_contract"):
            edges[-1].update(entrance_role=gate_roles[k],primary=(k==primary))
            if k in contract.get("circulation",{}).get("shared_staff_gates",[]):
                edges[-1]["staff_arrival"]=True
    if not local:
        if set(x["gate"] for x in a["entrances"]) != set(anchors(p)):
            raise ToolError("gate", "全部入口各提交一次")
        lobby = next(gate["node"] for gate in a["entrances"] if gate["gate"] == primary)
        if (
            lobby not in sizes
            or nodes[lobby]["group"] != "public"
            or sizes[lobby]["area"] < p["brief"]["lobby"]
        ):
            raise ToolError("hall", "公众门必须接入满足冻结面积的公共厅")
    try:
        g = validate_graph(dict(version=VERSION, id="submitted", nodes=nodes, relations=edges))
    except ValueError as exc:
        raise ToolError("graph", str(exc)) from exc
    return g, sizes


def internal_rooms(b):
    from layout_engine.clinical_access import policies

    policy = policies(
        b["problem"], b["clinical"] | dict(links=[], windows=sorted(counters(b["clinical"])))
    )
    return {k for k, (kind, _) in policy.items() if kind == "staff"} | set(b.get("staff_only", ()))


def requirement_type(req):
    """Only explicit passage modes in the programme may request a door."""
    mode = req["mode"]
    if mode in ROLE_SETS and req["users"] and set(req["users"]) <= set(ROLE_SETS[mode]):
        return "door"
    if mode == "separate":
        return "no_door"
    if mode == "serves":
        return "serves"
    raise ToolError("requirement", f"临床需求类型或权限无效 {mode} {req['a']} {req['b']}")


def matches_requirement(edge, req, typ):
    if edge["type"] != typ or {edge["a"], edge["b"]} != {req["a"], req["b"]}:
        return False
    if typ == "door":
        # Sharing the staff role does not make a public or disposal door a work door.
        return set(edge["roles"]) == set(ROLE_SETS[req["mode"]])
    if typ == "serves":
        return edge["a"] == req["a"] and set(req["users"]) <= set(edge["roles"])
    return typ == "no_door"


def bind_brief(g, b):
    edges = g["relations"]
    windows = counters(b["clinical"])
    if {e["b"] for e in edges if e["type"] == "window"} != windows:
        raise ToolError(
            "windows", "窗口终点须准确覆盖 " + str(sorted(windows)) + "，不得把其他房间作窗口"
        )
    internal = internal_rooms(b)
    violations = [
        e["id"]
        for e in edges
        if e["type"] in {"door", "open", "interface"}
        and "patient" in e["roles"]
        and (windows | internal) & {e["a"], e["b"]}
    ]
    if violations:
        raise ToolError("access", "禁止患者进入内部工作或窗口内侧 " + str(violations))
    for i, r in enumerate(b["clinical"]["requirements"]):
        t = requirement_type(r)
        roles = ROLE_SETS[r["mode"]] if t == "door" else r["users"]
        if t == "door" and "patient" in roles and (windows | internal) & {r["a"], r["b"]}:
            raise ToolError("access", f"患者门不得进入内部工作或窗口内侧 {r['a']} {r['b']}")
        match = next(
            (e for e in edges if (e["level"] == "must" or r["level"] != "must")
             and matches_requirement(e, r, t)),
            None,
        )
        if match:
            match.setdefault("requirements", []).append(r)
        elif r["level"] == "must" and t != "no_door":
            raise ToolError("requirement", str(r))
        else:
            edges.append(
                dict(
                    id=f"brief/{i}",
                    type=t,
                    a=r["a"],
                    b=r["b"],
                    roles=list(roles),
                    source=r["source"],
                    basis=r["reason"],
                    level=r["level"],
                )
            )
    try:
        validate_graph(g)
    except ValueError as exc:
        raise ToolError("conflict", str(exc)) from exc


def preflight(p, g):
    from layout_engine.building_review import staff_access, itineraries

    nodes = g["nodes"]
    edges = g["relations"]
    doors = [
        e | dict(kind=e["type"])
        for e in edges
        if e["level"] == "must" and e["type"] in {"door", "open", "interface", "window"}
    ]
    access = {
        who: [[d["a"], d["b"]] for d in doors if d["kind"] != "window" and who in d["roles"]]
        for who in ("staff", "patient", "logistics", "waste")
    }
    check = dict(access=access, verified=[d["id"] for d in doors])
    errors = []
    reachable = staff_access(g, check, errors)
    unreachable = [k for k, v in nodes.items() if v["kind"] == "traffic" and k not in reachable]
    if unreachable:
        errors.insert(
            0,
            f"医护入口连通交通 {reachable}；断开的交通 {unreachable}，检查专用入口到公共网络间的工作门",
        )
    itineraries(p, g, dict(doors=doors), check, errors)
    from layout_engine.patient_access import missing

    windows = [(d["a"], d["b"]) for d in doors if d["kind"] == "window" and "patient" in d["roles"]]
    via = {k for k, v in nodes.items() if v.get("transit")}
    errors.extend("patient access " + k for k in missing(p, nx.Graph(access["patient"]), via, windows))
    public = {k for k, v in nodes.items() if v["group"] == "public"} | {"@main"}
    net = nx.Graph(access["patient"]).subgraph(public)
    if set(net) != public or not nx.is_connected(net):
        errors.append("公共图必须直连成网")
    if errors:
        raise ToolError("access", str(errors[:20]))
