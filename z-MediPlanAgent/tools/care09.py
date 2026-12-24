"""Instance-level care relationships for variable room registers."""

from collections import defaultdict
from core.tools import ToolError


def index(p):
    ids = defaultdict(list)
    for key, r in p["rooms"].items():
        ids[r["activity"]].append(key)
    return ids


def interfaces(p):
    ids = index(p)
    pairs = []
    for a, b, kind, basis in [
        ("CT机房", "CT控制", "operation", "一机一控操作面，防护与净空另验"),
        ("DR机房", "摄片控制", "operation", "一机一控操作面"),
        ("护士站", "观察", "observe", "护理观察，视线需另验"),
        ("护士站", "输液", "observe", "共享照护"),
        ("护士站", "配液", "near", "工作联系"),
        ("取药等候", "取药", "window", "患者经窗口"),
        ("取药", "调剂", "transfer", "药品交接"),
        ("调剂", "药库", "stock", "药品补给"),
        ("污洗", "污物暂存", "waste", "受控收运"),
        ("污物专梯", "污洗", "waste", "专用转运"),
    ]:
        if ids[a] and ids[b]:
            for j in range(max(len(ids[a]), len(ids[b]))):
                pairs.append(
                    dict(a=ids[a][j % len(ids[a])], b=ids[b][j % len(ids[b])], kind=kind, basis=basis)
                )
    return pairs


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

    def node(stem, title):
        name = "_" + stem
        hubs.append(dict(id=name, group=ports[stem], name=title, minimum=12, maximum=100, short=2.4))
        return name

    def connect(key, via, mode, source):
        access.setdefault(key, []).append((via, mode))
        link(via, key, mode, source)

    def hall(key):
        return i["assignments"][rooms[key]["service"]]

    def suite(stem, ids, title):
        if not ids:
            return
        unit(stem, ids)
        wait = next((k for k in ids if rooms[k]["kind"] == "hall"), None)
        if wait and i["building"]["waiting"] == "distribute":
            inner = wait
            waiting.add(wait)
            connect(wait, hall(wait), "patient", "候诊允许分配")
        else:
            inner = node(stem, title)
            link(hall(ids[0]), inner, "patient", "组团候诊与操作分配")
        for k in ids:
            if k == inner:
                continue
            connect(k, inner, "work" if k in staff else "patient", "操作与诊疗权限")

    # Pair by actual modality and index, never by a historical room code.
    machines = []
    for a, z in [("CT机房", "CT控制"), ("DR机房", "摄片控制")]:
        machines.extend(list(pair) for pair in zip(keys[a], keys[z]))
    for j in range(0, len(machines), 2):
        suite("scan" + str(j), keys["影像候诊"][:1] * (j == 0) + sum(machines[j : j + 2], []), "影像分配")
    nurses = keys["护士站"]
    if nurses:
        suite("care", nurses + keys["观察"] + keys["输液"] + keys["配液"], "护理分配")
    if keys["取药"]:
        work = keys["取药"] + keys["调剂"] + keys["药库"]
        front = keys["取药等候"]
        unit("dispense", front + work)
        prep = node("dispense", "药事工作廊")
        link(gates["logistics"], prep, "supply", "补给到药事后场")
        # Only the designated patient side of the counter may route to its window.
        waiting.update(front)
        for k in front:
            connect(k, hall(k), "patient", "患者候药")
        for j, k in enumerate(keys["取药"]):
            connect(k, front[j % len(front)], "window", "仅服务窗")
        for k in work:
            connect(k, prep, "supply" if "logistics" in duties[k] else "work", "药事内侧")
    dirty = keys["污洗"] + keys["污物暂存"] + keys["污物专梯"]
    if len(dirty) > 1:
        unit("dirty", dirty)
        dock = node("dirty", "污物交接")
        link(gates["waste"], dock, "disposal", "专用收运")
        for k in dirty:
            connect(k, dock, "disposal", "收运与暂存")
    for pair in interfaces(p):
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
