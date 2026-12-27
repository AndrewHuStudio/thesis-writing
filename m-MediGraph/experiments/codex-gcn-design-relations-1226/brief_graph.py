"""Research-only task graphs. Read two frozen briefs, never a layout or passage label."""
import argparse
import hashlib
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = HERE.parent / "codex-gcn-organization-1226"
OUT = HERE / "briefs"
CAMPUS = ROOT / "z-MediPlanAgent/experiments/campus"
TAX = HERE.parents[1] / "datasets/taxonomy.json"
DOC = ROOT / "b-任务书/片区综合医院建筑设计任务书.docx"
LARGE = CAMPUS / "inputs/L.json"
L_SHA = "aed974e0c6c6ca02eb3999b5b6cffdf49f95696cffec95d3a7a514a655309b2b"


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stamp(path):
    return dict(file=path.relative_to(ROOT).as_posix(), sha256=sha(path))


def read(path):
    return json.loads(path.read_bytes())


def docx_evidence():
    """Read original cells, verify the earlier transcription, retain clause addresses."""
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(DOC) as f:
        body = ET.fromstring(f.read("word/document.xml")).find(w + "body")

    def content(cell):
        return "".join(t.text or "" for t in cell.iter(w + "t"))

    tables = {i: {j: [content(c) for c in row.findall(w + "tc")]
                  for j, row in enumerate(t.findall(w + "tr"), 1)}
              for i, t in enumerate(body.findall(w + "tbl"), 1)}
    old = OLD / "brief-evidence.json"
    evidence, req = read(old), read(OLD / "brief.json")
    for file, key in ((DOC, "source"), (OLD / "brief.json", "input"), (TAX, "taxonomy")):
        require(sha(file) == evidence[key + "_sha256"], f"Digest mismatch {file.name}")
    groups = {k: d["name"] for k, d in evidence["departments"].items()}
    rows, room_ids, net = {}, {}, Counter()
    for table in range(5, 13):
        for row, cells in tables[table].items():
            if row == 1:
                continue
            for col in (0, 3):
                if not cells[col]:
                    continue
                key, name = cells[col].split(maxsplit=1)
                qty, area = map(int, cells[col+1:col+3])
                record = evidence["rows"][key]
                expected = dict(name=name, quantity=qty, net_m2_each=area,
                                docx_table=table, docx_row=row, docx_column=col+1)
                require(all(record[k] == v for k, v in expected.items()), key)
                require(key not in rows and key[0] in groups, key)
                rows[key] = f"T{table}R{row}C{col+1}"
                net[key[0]] += qty * area
                for index in range(1, qty + 1):
                    room_ids[f"brief:{key}:{index}"] = (key, key[0], name, record["derived_type"])
    require(len(rows) == 85 and len(room_ids) == len(req["spaces"]) == 116, "Schedule")
    require(set(rows) == set(evidence["rows"]) and sum(net.values()) == 2758, "Net area")
    for index in range(2, 10):
        code, _, area, _ = tables[4][index]
        group, dept = code.split(maxsplit=1)
        require(net[group] == int(area) and groups[group] == dept, group)
    require(set(room_ids) == {r["id"] for r in req["spaces"]}, "Missing or duplicate ID")
    for r in req["spaces"]:
        require(room_ids[r["id"]] == (r["room_id"], r["group_id"], r["name"],
                                      r["semantics"]["type"]), r["id"])
    refs = {f"P{i}": content(body[i]) for i in (0, 7, 20, 28, 38, 47, 60, 61, 62, 63)}
    for table, indices in ((3, (5, 6)), (4, range(2, 10)), (6, (5,)), (13, range(2, 7))):
        for j in indices:
            refs[f"T{table}R{j}"] = " | ".join(tables[table][j])
    origin = dict(**stamp(DOC), kind="teaching_commission", schedule_rows=len(rows),
                  refs=refs, source_coordinates="P 按 body 直属元素从 0 起。表行列从 1 起，含表头。",
                  verified_against=[stamp(old), stamp(OLD / "brief.json"), stamp(TAX)],
                  semantics="0.4.0 沿用先前任务书解释。用途、层级、分区不代表实测或院方核准。",
                  limitations="教学委托。未指定两候诊各自负责哪些诊室，也未指定工作门配对。")
    return req["spaces"], groups, rows, origin


def campus_evidence():
    envelope = read(LARGE)
    project = envelope["project"]
    packed = json.dumps(project, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    require(hashlib.sha256(packed.encode()).hexdigest() == envelope["sha256"] == L_SHA, "L digest")
    groups = {k: d["name"] for k, d in project["services"].items()}
    schedule = [dict(id=k, room_id=k, group_id=v["service"], name=re.sub(r"\d+$", "", v["name"]),
                     semantics=None) for k, v in project["rooms"].items()]
    trips = project["trips"]
    require((len(schedule), len(groups), len(trips)) == (290, 26, 25), "L inventory")
    require(all(r["group_id"] in groups for r in schedule), "L service")
    require(sum(v["area"] for v in project["rooms"].values()) == project["brief"]["room_net"],
            "L structured area")
    refs = {"sharing": project["brief"]["sharing"], "demand": project["demand"],
            "services": "project.rooms[*].service → project.services[*].name"}
    for trip in trips:
        refs[trip["id"]] = "project.trips[id=" + trip["id"] + "] " + trip["role"]
    origin = dict(**stamp(LARGE), kind="synthetic_frozen_sizing", project_sha256=L_SHA,
                  refs=refs, source="campus/sites.py commissions L 人工场景，campus/run.py freeze 策划输入。",
                  limitations="独立任务，非独立实建来源。brief.decision 提及 88 份案例且面积叙述与清单不一致。"
                              "不以面积、代表编号或任务频次区分实例。不读历史生成平面或任务库。")
    return schedule, groups, trips, origin


# Functional and user interpretations remain proposals. No default clinical user for unknown roles.
ROLE_RULES = (
    ("waiting", r"候诊|候检|候药|等候"),
    ("triage", r"分诊|分级|预检|筛查"),
    ("toilet", r"卫生间"),
    ("consultation", r"(?<!会)诊室"),
    ("staff", r"护士站|医护工作|工作室|工作$|值班|备勤|医护更衣|医护休息|医务办公|刷手"),
    ("controlled_work", r"CT控制|摄片控制|磁共振控制|急诊控制|控制室|阅片"),
    ("counter", r"发药窗口|^取药$|药事咨询"),
    ("preparation", r"调剂|配液|核方"),
    ("specimen", r"标本接收|标本暂存|生化检验|免疫检验|血液检验|常规检验"),
    ("resuscitation", r"抢救|复苏"),
    ("observation", r"留观|观察"),
    ("treatment", r"手术|治疗|处置|输液|雾化|换药|清创"),
    ("examination", r"采血|检查|CT机房|DR机房|急诊CT|超声|心电|肺功能|磁共振|体检|急诊摄片"),
    ("waste", r"污物|污洗|废物|使用后物品"),
    ("clean", r"清洁|无菌"),
    ("transfer", r"救护交接|患者转运|病区交接"),
    ("vertical", r"电梯|梯厅|客梯|楼梯|洁梯|污梯|医护梯|后勤梯"),
    ("reception", r"大厅|门厅|挂号|服务区|登记|入出院|接待|结算|导医"),
    ("support", r"母婴|哺乳|轮椅"),
    ("equipment", r"设备机房|设备间|供电|配电"),
    ("storage", r"库|冷藏"),
)


def classify(room, department, ref):
    label = room["name"]
    role = next((k for k, p in ROLE_RULES if re.search(p, label)), None)
    users = []
    if role in {"staff", "controlled_work", "preparation", "specimen"} or re.search("医护|员工", label):
        users = ["staff"]
    elif role in {"clean", "waste"} or re.search("后勤梯|污梯|洁梯", label):
        users = ["logistics"]
    elif role in {"consultation", "examination", "resuscitation", "triage", "transfer",
                  "waiting", "observation", "treatment", "counter"} or "患者" in label:
        users = ["patient"]
        if "儿科" in department:
            users += ["child", "escort"]
        if "推床" in label:
            users += ["stretcher"]
    elif role == "support" and re.search("母婴|哺乳", label):
        users = ["child", "escort"]
    return dict(**room, department=department, source=ref, role=role, service_users=users,
                role_status="proposal" if role else "unknown",
                users_status="proposal" if users else "unknown", department_status="brief")


def graph_base(rooms, groups, origin):
    return dict(schema="research.topology.design-relations.v1", source=origin, rooms=rooms,
                departments=groups, relations=[], paired_as_built=False,
                instructions=[
                    "候选集合按 demand 整组消费，禁止按笛卡尔积逐对强制。空 to_ids 见 to_group 或 to_external。",
                    "必需/互斥限定 action 描述的服务、路线或接口，不等于正负直连标签。建议须人工审查。",
                    "brief 表示文书或冻结任务明示，proposal 为解释。置信指来源明确度，非通行概率。",
                    "endpoint_status 为 proposal 时，端点仅用于索引服务或提供备选。不得逐室强制。",
                    "两份输入均未核验实建配对。未列关系未知。不得按编号、数组先后强配。",
                ])


def add(graph, relation, priority, action, src, dst, refs, count, unit, note, *, proposal=False, **rest):
    record = dict(id=f"R{len(graph['relations'])+1:03}", relation=relation, priority=priority,
                  action=action, from_ids=src, to_ids=dst, source=refs.split(),
                  status="proposal" if proposal else "brief", confidence="medium" if proposal else "high",
                  demand=dict(count=count, unit=unit), note=note, **rest)
    # The written requirement may be explicit even when the representative endpoints aren't.
    index_only = action in {"shared_service", "shared_staff_changing", "shared_diagnostics",
                            "bed_lift_service", "separate_infusion", "independent_handoffs",
                            "payment_then_dispensing", "bed_lift_transfer", "clean_supply", "used_goods_return"}
    record["endpoint_status"] = "proposal" if index_only or proposal else "brief"
    graph["relations"].append(record)


def membership(graph, teaching):
    for i, group in enumerate(graph["departments"], 2):
        ids = [r["id"] for r in graph["rooms"] if r["group_id"] == group]
        add(graph, "服务归属", "必需", "membership", ids, [], f"T4R{i}" if teaching else "services",
            len(ids), "members", "按任务清单归属，不规定物理相邻。", to_group=group)

def teaching_graph():
    schedule, groups, refs, origin = docx_evidence()
    rooms = [classify(r, groups[r["group_id"]], refs[r["room_id"]]) for r in schedule]
    g = graph_base(rooms, groups, origin)
    membership(g, True)

    def pick(keys):
        return [r["id"] for r in rooms if r["room_id"] in keys.split()]

    def link(kind, level, op, a, b, source, qty, unit, note, **kw):
        add(g, kind, level, op, pick(a), pick(b), source, qty, unit, note, **kw)

    clinics = "M01 M02 M03"
    link("同业务", "必需", "triage_scope", "M04", clinics, "T4R3", 2, "triage_points",
         "两处分诊服务内外全科。按业务范围核查。")
    link("同业务", "必需", "waiting_scope", "M05", clinics, "P28 T4R3 T13R3", 2, "waiting_scopes",
         "两处各服务相邻诊室组，覆盖全部十二间。每组成员待分配。", cover_all_targets=True)
    link("需要联系", "建议", "prefer_near", "M05", clinics, "T13R3", None, "assigned_distance",
         "仅比较已分配服务范围内的步行距离。")
    link("需要联系", "必需", "independent_entry", clinics, "", "T13R3", 12, "clinic_entries",
         "各诊室从公共交通空间独立进入。未给走廊实例。", to_external="public_circulation")
    link("需要联系", "必需", "staff_door_on_common_wall", "M08", "M06", "T13R2", 1,
         "minimum_pairs", "至少一组共墙且明确要求医护工作门，另设患者入口。四种配对均保留。",
         separate_patient_entry=True, controlled_for="staff")
    link("同业务", "建议", "staff_team", "M08", clinics, "T6R5 T4R3", None, "staff_scope",
         "两处工作室的团队编制与具体诊室归属待确认。", proposal=True)
    link("同业务", "必需", "pediatric_branches", "C02", "C03 C05", "P28 P61", 2,
         "branches", "儿科预检后区分常规和独立候诊。")
    for waiting, clinic in (("C03", "C01"), ("C05", "C04")):
        link("同业务", "建议", "pediatric_consult", waiting, clinic, "P61 T4R4", None,
             "waiting_scope", "依据支线和房间名称提议，隔离流程待院方确认。", proposal=True)
    link("限制", "互斥", "separate_intake", "E01", "E02", "T3R5 T4R5", 0,
         "merged_intakes", "步入与救护交接分设。")
    link("限制", "互斥", "separate_wait", "I06", "I12", "T4R6 P38", 0,
         "merged_waits", "门诊候检与推床等候各设到达位置。")
    link("需要联系", "必需", "stretcher_route", "E04", "I02", "T13R5 P62", 1,
         "continuous_routes", "抢救至 CT 连续推床，未指定直达门。", service_user="stretcher")
    link("限制", "互斥", "route_exclusion", "E04", "I02", "T13R5", 0,
         "crossings", "推床沿途不得穿越门诊候检。", avoid_ids=pick("I06"))
    link("需要联系", "必需", "specimen_window", "L02", "L03", "T13R4 P47", 1, "common_wall_windows",
         "共墙交接窗只供标本，送检人员另走工作通道。", pedestrian=False)
    link("需要联系", "必需", "staff_route", "L03", "", "T13R4 P47", None, "work_route",
         "送检人员使用工作通道。", to_external="controlled_work_route")
    link("需要联系", "必需", "dispensing_face", "D03", "D01", "T13R6 P47", 1,
         "service_faces", "门诊发药面朝候药区，窗口不通行。", pedestrian=False)
    link("需要联系", "必需", "night_service", "D04", "", "T13R6 P38", 1,
         "service_faces", "夜间服务急诊，普通门诊可闭诊。", to_group="E")
    link("可共享", "必需", "dispensing_supply", "D02", "D03 D04", "T4R8 T13R6", 2,
         "faces_supplied", "两个服务面共用调剂室。", cover_all_targets=True)
    for service in ("I", "L", "D"):
        link("可共享", "必需", "shared_service", clinics + " E03", "", "P20", 2,
             "client_groups", "普通门诊和急诊共享该部门，科室层级核查。诊室仅作归组索引。",
             to_group=service, client_groups=["M", "E"])
    link("限制", "互斥", "separate_handoffs", "S01", "S03", "T3R6 P63", 0,
         "merged_handoffs", "清洁接收与使用后物品交接分设，共用路段另审。")
    link("需要联系", "必需", "same_clinic_return", clinics, "L02", "P60", 1, "round_trip_scenario",
         "普通门诊首诊后采血，再回同一诊室复诊。记录往返距离和重复路段。",
         ordered_stops=["from", "to", "from"], same_instance=[[0, 2]], service_user="patient")
    link("需要联系", "必需", "payment_then_dispensing", "P02", "D03", "P60 T13R6", 1,
         "continuation", "复诊后缴费再取药。端点为办理服务索引，无窗口通行含义。",
         ordered_stops=["from", "to"], after=g["relations"][-1]["id"], service_user="patient")
    link("需要联系", "必需", "visitor_route", "P01", "", "P20", 1, "visitor_scenario",
         "探视者由公共大厅到住院电梯厅，避免穿过诊区。诊区范围和电梯厅实例待定。",
         service_user="visitor", to_external="inpatient_lift_lobby", avoid_scope="consultation_area")
    link("需要联系", "必需", "bed_lift_transfer", "I02", "", "T13R5 P62", 1,
         "transfer_scenario", "住院、手术转运须接入病床梯。夜间场景由 CT 转手术或重症监护，"
         "不要求所有转运均经 CT。", to_external="bed_capable_lift", service_user="stretcher",
         transfer_scope=["inpatient", "surgery"], night_destinations=["surgery", "intensive_care"])
    link("需要联系", "必需", "clean_supply", "S01", "", "P63 T3R6", 1, "supply_scenario",
         "从后勤院核查洁物至药房或诊区的路线。注明门位及共用路段管理方式。",
         origin_external="logistics_yard", to_external="pharmacy_or_consultation_area",
         ordered_stops=["from", "to"], document_shared_segments=True, service_user="clean_logistics")
    link("需要联系", "必需", "used_goods_return", "S03", "", "P63 T3R6", 1, "recovery_scenario",
         "由诊区回收至使用后物品交接点。注明门位及共用路段管理方式。",
         to_external="consultation_area", ordered_stops=["to", "from"],
         document_shared_segments=True, service_user="used_goods_logistics")
    return g


def campus_graph():
    schedule, groups, trips, origin = campus_evidence()
    rooms = [classify(r, groups[r["group_id"]], "project.rooms." + r["id"]) for r in schedule]
    g = graph_base(rooms, groups, origin)
    membership(g, False)
    by_key = {r["id"]: (r["group_id"], r["name"]) for r in rooms}
    alternatives = defaultdict(list)
    for key, group in by_key.items():
        alternatives[group].append(key)

    def choices(keys):
        return sorted({item for k in keys.split() for item in alternatives[by_key[k]]})

    def link(kind, level, op, a, b, qty, unit, note, **kw):
        add(g, kind, level, op, choices(a), choices(b), "sharing", qty, unit, note, **kw)

    link("可共享", "必需", "shared_registration", "A01", "A03 A04", 2,
         "triage_points", "两处分诊共享挂号收费与自助。")
    link("可共享", "必需", "shared_staff_changing", "U01", "B15 C13 D14 E11 F13 O08", 2,
         "client_groups", "门急诊医护更衣共享，按班次错峰。工作节点仅作索引。")
    link("可共享", "必需", "shared_diagnostics", "B01 C01 D01 E01 F01 N01 O01",
         "G01 H01 I01", None, "service_scope", "各专科与急诊共享影像、检验和超声心电。仅按科室核查。",
         provider_groups=["G", "H", "I"], client_groups=["B", "C", "D", "E", "F", "N", "O"])
    link("可共享", "必需", "bed_lift_service", "R02", "N03 Q02 Q07", 3,
         "service_streams", "病床梯服务急救、入出院与病区交接。")
    link("限制", "互斥", "separate_infusion", "K01 K10", "O01 O02 O05", 0,
         "combined_wait_or_mix", "门诊输液与急诊留观、输液分开候诊及配液，急诊配液位置待确认。")
    link("限制", "互斥", "separate_lifts", "R14", "R15", 0,
         "mixed_lifts", "住院污梯专用，与洁梯分管。")
    link("限制", "互斥", "independent_handoffs", "W01", "X01 X05", 0,
         "merged_handoffs", "清洁接收入口与污物暂存及外运独立。")
    for service in ("B", "C", "D", "E", "F"):
        within = [r for r in rooms if r["group_id"] == service]
        for role, op in (("waiting", "waiting_scope"), ("staff", "staff_team")):
            src = [r["id"] for r in within if r["role"] == role]
            dst = [r["id"] for r in within if r["role"] == "consultation"]
            add(g, "同业务", "建议", op, src, dst, "services", None, "service_scope",
                "按同科室功能建议，候诊或工作团队具体分工待确认。", proposal=True)
    # Lift representative stops to alternative sets. Never train on the script's instance IDs.
    requests = defaultdict(list)
    for trip in trips:
        stops = [s for s in trip["stops"] if s != "@"]
        for a, b in zip(stops, stops[1:]):
            requests[(by_key[a], by_key[b])].append(trip["id"])
    for (a, b), tags in requests.items():
        add(g, "需要联系", "建议", "scenario_route", alternatives[a], alternatives[b],
            " ".join(sorted(set(tags))), None, "route_check",
            "原任务的连续停点按同科同用途展开，核查路线，不以代表编号决定配对。",
            proposal=True)
    return g

def validate(g):
    """Use as an offline reader before handing alternative sets to an allocator."""
    rooms = {r["id"]: r for r in g["rooms"]}
    require(len(rooms) == len(g["rooms"]), "Duplicated rooms")
    require(len({r["id"] for r in g["relations"]}) == len(g["relations"]), "Duplicate records")
    refs = set(g["source"]["refs"])
    coverage = Counter()
    for r in g["relations"]:
        key = r["id"]
        a, b = set(r["from_ids"]), set(r["to_ids"])
        require(a and not (a & b) and (a | b) <= rooms.keys(), key + " endpoints")
        require(len(a) == len(r["from_ids"]) and len(b) == len(r["to_ids"]), key + " repeats")
        require(b or r.get("to_group") in g["departments"] or r.get("to_external"), key + " target")
        require(r["source"] and set(r["source"]) <= refs, key + " references")
        require(r["status"] in ("brief", "proposal") and r["priority"] in ("必需", "建议", "互斥"),
                key + " provenance")
        require(r["status"] == "brief" or r["priority"] == "建议", key + " proposal")
        require((r["priority"] == "互斥") == (r["relation"] == "限制"), key + " restriction")
        require(set(r.get("avoid_ids", [])) <= rooms.keys() - (a | b), key + " exclusion")
        if r.get("to_external"):
            require(not b and r["to_external"] not in rooms, key + " external")
        for field, ids in (("client_groups", a), ("provider_groups", b)):
            if field in r:
                require({rooms[i]["group_id"] for i in ids} == set(r[field]), key + " " + field)
                require(r["endpoint_status"] == "proposal", key + " group index")
        if r["action"] == "same_clinic_return":
            require(r["ordered_stops"] == ["from", "to", "from"] and r["same_instance"] == [[0, 2]],
                    key + " requires the original consultation room")
        if r["action"] == "membership":
            expected = {i for i, v in rooms.items() if v["group_id"] == r["to_group"]}
            require(a == expected and len(a) == r["demand"]["count"], key + " membership")
            coverage.update(a)
        if r["action"] in ("dispensing_face", "specimen_window"):
            require(r["pedestrian"] is False, key + " window")
        if r["action"] == "staff_door_on_common_wall":
            require(r["demand"] == dict(count=1, unit="minimum_pairs") and r["separate_patient_entry"]
                    and r["controlled_for"] == "staff" and len(a) == len(b) == 2, key + " door")
        if r["action"] == "route_exclusion":
            require(r["avoid_ids"] and r["demand"]["count"] == 0, key + " restricted route")
    require(coverage == Counter(rooms.keys()), "Department membership is not a partition")
    require({r["relation"] for r in g["relations"]} == {"服务归属", "同业务", "需要联系", "可共享", "限制"},
            "Relation vocabulary")
    require(not g["paired_as_built"], "Unverified outcome")
    return rooms


def scope_probe(g):
    """Count service choices without solving or assuming physical adjacency."""
    rooms = validate(g)
    scopes = [r for r in g["relations"] if r["action"] == "waiting_scope"]
    wait = {i for r in scopes for i in r["from_ids"]}
    clinics = {i for i, r in rooms.items() if r["role"] == "consultation"}
    assigned = {j for r in scopes for j in r["to_ids"]}
    require(assigned <= clinics, "Unexpected waiting target")
    options = {(a, b) for r in scopes for a in r["from_ids"] for b in r["to_ids"]}
    result = dict(status=scopes[0]["status"], source_records=[r["id"] for r in scopes],
                  waiting=len(wait), consultation_role=len(clinics), scoped_clinics=len(assigned),
                  role_options=len(wait)*len(clinics), within_target_options=len(wait)*len(assigned),
                  scope_options=len(options), unit="possible service assignments, never direct access")
    if len(scopes) == 1:
        # Conditional design assumption, not specified by the document.
        require(len(wait) == 2 and len(assigned) == 12, "Size of waiting scenario")
        groups = defaultdict(set)
        for i in assigned:
            groups[rooms[i]["name"]].add(i)
        counts = set()
        ids = sorted(assigned)
        for bitmask in range(1, (1 << len(ids))-1):
            a = {i for j, i in enumerate(ids) if (bitmask >> j) & 1}
            x = tuple(len(group & a) for group in groups.values())
            y = tuple(len(group - a) for group in groups.values())
            counts.add(min(x, y))
        door, = [r for r in g["relations"] if r["action"] == "staff_door_on_common_wall"]
        result.update(assumption="若每间诊室仅设一处主候诊，且两处候诊均启用。忽略容量及距离。",
                      types={name: len(ids) for name, ids in groups.items()},
                      labeled_assignments=(1 << len(assigned))-2, type_partitions=len(counts),
                      staff_door_options=len(door["from_ids"])*len(door["to_ids"]),
                      minimum_staff_door_pairs=door["demand"]["count"])
    return result


def partition(keys):
    sizes = list(Counter(keys).values())
    unique = sizes.count(1)
    return dict(classes=len(sizes), singleton_rooms=unique, exchangeable_rooms=len(keys)-unique,
                max_class=max(sizes), interchangeable_room_pairs=sum(comb(k, 2) for k in sizes),
                unique_candidate_pairs=comb(unique, 2) + sizes.count(2))


def audit(g):
    rooms = validate(g)
    incident = defaultdict(list)
    touched = defaultdict(set)
    for r in g["relations"]:
        for side in ("from_ids", "to_ids", "avoid_ids"):
            for key in r.get(side, []):
                # Identical set incidence is sufficient for exchangeability within this graph.
                # Record IDs identify a set, never the individual members within it.
                incident[key].append((r["id"], side, r["status"]))
                touched[r["relation"]].add(key)

    def keys(r):
        role = (r["role"],)
        name = role + (re.sub(r"（.*?）", "", r["name"]).replace(" ", ""),)
        org = name + (r["department"],)
        explicit = org + (tuple(i for i in incident[r["id"]] if i[-1] == "brief"),)
        full = explicit + (tuple(r["service_users"]), tuple(incident[r["id"]]))
        return dict(role=role, role_department=role + (r["department"],),
                    purpose=name, purpose_department=org, brief=explicit, full=full)

    profiles = [keys(r) for r in rooms.values()]
    alternatives = defaultdict(list)
    for key, p in zip(rooms, profiles):
        alternatives[p["full"]].append(key)
    return dict(n=len(rooms), pairs=comb(len(rooms), 2), groups=len(g["departments"]),
                unknown_role=sum(r["role"] is None for r in rooms.values()),
                unknown_user=sum(not r["service_users"] for r in rooms.values()),
                relation_records=len(g["relations"]), records_by_kind=Counter(r["relation"] for r in g["relations"]),
                priority=Counter(r["priority"] for r in g["relations"]),
                provenance=Counter(r["status"] for r in g["relations"]),
                rooms_touched={k: len(v) for k, v in touched.items()},
                partitions={k: partition([p[k] for p in profiles]) for k in profiles[0]},
                waiting_probe=scope_probe(g), unresolved_sets=[ids for ids in alternatives.values() if len(ids) > 1])


def build():
    a, b = teaching_graph(), campus_graph()
    manifest = HERE.parents[1] / "datasets/manifest.json"
    evidence = read(manifest)["samples"]
    require(len(evidence) == 110 and all(set(r["files"]) == {"annotation", "image", "svg", "note"}
                                         for r in evidence), "Review manifest")
    results = {}
    checks = {}
    for g in (a, b):
        record = audit(g)
        size = str(record["n"])
        checks[size] = record
        results[f"Topology-brief-{size}.json"] = g
    results["checks.json"] = checks
    results["evidence.json"] = dict(
        manifest=stamp(manifest), samples=len(evidence),
        manifest_file_roles=sorted(evidence[0]["files"]),
        paired_owner_brief_samples_verified=0,
        independence="两项输入按文件、委托与房间表不同计。L 是合成策划任务，不能认为独立于历史统计。",
        scope="只验已知静态委托和样本清单。未按文件同目录或相似名称认定已建配对。",
        origin={str(len(g["rooms"])): g["source"] for g in (a, b)},
        small_schedules={f.name: len(read(f)["project"]["rooms"]) for f in
                         (CAMPUS / "inputs/S.json", CAMPUS / "inputs/M.json")},
        outlines=[stamp(f) for f in sorted((ROOT / "docs/任务书").glob("*.md"))],
        exclusions="S/M 未达百室。docs/任务书 中三份均标模拟设计委托且没有逐室定量表。"
                   "不以运营规模或面积反推房间实例。"
    )
    return results


def main(check=False):
    outputs = build()
    if not check:
        OUT.mkdir(exist_ok=True)
    for name, value in outputs.items():
        path = OUT / name
        if check or path.exists():
            require(read(path) == value, f"Archived output differs: {name}")
        else:
            with path.open("x", encoding="utf8", newline="\n") as f:
                json.dump(value, f, indent=2, ensure_ascii=False)
                f.write("\n")
    return outputs["checks.json"]


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--check", action="store_true")
    print({s: r["relation_records"] for s, r in main(args.parse_args().check).items()})
