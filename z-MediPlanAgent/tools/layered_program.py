"""Independent whole-building decisions and bounded expansion of clinical endpoints."""

from collections import defaultdict
import networkx as nx

from core.tools import ToolError
from layout_engine.clinical_access import role
from layout_engine.validation import fingerprint
from .clinical import counters
from .traffic_design import candidates
from .traffic_intent import decode_graph, internal_rooms, MODES
from .floor_input import checked_graph


def classify(b):
    p = b["problem"]
    staff = internal_rooms(b)
    windows = counters(b["clinical"])
    duties = defaultdict(set)
    for t in p["trips"]:
        who = role(t["role"])
        if who in ("logistics", "waste"):
            for k in t["stops"]:
                if k in p["rooms"]:
                    duties[k].add(who)
    groups = defaultdict(list)
    for k, r in p["rooms"].items():
        groups[r["service"]].append(k)
    return groups, staff, windows, duties


def programme(a, b, prior):
    """Validate only group-level allocation. No draft or room-opening list required."""
    p = b["problem"]
    groups, staff, windows, duties = classify(b)
    concept = a["concept"]
    public = concept["public"]
    backs = concept["back"]
    ids = [x["id"] for x in public + backs]
    if (
        len(set(ids)) != len(ids)
        or (set(p["rooms"]) | set(groups) | {"public", "back"}) & set(ids)
        or any(k.startswith(("@", "#", "$", "_")) for k in ids)
    ):
        raise ToolError("id", "交通节点 ID 须唯一并区别于房间、组名。")
    pub = {x["id"] for x in public}
    served = {}
    parents = {}
    gates = {}
    for x in public:
        key = x["id"]
        # The virtual entrance is distinct from a model-authored hall also named main.
        # In that case only the self-marked hall is the root. Other references name the hall.
        if x["parent"] == "main" and (key == "main" or "main" not in pub):
            if "main" in gates:
                raise ToolError(
                    "root", "只有主厅的 parent 填 main。其他公共段 parent 用已定义主厅 ID " + gates["main"]
                )
            gates["main"] = key
        elif x["parent"] in pub:
            parents[key] = x["parent"]
        else:
            raise ToolError("parent", "公共父节点须为 main 或其他公共节点")
        for u in x["services"]:
            if u in served or u not in groups:
                raise ToolError("groups", "重复或未定义的服务组 " + u)
            served[u] = key
    needed = {u for u, rooms in groups.items() if (set(rooms) - staff) or set(rooms) & windows}
    if not needed <= served.keys():
        raise ToolError("groups", "尚未分配患者服务组 " + str(sorted(needed - served.keys())))
    for x in backs:
        parent = x["parent"]
        if parent == "main" and parent not in ids:
            parent = gates.get("main")
        if parent not in ids:
            raise ToolError("parent", "受控交通的 parent 填已定义节点的实际 ID，如 " + str(ids))
        parents[x["id"]] = parent
        for gate in x["gates"]:
            if gate in gates:
                raise ToolError("gate", "重复来向 " + gate)
            gates[gate] = x["id"]
    if (
        set(gates) != {"main", "logistics", "waste", "staff"}
        or not nx.is_tree(nx.Graph(list(parents.items())))
        or len(parents) != len(ids) - 1
    ):
        raise ToolError("network", "每个来向分配一次，各段须接到主入口且不能自接或循环")
    near = []
    for left, right in concept["near"]:
        if left == right or not {left, right} <= groups.keys():
            raise ToolError("near", "仅填不同的功能组号")
        near.append([left, right])
    pool = candidates(b)
    reviews = []
    seen = set()
    for x in a["review"]:
        k = x["id"]
        if k not in pool or k in seen:
            raise ToolError(
                "prior", k + " 无效或重复；review.id 只用 review_ids_only 内的 P 编号：" + str(list(pool)[:8])
            )
        seen.add(k)
        reviews.append(x | dict(a=pool[k][0], b=pool[k][1], logit=pool[k][2], relations=[]))
    return dict(
        version="hierarchy/1",
        project=fingerprint(p),
        building=concept,
        assignments=served,
        gates=gates,
        parents=parents,
        review=reviews,
        typology_review=a["typology_review"],
        prior_receipt=fingerprint(prior),
        prediction_input=b["prediction"]["input_sha256"],
        scopes={
            u: dict(
                rooms=keys,
                patient=served.get(u),
                staff=gates["staff"],
                controlled={k: sorted(duties[k]) for k in keys if duties[k]},
            )
            for u, keys in groups.items()
        },
    )


def expand(intent, b, variant=0):
    from agents.scale_design import WAITING

    p = b["problem"]
    if fingerprint(p) != intent["project"]:
        raise ToolError("binding", "房表已变更")
    groups, staff, windows, duties = classify(b)
    if "commission09" in p:
        WAITING = {r["name"] for r in p["rooms"].values() if r["kind"] == "hall"}
    given = intent["building"]
    gates = intent["gates"]
    public = {x["id"]: x for x in given["public"]}
    hubs = []
    ranks = {gates["main"]: 0}

    def rank(k):
        if k not in ranks:
            ranks[k] = 1 + rank(intent["parents"][k])
        return ranks[k]

    for x in given["public"] + given["back"]:
        k = x["id"]
        main = k == gates["main"]
        pub = k in public
        if pub:
            rank(k)
        load = sum(len(groups[u]) for u in x.get("services", []))
        lo = max(p["brief"]["lobby"] if main else 0, 12 if pub else 10, 2 * load)
        short = max(3 if pub else 2.4, (lo / 5) ** 0.5 if x.get("shape") == "hall" else 2.4)
        cap = max(lo * 1.7, lo + 48, 9 * load, 64 if not pub else 45)
        hubs.append(
            dict(id=k, name=x["name"], group="public" if pub else "back", minimum=lo, maximum=cap, short=short)
        )
    links = []

    def link(a, b, mode, reason):
        pairs = [e for e in links if {a, b} == {e["a"], e["targets"]} and e["mode"] == mode]
        if not pairs:
            links.append(dict(id="L" + str(len(links) + 1), a=a, targets=b, mode=mode, basis=reason))

    structured = "structure" in given
    if structured:
        from .organization11 import routes

        for a, z in routes(given)[0]:
            link(a, z, "open", "主次公共空间")
    for k, other in intent["parents"].items():
        if not structured or k not in public:
            link(other, k, "open" if k in public else "work", "主次公共空间" if k in public else "医护受控接入")
    allocation = defaultdict(list)
    waiting = set()
    access = {}
    joint = "coordination" in intent
    corridors = {}
    if joint:
        if "commission09" in p:
            from .care09 import assemble
        else:
            from .coordinated_units import assemble

        corridors = assemble(intent, b, groups, staff, duties, link, hubs, allocation, waiting, access)
    assigned = {
        k: row["waiting"] for row in intent.get("clinical_routes", [])
        if row["level"] == "must" for k in row["clinics"]
    }
    # Split clinical areas from controlled work and transport fronts, keeping the service identity.
    for u, keys in groups.items():
        target = intent["assignments"].get(u)
        waits = [k for k in keys if p["rooms"][k]["name"] in WAITING and k not in staff and k not in access]
        if given["waiting"] != "distribute":
            waits = []
        waiting.update(waits if structured else waits[:1])
        for k in keys:
            if k in access:
                continue
            routes = []
            through = None
            if k not in staff or k in windows:
                if structured and len(waits) > 1:
                    through = k if k in waits else assigned.get(k)
                    if through not in waits:
                        raise ToolError(
                            "waiting", f"{u} 的 {k} 无唯一候诊分配点 {waits}，请明确本科服务范围或选 quiet",
                            affected_entities=[k, *waits], retry_unchanged=False,
                        )
                elif waits and (structured or k == waits[0] or not duties[k] or variant % 2 == 0):
                    through = waits[0]
                via = through if through and k != through else target
                routes.append((via, "window" if k in windows else "patient"))
            for who in sorted(duties[k]):
                routes.append((gates[who], "supply" if who == "logistics" else "disposal"))
            if k in staff and not duties[k]:
                routes.append((gates["staff"], "work"))
            access[k] = routes
            # Rooms with multiple external obligations receive individual perimeter options.
            local = through and (k == through or any(v == through for v, m in routes))
            if local:
                owner = u + "_" + through if structured and len(waits) > 1 else u
            else:
                owner = u + "_" + (k if len(routes) > 1 else routes[0][0])
            allocation[owner].append(k)
            for v, m in routes:
                link(v, k, m, "功能组接入策略及角色权限")

    def distribute(keys, via, stem, mode, name):
        key = "_" + stem
        for k in keys:
            for owner, members in list(allocation.items()):
                if k in members:
                    members.remove(k)
                    if not members:
                        del allocation[owner]
                    break
            for e in links:
                if e["a"] == via and e["targets"] == k and e["mode"] == mode:
                    e["a"] = key
            access[k] = [(key, mode)]
        allocation[stem] = keys
        pid = "_" + stem + "_0"
        corridors[stem] = pid
        hubs.append(
            dict(
                id=key,
                name=name,
                group=pid,
                minimum=max(12, 3 * len(keys)),
                maximum=14 * len(keys) + 20,
                short=2.4,
            )
        )
        link(via, key, mode, "组内工作或服务界面分配")

    if not structured:
        # Older unstructured tools explore aisle variants. Explicit networks are binding.
        pools = defaultdict(list)
        for u, keys in groups.items():
            for k in keys:
                if access[k] == [(gates["staff"], "work")]:
                    pools[intent["assignments"].get(u, "staff")].append(k)
        if sum(map(len, pools.values())) > 6:
            for j, keys in enumerate(pools.values()):
                for start in range(0, len(keys), 5):
                    subset = keys[start : start + 5]
                    if len(subset) > 1:
                        distribute(subset, gates["staff"], f"staff{j}_{start}", "work", "工作内廊")
        for key, members in list(allocation.items()):
            if len(members) >= 5 and all(access[k] == access[members[0]] for k in members):
                via, mode = access[members[0]][0]
                if mode == "patient" and via in public:
                    distribute(list(members), via, "local" + key, mode, "组内分配")
    pods = []
    for key, rooms in allocation.items():
        size = len(rooms)
        if key not in corridors and not set(rooms) & waiting:
            if structured:
                size = given["structure"].get("batch", size)
            else:
                size = 3 if not variant else 2
        for idx in range(0, len(rooms), size):
            members = rooms[idx : idx + size]
            transit = sorted(set(members) & waiting)
            pods.append(
                dict(
                    id="_" + key + "_" + str(idx),
                    rooms=" ".join(members),
                    waiting=" ".join(k for k in members if p["rooms"][k]["name"] in WAITING),
                    through=" ".join(transit),
                    distribution="",
                )
            )
    # Clinical obligations keep their own provenance. Only confirmed obligations add hard edges.
    for r in b["clinical"]["requirements"]:
        if r["level"] == "must" and r["mode"] != "separate":
            mode = r["mode"]
            if mode not in MODES:
                raise ToolError("clinical", str(r))
            link(r["a"], r["b"], mode, r["reason"])
    g, sizes = decode_graph(
        dict(groups=pods, hubs=hubs, links=links, entrances=[dict(gate=k, node=v) for k, v in gates.items()]), p
    )
    from .clinical_routes import apply_routes
    apply_routes(intent, g, sizes, access, staff)
    for h in given["back"]:
        k = h["id"]
        sizes[k]["cap"] = max(sizes[k]["cap"], sum(10 for e in g["relations"] if k in (e["a"], e["b"])))
    for k in public:
        if public[k]["shape"] == "hall":
            sizes[k]["aspect"] = 4.5
    if joint:
        from .coordinated_units import specialize

        specialize(g, intent, p)
    # Rank a short list of soft local contacts. Service windows cannot create patient doors.
    # Explicit circulation proposals admit only selected optional frontages.
    pool = {} if structured else candidates(b)
    reviewed = {x["id"]: x["action"] for x in intent["review"]}
    soft = []
    used = defaultdict(int)
    for label, (a, z, score) in sorted(
        pool.items(), key=lambda item: (reviewed.get(item[0]) != "prefer", -item[1][2])
    ):
        if reviewed.get(label) == "reject":
            continue
        if a == "FOY":
            a = gates["main"]
        if z == "FOY":
            z = gates["main"]
        if {a, z} - g["nodes"].keys() or a == z or max(used[a], used[z]) >= 2:
            continue
        if any({e["a"], e["b"]} == {a, z} and e["type"] in ("door", "window", "open") for e in g["relations"]):
            continue
        if a in staff or z in staff:
            continue
        # Only evaluate optional contacts through an authorized distribution space.
        if not any(g["nodes"][n].get("transit") for n in (a, z)):
            continue
        if g["nodes"][a]["group"] != g["nodes"][z]["group"]:
            continue
        soft.append(
            dict(
                id="prior/" + label,
                a=a,
                b=z,
                type="door",
                roles=MODES["patient"],
                level="prefer",
                source=b["prediction"].get("model", "Frequency"),
                basis=f"候选 {score}",
            )
        )
        used[a] += 1
        used[z] += 1
    g["relations"] += soft
    if "commission09" in p:
        from .care09 import service_edges
        service_edges(g, p)
    g = checked_graph(b, g, sizes)
    names = defaultdict(list)
    for pod in pods:
        members = pod["rooms"].split()
        for room in members if "coordination" in intent else members[:1]:
            service = p["rooms"][room]["service"]
            if pod["id"] not in names[service]:
                names[service].append(pod["id"])
    if structured:
        for pair in given["near"]:
            ambiguous = {s: names[s] for s in pair if len(names[s]) != 1}
            if ambiguous:
                raise ToolError(
                    "near", f"near 无唯一接面组团 {ambiguous}，请核实服务范围或按本版候选评议具体端点",
                    affected_entities=list(ambiguous), retry_unchanged=False,
                )
    catchments = {k: [v] for k, v in gates.items()}
    for k, routes in access.items():
        owner = g["nodes"][k]["group"]
        for v, mode in routes:
            key = {"patient": "main", "supply": "logistics", "disposal": "waste", "work": "staff"}.get(mode)
            if key and owner not in catchments[key]:
                catchments[key].append(owner)
    c = dict(
        version="building/1",
        pitch=given["pitch"],
        outline=given["outline"],
        axis=0,
        orientation={},
        hierarchy=ranks,
        min_length={},
        clear_span=[],
        alternatives=[],
        catchments=catchments,
        near=[[names[a][0], names[z][0]] for a, z in given["near"] if names[a][0] != names[z][0]],
    )
    if joint:
        from layout_engine.site import approach_face

        c["frontage"] = dict(
            main=gates["main"], face=approach_face(p, "main"), choice=intent["coordination"]["entrance"]
        )
    return dict(
        graph=g,
        sizes=sizes,
        concept=c,
        internal=sorted(staff),
        access=access,
        pods=pods,
        soft=soft,
        variant=variant,
    )
