"""Construct bounded alternative circulation networks and index their typed paths."""

from collections import defaultdict, deque
from statistics import mean, median

from domain.inputs import DesignError, pair_key
from domain.topology_graph import connection
from domain.topology_prediction import design_relations
from domain.topology_semantics import GROUP, group, role, room_modes


NETWORK_MODES = ("patient", "staff", "clean_supply", "used_supply", "stretcher")


def circulation_entries(site):
    if site.get("entry_policy") == "none":
        return []
    entries = site.get("entries") or [dict(id="@entry", name="入口待确认" if site.get("entries_pending")
                                             else "主入口" if site.get("entrance_suggested") is False else "假定到达点")]
    return [dict(e, kind="entry", source=e.get("source") or ("场地入口" if site.get("entries") or
                        site.get("entrance_suggested") is False else "初始入口假设"),
                 modes=e.get("modes") or (["staff", "clean_supply", "used_supply"] if "后勤" in e["name"]
                 else ["patient", "staff", "stretcher"] if "急诊" in e["name"] else ["patient", "staff"])) for e in entries]


def demand_weights(rooms):
    """Normalize occupants and floor area separately before combining the available signals."""
    sizes = {r["id"]: (r.get("capacity"), r.get("target_net_m2") or r.get("min_area_m2")) for r in rooms}
    maxima = [max(values, default=1) for values in ([v[i] for v in sizes.values() if v[i]] for i in (0, 1))]
    weights = {rid: mean(x/y for x, y in zip(values, maxima) if x) for rid, values in sizes.items() if any(values)}
    neutral = median(weights.values()) if weights else 1
    return {rid: weights.get(rid, neutral) for rid in sizes}


def room_relations(strategy, rooms, predictions, allowlist):
    by_room = {r["id"]: set(room_modes(r)) for r in rooms}
    for e in design_relations(predictions, strategy, allowlist):
        if e["kind"] == "access":
            a, b = e["pair"]
            e["modes"] = sorted(by_room[a] & by_room[b])
            if not e["modes"]:
                continue
        yield e


def circulation_groups(rooms, preferences):
    labels = {r["id"]: group(r) for r in rooms}
    functions = {r["id"]: GROUP.get(role(r)) for r in rooms}
    # A single department can still compare a public front and a clinical branch.
    if len(rooms) >= 3 and len(set(labels.values())) == 1 and len(set(functions.values()) - {None}) >= 2:
        for rid, function in functions.items():
            if function and function != labels[rid]:
                labels[rid] = f"{labels[rid]} · {function}"
    if "cluster_consultation" in preferences:
        for r in rooms:
            if role(r) == "consultation":
                labels[r["id"]] = "集中诊室"
    return labels


def build(strategy, rooms, site, predictions, preferences, allowlist=None, previous=None):
    if previous:
        ids = {r["id"] for r in rooms}
        circulation = [e for e in previous["edges"] if not set(e["pair"]) <= ids]
        edges = circulation + list(room_relations(strategy, rooms, predictions, allowlist))
        return dict(id=strategy, nodes=previous["nodes"], edges=sorted(edges, key=lambda e: (e["pair"], e["kind"])))
    entries = circulation_entries(site)
    nodes = {r["id"]: r for r in [*rooms, *entries]}
    if len(nodes) != len(rooms) + len(entries):
        raise DesignError("场地入口 ID 与空间 ID 冲突。")
    edges = []
    routes = {}

    def hub(key, name, modes):
        if key not in routes:
            if key in nodes:
                raise DesignError("入口或空间 ID 与交通节点 ID 冲突。")
            nodes[key] = dict(id=key, name=name, kind="public_corridor" if "patient" in modes else "service_corridor",
                              modes=list(modes), source=f"交通策略 · {strategy}")
            routes[key] = modes
        return key

    def link(a, b, modes):
        if modes:
            edges.append(connection(a, b, "access", f"交通策略 · {strategy}", modes=sorted(modes)))

    main = hub("@corridor", "公共走廊", NETWORK_MODES)
    grouped = defaultdict(list)
    planned = circulation_groups(rooms, preferences)
    for room in rooms:
        grouped[planned[room["id"]]].append(room)
    # Keep high-demand groups nearer the entrance of an axial network.
    demand = demand_weights(rooms)
    labels = sorted(grouped, key=lambda g: (-sum(demand[r["id"]] for r in grouped[g]), g))
    previous_hub = main
    split = strategy == "separated" or "separate_flows" in preferences
    independent = {rid for p in predictions if any(v["priority"] == "hard" and v["relation"] == "separate"
                   for v in p["evidence"]) for rid in p["pair"]}
    for label in labels:
        branch = main
        if strategy in ("grouped", "axial"):
            branch = hub("@group/" + label, label + "走廊", NETWORK_MODES)
            link(previous_hub if strategy == "axial" else main, branch, ["patient", "stretcher"] if split else NETWORK_MODES)
            previous_hub = branch
        for room in grouped[label]:
            modes = set(room_modes(room))
            public = modes & {"patient", "stretcher"} if split else modes
            room_branch = branch
            if room["id"] in independent and strategy in ("grouped", "axial") and public:
                room_branch = hub("@buffer/" + room["id"], room["name"] + "独立到达段", sorted(public))
                link(branch, room_branch, public)
            link(room["id"], room_branch, public)
            if split:
                for mode in sorted(modes - {"patient", "stretcher"}):
                    service = hub("@route/" + mode, {"staff": "医护通道", "clean_supply": "洁物通道",
                                                      "used_supply": "回收通道"}[mode], [mode])
                    link(room["id"], service, [mode])
    for entry in entries:
        for mode in entry["modes"]:
            key = "@route/" + mode
            if split and mode in ("staff", "clean_supply", "used_supply"):
                if key not in routes:
                    continue
            else:
                key = main
            # Merge permissions at the same entry-door pair.
            matching = next((e for e in edges if e["pair"] == list(pair_key(entry["id"], key))), None)
            if matching:
                matching["modes"] = sorted(set(matching["modes"]) | {mode})
            else:
                link(entry["id"], key, [mode])
    edges.extend(room_relations(strategy, rooms, predictions, allowlist))
    return dict(id=strategy, nodes=list(nodes.values()), edges=sorted(edges, key=lambda e: (e["pair"], e["kind"])))


class Network:
    def __init__(self, candidate):
        self.nodes = {r["id"]: r for r in candidate["nodes"]}
        self.kinds = defaultdict(set)
        self.neighbors = defaultdict(lambda: defaultdict(set))
        self.corridors = defaultdict(set)
        for e in candidate["edges"]:
            a, b = e["pair"]
            self.kinds[(a, b)].add(e["kind"])
            for m in e["modes"]:
                self.neighbors[m][a].add(b)
                self.neighbors[m][b].add(a)
                for x, y in ((a, b), (b, a)):
                    if self.nodes[y]["kind"].endswith("corridor"):
                        self.corridors[x].add(y)
        self.distances = {}

    def distances_from(self, start, mode, via=False):
        key = (start, mode, via)
        if key not in self.distances:
            lengths = {start: 0}
            q = deque([start])
            while q:
                node = q.popleft()
                for end in self.neighbors[mode][node]:
                    if end in lengths:
                        continue
                    lengths[end] = lengths[node] + 1
                    if not via or self.nodes[end]["kind"].endswith("corridor"):
                        q.append(end)
            self.distances[key] = lengths
        return self.distances[key]

    def satisfies(self, pair, kind):
        a, b = pair
        kinds = self.kinds[tuple(pair)]
        if kind == "direct":
            return "access" in kinds
        if kind == "forbid_direct":
            return "access" not in kinds
        if kind == "via_corridor":
            return "access" not in kinds and any(self.distances_from(a, m, True).get(b, 0) >= 2 for m in NETWORK_MODES)
        if kind == "separate":
            return (not kinds.intersection({"access", "adjacent", "near"}) and
                    not self.corridors[a].intersection(self.corridors[b]))
        if kind in ("adjacent", "near"):
            return bool(kinds.intersection({"adjacent", "access"} if kind == "adjacent" else {"near", "adjacent", "access"}))
        return False
