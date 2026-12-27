"""Optional Topology decisions for staff access within a clinical service."""
from copy import deepcopy
from dataclasses import replace

from core.tools import SHORT_TEXT, ToolError, object_schema
from layout_engine.clinical_routes import clinical_witness
from .group_brief import NAME, seq

ROUTE = object_schema(waiting=NAME, office=NAME, clinics=seq(NAME, 1, 1024),
                      level={"enum":["must", "prefer"]}, mode={"enum":["shared", "independent"]},
                      basis=SHORT_TEXT)


def with_routes(tool):
    """Optional for old clients and projects with no commissioned office/clinic pairing."""
    schema = deepcopy(tool.parameters)
    schema["properties"]["clinical_routes"] = seq(ROUTE) | dict(
        description="按本科房号指定候诊、受控办公及其服务诊室。shared 共用候诊后的诊疗段，independent 独立工作门。"
                    "写明依据。must 是本版选定接入，prefer 只复核建议，不增加门。")
    return replace(tool, parameters=schema)


def bind_routes(intent, args, brief):
    rooms = brief["problem"]["rooms"]
    classified = brief.get("clinical", {}).get("rooms", rooms)
    seen = set()
    for row in args.get("clinical_routes", []):
        office, wait, clinics = row["office"], row["waiting"], row["clinics"]
        ids = [office, wait, *clinics]
        if (not clinics or len(set(ids)) != len(ids) or not set(ids) <= rooms.keys()
                or seen.intersection(clinics) or len({rooms[k]["service"] for k in ids}) != 1
                or classified[office]["kind"] not in ("staff_support", "office")
                or classified[wait]["kind"] != "hall"
                or any(classified[k]["kind"] != "consultation" for k in clinics)
                or row["mode"] not in ("shared","independent") or row["level"] not in ("must","prefer")
                or not row["basis"].strip()):
            raise ToolError("clinical_route", f"核实同科候诊、办公、诊室及唯一服务范围 {ids}",
                            affected_entities=ids, retry_unchanged=False)
        seen.update(clinics)
        intent.setdefault("clinical_routes", []).append(deepcopy(row))


def apply_routes(intent, graph, sizes, access, internal):
    """Compile within the existing traffic IR, before any pose generation or ranking."""
    edges, nodes = graph["relations"], graph["nodes"]

    def failure(ids, reason):
        raise ToolError("clinical_route", f"Topology 请修订本科医护接入 {ids}，{reason}",
                        affected_entities=ids, retry_unchanged=False)

    def door(a, b, row, users):
        for e in edges:
            if e["type"] in {"door","open","window"} and {e["a"], e["b"]} == {a,b} and e["level"] == "must":
                if e["type"] != "window" and set(e["roles"]) == set(users):
                    return
                failure([a,b], "既有开口权限不符")
        edges.append(dict(id=f"clinical/door/{a}/{b}", a=a, b=b, type="door", roles=users,
                          level="must", basis=row["basis"], source="topology"))

    decisions = []
    for row in intent.get("clinical_routes", []):
        office, wait = row["office"], row["waiting"]
        if office not in internal or nodes[wait]["kind"] != "waiting":
            failure([office,wait], "办公必须受控，候诊必须对应实际候诊节点")
        # Reuse an existing department work aisle, never the public trunk or a supply aisle.
        aisle = next((e["a"] for e in edges if e["b"] == office and e["level"] == "must"
                      and e["type"] == "door" and e["roles"] == ["staff"]
                      and nodes[e["a"]]["kind"] == "traffic"
                      and nodes[e["a"]]["group"] == nodes[office]["group"]), None)
        for k in row["clinics"]:
            if k in internal:
                failure([k], "诊室不可替代内部工作间")
            relation = dict(id=f"clinical/route/{k}", a=office, b=k, type="reachable", roles=["staff"],
                            level=row["level"], basis=row["basis"], source="topology",
                            clinical_route=dict(waiting=wait, mode=row["mode"]))
            decisions.append(relation)
            if row["level"] == "prefer" or "passages" in intent:
                continue
            if row["mode"] == "independent":
                door(aisle or office, k, row, ["staff"])
                continue
            front = [e for e in edges if e["type"] in {"open","door"} and e["level"] == "must"
                     and e["b"] == k and "patient" in e["roles"]]
            if len(front) != 1:
                failure([wait,k], "需明确唯一的本科分配段")
            edge = front[0]
            hub = edge["a"]
            if hub == wait:
                hub = "_consult_" + wait
                if hub not in nodes:
                    nodes[hub] = dict(name=nodes[wait]["name"]+"后诊疗通道", kind="traffic",
                                      transit=True, group=nodes[k]["group"])
                    # Same local traffic allowance as the existing clinical distributors.
                    sizes[hub] = dict(area=12, cap=100, short=2.4, aspect=20)
                    door(wait, hub, row, ["patient","staff"])
                elif not any(e["a"] == wait and e["b"] == hub and e["id"].startswith("clinical/door/")
                             for e in edges):
                    failure([hub], "分配段编号冲突")
                edge.update(a=hub, basis=row["basis"])
                if isinstance(access[k], list):
                    access[k] = [(hub if a == wait and m == "patient" else a, m) for a,m in access[k]]
                else:
                    access[k] = hub
            door(aisle or office, hub, row, ["staff"])
    edges.extend(decisions)
    for e in decisions:
        if e["level"] == "must" and not clinical_witness(graph, e):
            failure([e["a"], e["clinical_route"]["waiting"], e["b"]], "医护入口、工作门或候诊后分配不成立")
