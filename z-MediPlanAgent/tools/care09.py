"""Instance-level care relationships for variable room registers."""

from core.tools import ToolError
from layout_engine.clinical09 import index, interfaces


def assemble(i, b, groups, staff, duties, link, hubs, allocation, waiting, access):
    p = b["problem"]
    keys = index(p)
    rooms = p["rooms"]
    policy = i["coordination"]
    gates = i["gates"]
    ports = {}

    def unit(stem, ids):
        if not ids or any(k in access for k in ids):
            raise ToolError("allocation", str(ids))
        allocation[stem] = ids
        ports[stem] = "_" + stem + "_0"

    def connect(key, via, mode, source):
        access.setdefault(key, []).append((via, mode))
        link(via, key, mode, source)

    def hall(key):
        return i["assignments"][rooms[key]["service"]]

    def suite(stem, ids, title):
        unit(stem, ids)
        waits = [k for k in ids if rooms[k]["kind"] == "hall"]
        if waits and i["building"]["waiting"] == "distribute":
            if len(waits) != 1:
                raise ToolError("waiting", f"{title}无唯一候诊接入 {waits}，请明确分工或选 quiet",
                                affected_entities=waits, retry_unchanged=False)
            (inner,) = waits
            waiting.add(inner)
            connect(inner, hall(inner), "patient", "候诊允许分配")
        else:
            inner = None
        for k in ids:
            if k == inner:
                continue
            if k in staff and (policy["work"] == "rear" or rooms[k]["service"] not in i["assignments"]):
                via = gates["staff"]
            else:
                via = inner or hall(k)
            connect(k, via, "work" if k in staff else "patient", "操作与诊疗权限")

    pairs = interfaces(p)
    machines = [(e["a"], e["b"]) for e in pairs if e["kind"] == "operation"]
    if machines and keys["影像候诊"] and i["building"]["waiting"] == "distribute":
        suite("scan", keys["影像候诊"] + [k for pair in machines for k in pair], "影像分配")
    else:
        for machine, control in machines:
            suite("scan" + machine, [machine, control], "影像操作")
    nurses = keys["护士站"]
    if nurses:
        suite("care", nurses + keys["观察"] + keys["输液"] + keys["配液"], "护理分配")
    if keys["取药"]:
        work = keys["取药"] + keys["调剂"] + keys["药库"]
        front = keys["取药等候"]
        unit("dispense", front + work)
        # Only the designated patient side of the counter may route to its window.
        waiting.update(front)
        for k in front:
            connect(k, hall(k), "patient", "患者候药")
        for pair in pairs:
            if pair["kind"] == "window":
                connect(pair["b"], pair["a"], "window", "仅服务窗")
        # Local work shares the unit's existing controlled frontage, never its supply permission.
        supply = {k for k in work if "logistics" in duties[k]}
        work_front = gates["logistics"] if supply and policy["work"] == "local" else gates["staff"]
        for k in work:
            if k in supply:
                connect(k, gates["logistics"], "supply", "药事补给")
            else:
                connect(k, work_front, "work", "药事内侧")
    dirty = keys["污洗"] + keys["污物暂存"] + keys["污物专梯"]
    if dirty:
        unit("dirty", dirty)
        for k in dirty:
            connect(k, gates["waste"], "disposal", "收运与暂存")
    for pair in pairs:
        a, z, t = pair["a"], pair["b"], pair["kind"]
        if (
            t == "operation"
            or t == "transfer"
            and policy["pharmacy"] == "handover"
            or t == "observe"
            and rooms[z]["activity"] == policy["observe"]
        ):
            link(a, z, "wall", pair["basis"] + "，共墙不授予通行权")
    if policy["work"] == "local":
        for k, r in rooms.items():
            if (
                k in staff
                and k not in access
                and not duties[k]
                and r["activity"].endswith("工作")
                and r["service"] in i["assignments"]
            ):
                connect(k, hall(k), "work", "科内工作")
                allocation["localwork" + k].append(k)
    return ports


def service_edges(g, p):
    # Ordinary workflow means a path. Strict serves is explicitly reserved for local service.
    nodes = g["nodes"]
    rooms = p["rooms"]
    for k, r in rooms.items():
        if r["kind"] != "hall":
            continue
        for z, t in rooms.items():
            if r["service"] != t["service"] or t["kind"] not in (
                "consultation",
                "examination",
                "imaging",
                "treatment",
            ):
                continue
            g["relations"].append(
                dict(
                    id="service/" + k + "/" + z,
                    a=k,
                    b=z,
                    type="reachable",
                    level="must",
                    source="programme",
                    roles=["patient"],
                    basis="同组候诊可达，非穿行承诺",
                )
            )
