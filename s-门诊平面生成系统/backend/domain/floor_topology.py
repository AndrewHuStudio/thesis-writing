"""Bind the confirmed floor schedule and check only supported topology requirements."""

from collections import defaultdict

from domain.inputs import DesignError
from domain.functional_zones import imported_zone
from domain.topology_graph import connection, finding, find_path


CIRCULATION = {"public_corridor", "staff_corridor", "stretcher_corridor", "elevator", "stairs"}
MODES = {"patient", "staff", "stretcher", "clean_supply", "used_supply"}
EDGE_TYPES = {"access", "near", "transfer_window", "staff_door", "service_frontage"}


def floor_nodes(packet):
    nodes = []
    for row in packet["spaces"]:
        for index in range(1, row["count"] + 1):
            nodes.append(dict(row, id=f"{row['id']}.{index}", space_id=row["id"],
                              kind="room", instance=index, functional_zone=imported_zone(row)))
    for entry in packet["site"]["entries"]:
        nodes.append(dict(id=entry["id"], kind="site_entry", name=entry["name"], source=entry["ref"]))
    if len({node["id"] for node in nodes}) != len(nodes):
        raise DesignError("交接包中的空间或入口编号重复。")
    return nodes


def known_edges(packet, nodes):
    """Carry explicitly required one-to-one relations into an uncompleted draft."""
    instances = defaultdict(list)
    for node in nodes:
        if "space_id" in node:
            instances[node["space_id"]].append(node["id"])
    edges = {}
    for rule in packet["relations"]:
        for item in rule.get("items", ()):
            kind = item["kind"]
            if item["strength"] != "required" or kind not in {"transfer_window", "staff_door"}:
                continue
            groups = [instances[ref] for ref in item["targets"]]
            if len(groups) == 2 and all(len(group) == 1 for group in groups) and groups[0] != groups[1]:
                edge = connection(groups[0][0], groups[1][0], kind, rule["source"],
                                  modes=["staff"] if kind == "staff_door" else [])
                edges[(*edge["pair"], kind)] = edge
    return list(edges.values())


def draft_edges(raw, nodes, departments):
    """Allow AI to add circulation spaces and typed relations between known node IDs."""
    extra, edges = [], []
    current_ids = {node["id"] for node in nodes}
    corridor_names = set()
    for row in raw["circulation"]:
        if not isinstance(row, list) or len(row) != 4 or any(not isinstance(x, str) for x in row):
            raise DesignError("模型返回了格式不正确的交通空间。")
        node_id, name, kind, department = row
        named = (department, name.strip())
        if (not node_id.startswith("@") or not 2 <= len(node_id) <= 32 or node_id in current_ids
                or kind not in CIRCULATION or not name.strip() or len(name) > 60 or named in corridor_names
                or department and department not in departments):
            raise DesignError("模型返回了重复的交通空间或未知的空间类型。")
        current_ids.add(node_id)
        corridor_names.add(named)
        extra.append(dict(id=node_id, name=name.strip(), kind=kind, department=department, source="AI 拓扑建议"))
    pairs = set()
    node_kinds = {node["id"]: node["kind"] for node in [*nodes, *extra]}
    for row in raw["edges"]:
        if (not isinstance(row, list) or len(row) != 4 or any(not isinstance(x, str) for x in row[:3])
                or not isinstance(row[3], list) or any(not isinstance(mode, str) for mode in row[3])):
            raise DesignError("模型返回了格式不正确的连接关系。")
        left, right, kind, modes = row
        if (left not in current_ids or right not in current_ids or left == right or kind not in EDGE_TYPES
                or not set(modes) <= MODES or (kind in {"access", "staff_door"}) != bool(modes)
                or (kind == "staff_door" and modes != ["staff"])
                or ("patient" in modes and any(node_kinds[endpoint] == "staff_corridor"
                                              for endpoint in (left, right)))):
            raise DesignError("模型关系使用了未知空间、关系类型或冲突的通行权限。")
        edge = connection(left, right, kind, "AI 拓扑建议", modes=sorted(set(modes)))
        key = (*edge["pair"], kind)
        if key in pairs:
            raise DesignError("模型返回了重复的连接关系。")
        pairs.add(key)
        edges.append(edge)
    return extra, edges


def floor_checks(packet, nodes, edges, designed):
    by_space = defaultdict(list)
    kinds = {node["id"]: node["kind"] for node in nodes}
    for node in nodes:
        if "space_id" in node:
            by_space[node["space_id"]].append(node["id"])
    out = [finding("已确认空间的数量与面积随节点继承", "passed", packet["source"]["name"])]
    unresolved = "failed" if designed else "pending"
    for rule in packet["relations"]:
        for item in rule.get("items", ()):
            mode = None
            kind = item["kind"]
            groups = [by_space[target] for target in item["targets"]]
            basis = rule["source"] + " · " + item["evidence"]
            label = rule["subject"] + " · " + {
                "staff_door": "医护工作门", "public_access": "公共通行", "transfer_window": "交接窗口",
                "staff_route": "医护流线", "stretcher_route": "推床流线", "route_exclusion": "流线避让",
                "near": "邻近", "separate_patient_access": "独立患者入口",
                "vertical_transfer": "垂直转运", "service_frontage": "服务面"
            }.get(kind, kind)
            if item.get("strength") != "required":
                out.append(finding(label, "pending", basis))
            elif kind == "public_access" and groups and all(groups):
                public = set()
                for edge in edges:
                    left, right = edge["pair"]
                    if "patient" in edge.get("modes", ()):
                        if kinds[left] == "public_corridor":
                            public.add(right)
                        if kinds[right] == "public_corridor":
                            public.add(left)
                out.append(finding(label, "passed" if all(set(group) <= public for group in groups) else unresolved,
                                   basis))
            elif (kind in {"transfer_window", "staff_door"} and len(groups) == 2 and all(groups)
                  and (item["scope"] == "at_least_one_pair" or all(len(group) == 1 for group in groups))):
                pairs = {frozenset((a, b)) for a in groups[0] for b in groups[1]}
                match = next((edge for edge in edges if edge["kind"] == kind and frozenset(edge["pair"]) in pairs), None)
                record = finding(label, "passed" if match else unresolved, basis)
                if match:
                    record["pair"] = match["pair"]
                elif all(len(group) == 1 for group in groups):
                    record["pair"] = [group[0] for group in groups]
                out.append(record)
            elif kind in {"staff_route", "stretcher_route", "route_exclusion"} and len(groups) >= 2 and all(groups):
                mode = "staff" if kind == "staff_route" else "stretcher"
                path = next((path for a in groups[0] for b in groups[1]
                             if (path := find_path(edges, a, b, mode,
                                                   [n for group in groups[2:] for n in group]))), [])
                out.append(finding(label, "passed" if path else unresolved, basis, path))
            else:
                out.append(finding(label, "pending", basis))
            out[-1]["relation"] = kind
            out[-1]["targets"] = [node for group in groups for node in group]
            if mode:
                out[-1]["mode"] = mode
        if not rule.get("items"):
            out.append(finding(rule.get("subject", "空间关系"), "pending", rule.get("statement")))
    for clause in packet["standards"]:
        out.append(finding(clause.get("id", "规范条文"), "pending", clause.get("constraint")))
    out.extend(journey_checks(packet["route_tasks"], by_space, edges, designed))
    out.append(finding("门宽、净宽、几何落位与跨层连续性", "deferred", "平面生成后的几何检查"))
    return out


def candidate_routes(tasks, candidate):
    instances = defaultdict(list)
    for node in candidate["nodes"]:
        if node.get("space_id"):
            instances[node["space_id"]].append(node["id"])
    return list(journey_checks(tasks, instances, candidate["edges"], True))


def journey_checks(tasks, by_space, edges, designed):
    for task in tasks:
        basis = task.get("instructions")
        name = task.get("name", "场景流线")
        for path in task.get("paths", ()):
            label = path.get("name", name)
            mode = journey_mode(name + " " + label)
            results = [([], {})]
            incomplete = False
            starting_entries = []
            steps = path.get("steps", ())
            for index, step in enumerate(steps):
                candidates = list(step.get("site_entry_ids", ()))
                if candidates and not results[0][0]:
                    starting_entries = candidates
                for group in step.get("candidate_space_ids", ()):
                    candidates.extend(by_space[group])
                if step.get("activity") == "离院":
                    candidates.extend(starting_entries)
                if not candidates and not step.get("same_instance_as"):
                    incomplete = True
                    break
                needed = {later.get("same_instance_as") for later in steps[index + 1:]}
                results = bind_step(results, candidates, step, edges, mode, needed)
                if not results:
                    break
            if not results and designed:
                yield finding(label, "failed", basis) | {"mode": mode}
            elif results and results[0][0] and designed:
                yield finding(label, "pending" if incomplete else "passed", basis, results[0][0]) | {"mode": mode}
            else:
                yield finding(label, "pending", basis) | {"mode": mode}
        if not task.get("paths"):
            yield finding(name, "pending", basis) | {"mode": journey_mode(name)}


def journey_mode(label):
    if "医护" in label or "工作人员" in label:
        return "staff"
    if "推床" in label or "救护" in label:
        return "stretcher"
    if "回收" in label:
        return "used_supply"
    if "物资" in label:
        return "clean_supply"
    return "patient"


def bind_step(paths, candidates, step, edges, mode, needed):
    next_paths = {}
    for path, bound in paths:
        same = step.get("same_instance_as")
        destinations = [bound[same]] if same in bound else candidates
        for target in destinations:
            route = find_path(edges, path[-1], target, mode) if path else [target]
            if not route:
                continue
            updated = {k: v for k, v in bound.items() if k in needed}
            if step.get("stage_id") and step["stage_id"] in needed:
                updated[step["stage_id"]] = target
            next_paths.setdefault((target, tuple(sorted(updated.items()))), (path[:-1] + route, updated))
    return list(next_paths.values())
