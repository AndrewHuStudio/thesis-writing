"""Provisional, local inputs for the counted single-storey commission studies.

Read the commission only. Named stations, access and grouping are reviewable
hypotheses for comparison, without changing the source or publishing a brief.
"""
from collections import defaultdict
from pathlib import Path
import re

from app.commission import parse
from infrastructure.data import decode
from services.documents.requirements import bind, clauses
from services.geometry.inputs import require
from services.documents.spatial_program import derive, observation_allocations
from .balance import audit
from .scale_study import dimension_proposal


# Scope is deliberately narrower than the set of spaces open to a patient.
# A waiting area, clinical hall or service counter is not a through route by default.
CARRIER = re.compile(r"通道$|走廊$|过道$|入口厅$|门厅$|前厅$|门诊大厅(?:延伸区)?$|门诊公共区$")
STAFF = re.compile(r"医护|洁净|护士|控制|更衣|配液|储藏|消毒|办公|会议|行政|员工|院长|主任|"
                   r"设备|机房|强电|弱电|后勤|洁具|垃圾|污物|污洗|被服|库房|二级库|无菌库|"
                   r"洗衣|资料|示教|阅片|值班|存放|预留功能|生活区")
WAITING = re.compile(r"等候|候诊|等待")
SERVICE = re.compile(r"诊室$|诊疗室$|咨询室$|诊疗隔间$|门诊$|治疗室$|雾化室$|输液室$|"
                     r"检查室$|注射室$|扫描室$|检验室$|导管室$|肌注皮试室$")
# A functional family is an association hypothesis, never a fixed room sequence.
FAMILIES = (
    ("影像检查", r"影像|放射|扫描|骨密度|磁共振|检查|钼靶|导管|检验"),
    ("康复", r"日间照护|康复"),
    ("药事", r"药房|发药|取药"),
    ("诊疗", r"诊室|诊疗|观察|留观|护士|操作|处置|治疗|咨询|输液|抢救"),
    ("管理", r"办公|院长|行政|员工|会议|主任"),
    ("后勤", r"设备|机房|污物|垃圾|库房|洗衣|资料室"),
)


def _family(name):
    return next((group for group, pattern in FAMILIES if re.search(pattern, name)), "公共服务")


def _department(name, pools):
    # Match a specialty label or its explicit service prefix before shared uses.
    matches = [p for p in pools if name.startswith(p) or
               (p.endswith(("检查", "治疗", "门诊")) and len(p) > 2 and name.startswith(p[:-2]))]
    if matches:
        return max(matches, key=len)
    if "综合诊疗" in pools and _family(name) == "诊疗":
        return "综合诊疗"
    if len(pools) == 1 and _family(name) == "诊疗":
        return next(iter(pools))
    return _family(name)


def _schedule(contract, parts):
    loads = {}
    for rule in contract["hard"]:
        if rule["kind"] == "load":
            row = loads.setdefault(rule["name"], dict(department=rule["name"], source=parts[rule["source"]]))
            row.update(rule["targets"])
    require(loads and not any(contract["unprovided"].values()), "study_load")
    rooms = []
    for rule in contract["hard"]:
        if rule["kind"] != "function":
            continue
        require(rule.get("count") and not rule["minimum"], "study_exact_count")
        name = rule["name"]
        for i in range(rule["count"]):
            label = name if rule["count"] == 1 else f"{name} {i+1}"
            access = ["staff"] if STAFF.search(name) else ["patient", "staff"]
            if "洁净" in name:
                access.append("clean")
            dept = rule.get("department") or _department(name, loads)
            rooms.append(dict(id=str(len(rooms) + 1), name=label, function=name, access=access,
                              group=_family(name), department=dept,
                              positions=int(dept in loads and "patient" in access and bool(SERVICE.search(name)))))
    facts = contract["spatial"]
    require(rooms and all(len(rooms) == c["total"] for c in facts.get("indoor_counts", [])), "indoor_count")
    for rule in observation_allocations(facts, rooms):
        indices = [i for i in rule["room_indices"] if re.search("观察|留观", rooms[i]["function"])]
        require(indices, "observation_service")
        for step, index in enumerate(indices):
            rooms[index]["observation_places"] = (rule["count"] + len(indices) - 1 - step) // len(indices)
    return rooms, dict(source=parts[0], departments=list(loads.values()))


def _arrivals(site, parts, rooms):
    """Match named arrival services, never a particular ID, coordinate or example."""
    free = {room["id"]: room for room in rooms}
    result = []
    for entry in site["entrances"]:
        eid, role = entry["id"], entry["role"]
        descriptions = [m[1] for text in parts if (m := re.search(re.escape(eid) + r"为(.+?)接驳", text))]
        require(len(descriptions) == 1, "study_arrival_description")
        service = re.sub(r"主入口|次入口|患者|到达|外运|入口[一二三四五六七八九十\d]*$", "", descriptions[0])
        if service.endswith("门诊") and len(service) > 2:
            service = service[:-2]
        if role == "dirty":
            uses = [room for room in free.values() if "dirty" in room["access"]
                    and re.search("污物|垃圾|污洗", room["function"])]
        else:
            actor = "patient" if role == "exit" else role
            uses = [room for room in free.values() if actor in room["access"]
                    and re.search("入口|门厅|前厅|门斗|大厅$|通道$|走廊$|缓冲区$|候诊区$", room["function"])
                    and not re.search("抢救|输液", room["function"])]
            if role == "exit" or "次入口" in descriptions[0]:
                uses = [room for room in uses if "门斗" in room["function"]]
            elif service == "公共":
                uses = [room for room in uses if re.search("公共|接待候诊|^入口厅$", room["function"])]
            else:
                uses = [room for room in uses if room["function"].startswith(service)]
        require(uses, f"study_arrival.{eid}")
        room = min(uses, key=lambda r: (not re.search("入口|门厅|门斗|前厅|大厅$|缓冲区$|候诊区$",
                                                    r["function"]), len(r["function"])))
        free.pop(room["id"])
        actors = [role] if role in ("staff", "dirty") else ["patient", "staff"]
        result.append(dict(id=eid, room=room["id"], actors=actors))
    return result


def _routes(contract, rooms, parts):
    functions = defaultdict(list)
    for room in rooms:
        functions[room["function"]].append(room)
    trips, used = [], defaultdict(int)
    served = {}
    for rule in contract["hard"]:
        if rule["kind"] != "route":
            continue
        stops = []
        for name in rule["stops"]:
            require(functions[name], "journey_station")
            item = functions[name][used[name] % len(functions[name])]
            if WAITING.search(name):
                used[name] += 1
            if rule["actor"] not in item["access"]:
                require(rule["actor"] not in ("staff", "patient"), "station_access")
                item["access"].append(rule["actor"])
            stops.append(item["id"])
        trips.append(dict(id=f"J{len(trips)+1}", actor=rule["actor"], stops=stops))
        if rule["actor"] == "patient":
            for key, name, target in zip(stops, rule["stops"], rule["stops"][1:]):
                if WAITING.search(name):
                    served.setdefault(key, []).extend(r["id"] for r in functions[target])
    for rule in contract["spatial"].get("waiting", []):
        zones = functions[rule["function"]]
        require(len(zones) == rule["count"], "waiting_count")
        free = [room for room in zones if room["id"] not in served]
        # Only assign additional services named in the same waiting clause.
        if free:
            names = [name for name in functions if name.endswith(("咨询室", "诊室")) and not any(
                         r["id"] in ids for ids in served.values() for r in functions[name])
                     and name.removesuffix("室") in parts[rule["source"]]]
            require(len(names) == len(free), "waiting_scope")
            for name, room in zip(names, free):
                served[room["id"]] = [r["id"] for r in functions[name]]
    return trips, [dict(room=k, serves=list(dict.fromkeys(v))) for k, v in served.items()]


def _journey_rules(rooms, trips, entries, parts):
    names = {r["id"]: r["function"] for r in rooms}
    arrival = {e["room"]: e for e in entries}
    avoid_waiting = any("日间照护" in p and "不必穿过" in p and "候诊" in p for p in parts)
    separate = any("分开" in p and "发热" in p and "路径" in p for p in parts)
    for trip in trips:
        first = trip["stops"][0]
        actor = trip["actor"]
        plan = dict(journey=trip["id"])
        if first in arrival and actor in arrival[first]["actors"]:
            plan["entrance"] = arrival[first]["id"]
        restrictions = []
        if actor in ("staff", "dirty") or (avoid_waiting and "日间照护" in names[first]):
            restrictions.append(WAITING)
        if actor == "dirty":
            restrictions.append(re.compile("取药|药房|发药"))
        if separate and actor == "patient":
            # Keep the named patient arrivals distinct. This does not certify isolation.
            others = [use for use in ("发热", "儿科", "急诊") if not names[first].startswith(use)]
            restrictions.append(re.compile("^(" + "|".join(others) + ")"))
        avoid = [rid for rid, name in names.items() if rid not in trip["stops"]
                 and any(pattern.search(name) for pattern in restrictions)]
        if avoid:
            plan["avoid"] = avoid
        if len(plan) > 1:
            yield plan


def prepare(path):
    """Return arguments for a fresh offline allocation with no inferred hard doors."""
    project = parse(decode(Path(path).read_bytes()))
    contract = bind(project, 1)
    require(not contract["unresolved"] and not contract.get("conflicts") and "spatial" in contract,
            "study_requirements")
    parts = clauses(project["commission"])
    rooms, basis = _schedule(contract, parts)
    trips, waiting = _routes(contract, rooms, parts)
    site = project["layout_site"]
    entries = _arrivals(site, parts, rooms)
    connectors, dimensions = [], {}
    for row in rooms:
        carries = bool(CARRIER.search(row["function"]))
        if carries:
            connectors.append(row["id"])
        proposal = dimension_proposal(row, carries)
        row["min_area"], row["max_area"] = proposal["area_band"]
        row["min_side"] = proposal["min_side"]
        dimensions[row["id"]] = proposal["goal_mm"]
    program = derive(contract, basis, rooms)
    floor = program["floor"]
    require(all(r["count"] == floor["observation_places"] for r in floor["observation_targets"]),
            "observation_count")
    require(len(floor["gross_targets"]) == 1, "study_floor_area")
    target = floor["gross_targets"][0]
    outside = program["outdoor"]["area_references"]
    require(len(outside) == 1, "study_outdoor_area")
    report = dict(audit(basis, rooms), requirements=contract, spatial_program=program)
    brief = dict(rooms=rooms, basis=basis, journeys=trips, project_version=1, audit=report,
                 assumptions=["按功能试算面积、短边、科室分组和通行范围，均待专业复核。",
                              "同名站点取代表房间，同名候诊按行程依次配对，服务范围为设计假设。",
                              "按接驳名称匹配到达房间。接诊类房间暂计一工位，未核用途不计入。"])
    org = dict(links=[], entrances=entries, project_version=1)
    rules = list(_journey_rules(rooms, trips, entries, parts))
    if rules:
        org["journey_routes"] = rules
    if waiting:
        org["waiting_services"] = waiting
    return dict(site=site, brief=brief, organization=org, connectors=connectors, dimensions=dimensions,
                target_m2=(target["lower"] + target["upper"]) / 2, outdoor_goal_m2=outside[0]["area_m2"])
