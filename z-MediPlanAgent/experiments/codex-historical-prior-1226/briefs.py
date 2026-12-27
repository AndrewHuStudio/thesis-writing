"""Read frozen, design-before task inputs for the local registration comparison.

These are three specific test fixtures. No agent or generator imports this adapter.
In particular, the public links are offline test proposals, never observations.
"""
import hashlib
import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from copy import deepcopy
from pathlib import Path

from tools.commission_contract import compile_project, normalize_context
from tools.access_policy import digest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "workspace/acceptance"
SOURCES = {
    46: DATA / "06-1223/medium/input.json",
    "types": DATA / "query-path-bridge-20261226/request46.json",
    80: DATA / "14H-1225/current80/study.sqlite3",
    193: DATA / "system-integration-20261226-064519/contract193-planning3-branch-Frequency/project.sqlite3",
}
PINS = {
    46: "7d92364fa9e72dedbcefe30a459238b22d0c9481329f51e4fce0504f32d4cbcc",
    "types": "b7b7188fec9648cddd732744cd9e7687b44486df731e2f11e891245dc755ecba",
    80: "b866eb8635cfdb444552c7170de8ba77cfa48f2a90773339e607af2f3a9724db",
    193: "7776da34114714d4997fc490be001243d398e7d3cd74b6badd136f4e95f962eb",
}

# SQL projections, in order. Never select a previous organization, study, floor,
# inference result, reference drawing or action. Both archives are closed.
SQL80 = """SELECT p.value, json_extract(b.value, '$.problem.rooms'),
     json_extract(b.value, '$.problem.trips'), json_extract(b.value, '$.problem.brief.peak_hour'),
     json_extract(b.value, '$.problem.brief.occupants'), json_extract(b.value, '$.problem.brief.lobby'),
     json_extract(b.value, '$.problem.brief.balance.area.conflicts'),
     json_extract(b.value, '$.problem.layout_site')
     FROM project_state p, project_state b WHERE p.key='project' AND p.revision=1
     AND b.key='design_brief' AND b.revision=1"""
SQL193 = "SELECT value FROM project_state WHERE key='project' AND revision=1"
SERVICES46 = """SELECT json_extract(row.value, '$.level'), json_extract(row.value, '$.mode'),
              json_extract(row.value, '$.a'), json_extract(row.value, '$.b')
          FROM project_state p, json_each(p.value, '$.clinical.requirements') row
         WHERE p.key='design_brief' AND p.revision=1 ORDER BY row.key"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_source(key):
    path = SOURCES[key]
    if path.suffix == ".json":
        raw = path.read_bytes()
    else:
        require(not Path(str(path) + "-wal").is_file(), "Need a closed source archive")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            record = db.execute({80: SQL80, 193: SQL193}[key]).fetchone()
        raw = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode()
    require(hashlib.sha256(raw).hexdigest() == PINS[key], f"Changed brief projection {key}")
    if path.suffix == ".json":
        return json.loads(raw)
    return tuple(json.loads(v) if isinstance(v, str) else v for v in record)


def source_refs(n):
    keys = [n, "types"] if n == 46 else [n]
    return [
        dict(path=SOURCES[k].relative_to(ROOT).as_posix(), sha256=PINS[k],
             basis="file" if SOURCES[k].suffix == ".json" else "r1 selected SQL tuple, compact UTF-8 JSON")
        for k in keys
    ]


def supplied(n):
    if n == 46:
        p = read_source(46)["project"]
        # The original generic tag "clinical" is not a MediGraph category.
        # Reuse the exact pre-inference task labels, never the model response.
        typed = read_source("types")["spaces"]
        mapping = {r["id"]: r for r in typed}
        require(len(mapping) == len(typed) and mapping.keys() == p["rooms"].keys(), "46 IDs")
        for key, item in p["rooms"].items():
            label = mapping[key]
            require(item["kind"] == "clinical" and label["name"] == item["name"]
                    and label["semantics"]["functional_zone"] == item["zone"], "46 labels")
            item["kind"] = label["semantics"]["type"]
        return p, []
    p, rooms, trips, peak, occupants, lobby, conflicts, site = read_source(80)
    require(p["layout_site"] == site, "80 site changed between project and task")
    return p | dict(rooms=rooms, trips=trips,
                    brief=dict(peak_hour=peak, occupants=occupants, lobby=lobby)), conflicts


def legacy(n):
    p, conflicts = supplied(n)
    site = deepcopy(p["layout_site"])
    # These four exact gate IDs are declared by the two input briefs.
    roles = {"main": "patient", "staff": "staff", "logistics": "logistics", "waste": "waste"}
    require({a["id"] for a in site["entrance_anchors"]} == roles.keys(), "Gate inventory")
    for gate in site["entrance_anchors"]:
        gate.update(role=roles[gate["id"]], primary=gate["id"] == "main")
    schedule = []
    for key, room in p["rooms"].items():
        if n == 46:
            low, high = room["area"], room["cap"]
        else:
            low, high = room["range_m2"]
        schedule.append(dict(key=key, group=room["service"], kind=room["kind"],
                             name=room["name"], count=1, places=room["places"],
                             area=room["area"], min_area=low, max_area=high, mindim=room["short"]))
    journeys = []
    for trip in p["trips"]:
        role = roles[trip["gate"]]
        require(role == trip["role"] or (n == 46 and role == "patient"), "Role changed")
        journeys.append(dict(id=trip["id"], gate=trip["gate"], role=role,
                             stops=[k + ":01" if k != "@" else k for k in trip["stops"]]))
    # Preserve non-expressible requirements for auditing. No scalar gross area
    # may be substituted for the original interval and no solver may consume this.
    source = dict(input_sha256=[item["sha256"] for item in source_refs(n)],
                  input_kind="published programme" if n == 80 else "supplied brief + pre-inference labels",
                  gross_range=p["gross"], lobby=p["brief"]["lobby"], occupants=p["brief"]["occupants"],
                  source_trip_roles={t["id"]: t["role"] for t in p["trips"]},
                  original_room_caps={k: r["cap"] for k, r in p["rooms"].items()},
                  source_zones={k: r["zone"] for k, r in p["rooms"].items()},
                  screening_conflicts=conflicts, registration_preflight_only=True)
    project = normalize_context(dict(
        project=dict(layout_site=site), schedule=schedule, journeys=journeys,
        source=source, mode="detailed" if n == 46 else "demand-derived",
        beds=p.get("commission09", {}).get("beds"), peak_hour=p["brief"]["peak_hour"]))["project"]
    c = compile_project(project)
    require(len(c["rooms"]) == len(p["rooms"]) == n, "Room count")
    for row in schedule:
        room = c["rooms"][row["key"] + ":01"]
        require(room["service"] == row["group"] and
                all(row[k] == room[k] for k in ("name", "kind", "places", "area", "min_area",
                                                "max_area", "mindim")), "Room data changed")
    require(journeys == c["journeys"] and len(journeys) == len(p["trips"]), "Trip count")
    for old, new in zip(p["trips"], c["journeys"]):
        require(old["gate"] == new["gate"] and old["id"] == new["id"] and
                old["stops"] == [k.removesuffix(":01") for k in new["stops"]], "Trip order")
    require(len(c["entrances"]) == len(p["layout_site"]["entrance_anchors"]), "Gate count")
    for gate in p["layout_site"]["entrance_anchors"]:
        require(gate.items() <= c["entrances"][gate["id"]].items(), "Gate changed")
    require(p["layout_site"] == c["site"] | {"entrance_anchors": p["layout_site"]["entrance_anchors"]},
            "Site changed")
    return project, c


def probe(c):
    """Exercise publication only. No room topology or location is inferred."""
    entries = {key: "anchor_" + key for key in c["entrances"]}
    nodes = [dict(id=entries[key], role=v["role"]) for key, v in c["entrances"].items()]
    public = [key for key, r in c["entrances"].items() if r["role"] == "patient"]
    unrestricted = [key for key in public if not c["entrances"][key].get("groups")]
    require(unrestricted == [c["primary"]], "Need explicit probe for multiple unscoped public gates")
    groups, links = {}, set()
    for trip in c["journeys"]:
        if trip["role"] != "patient":
            continue
        sequence = []
        for key in trip["stops"]:
            if key == "@":
                sequence.append(entries[trip["gate"]])
                continue
            group = c["rooms"][key]["service"]
            if group not in groups:
                groups[group] = "visit_" + group
                nodes.append(dict(id=groups[group], role="patient"))
            sequence.append(groups[group])
        # Exercise the public graph with successive service visits, not room
        # adjacency, access permissions, door claims or a prescribed arrangement.
        links.update(tuple(sorted((a, b))) for a, b in zip(sequence, sequence[1:]) if a != b)
    if not c["journeys"]:
        require(len(public) == 2, "No scoped two-gate probe for this task")
        links.add(tuple(entries[key] for key in public))
    # The contract requires a public node even for back-of-house groups.
    # Test scoped obligations first. Each other group has one unscoped anchor.
    for group in c["groups"].keys() - groups.keys():
        scoped = [key for key in public if group in c["entrances"][key].get("groups", [])]
        require(len(scoped) <= 1, "Ambiguous scoped gate")
        groups[group] = entries[(scoped or unrestricted)[0]]
    return dict(nodes=nodes, groups={g: groups[g] for g in c["groups"]}, entrances=entries,
                public_links=[list(pair) for pair in sorted(links)], review=[], clinical_routes=[])


def get_task(n):
    """Return project, compiled contract and scripted publication arguments."""
    require(n in (46, 80, 193), "Expected frozen request size 46, 80 or 193")
    require(not os.getenv("MEDIPLAN_LAYOUT_SOLVER"), "Registration only, unset solver override")
    if n == 193:
        (project,) = read_source(n)
        c = compile_project(project)
        r = project["commission_contract"]
        require(len(c["rooms"]) == sum(x["count"] for x in r["schedule"]) == n, "193 count")
        for row in r["schedule"]:
            for j in range(1, row["count"] + 1):
                room = c["rooms"][f"{row['key']}:{j:02}"]
                require(room["service"] == row["group"] and room["kind"] == row["kind"]
                        and (room["places"] or 0) == row["minimum_seats"], "193 schedule")
        require(c["site"] == project["layout_site"] and
                [pair["source"] for pair in c["required"]] == r["required"], "193 changed")
    else:
        project, c = legacy(n)
    return project, c, probe(c)


def role_gaps(c):
    """Differences from the input itineraries, not a geometric reachability test."""
    missing = defaultdict(set)
    for trip in c["journeys"]:
        role = trip["role"]
        for key in trip["stops"]:
            if key == "@":
                continue
            obligation = c["destination_obligations"][key]
            service = role == "patient" and obligation["patient_service_window"]
            if role not in obligation["roles"] and not service:
                missing[role].add(key)
    return {k: sorted(v) for k, v in missing.items()} if c["journeys"] else None


def service_obligations(c):
    """Retain Analyst service obligations separately. They cannot be encoded as shared walls."""
    path = SOURCES[46].parent / "repair/project.sqlite3"
    require(not Path(str(path) + "-wal").is_file(), "Need a closed 46-task register")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        rows = db.execute(SERVICES46).fetchall()
    expected = "4dc6cd890a98673b90e7b95110add622efa54c232a9ef87365ebc962987ed2ba"
    require(digest(rows) == expected, "Changed Analyst service requirements")
    require(all(a + ":01" in c["rooms"] and b + ":01" in c["rooms"] for _, _, a, b in rows),
            "Missing service endpoints")
    return dict(path=path.relative_to(ROOT).as_posix(), sha256=expected,
                basis="design_brief r1 clinical.requirements [level, mode, a, b] in source order",
                obligations=rows,
                limitation="原 Analyst 服务义务单独保留。commission/1 只接收共墙要求，未验证服务义务。"
                           "不可转写为人员通道、共墙或判定已经落实。")


def audit(n):
    project, c, proposal = get_task(n)
    source = project["commission_contract"]["source"]
    metrics = Counter(r["kind"] for r in c["rooms"].values())
    groups = {k: len(v) for k, v in c["groups"].items()}
    conflicts = source.get("screening_conflicts", [])
    return dict(
        rooms=len(c["rooms"]), sources=source_refs(n), contract_sha256=c["source_contract_sha256"],
        project_sha256=digest(project), classification_counts=metrics, service_sizes=groups,
        room_net_programme=c["planning_budget"]["room_net_target"], gross_range=source.get("gross_range"),
        gross_target=c["target_gross"], lobby_input=source.get("lobby"), beds=c["beds"], peak_hour=c["peak_hour"],
        eligibility=dict(original_site_and_gate_fields_preserved=True, scheme_coordinates=False,
                         observed_connections=False, geometry_authorized=False),
        gate_roles={k: v["role"] for k, v in c["entrances"].items()},
        room_id_map="unchanged" if n == 193 else "source ID + :01, reversible",
        journeys=Counter(t["role"] for t in c["journeys"]), required_contacts=len(c["required"]),
        legacy_service_register=service_obligations(c) if n == 46 else None,
        journey_destinations_without_explicit_role=role_gaps(c),
        screening_conflicts=[{k: row[k] for k in ("room", "target_upper", "screening_minimum")}
                             for row in conflicts],
        probe=dict(sha256=digest(proposal), public_links=len(proposal["public_links"]),
                   nodes=len(proposal["nodes"]),
                   groups_without_patient_visit=sum(v in proposal["entrances"].values()
                                                    for v in proposal["groups"].values())),
        limitations={
            46: "附加类型来自同任务推理前清单，原通用 clinical 标签不能直接推理。原净面积下限亦填作名义值。"
                "患者行程角色名按原入口归并，逐项保留原名。门厅净面积下限和全层区间不可丢弃。",
            80: "使用已发布的设计前需求推导房表，非原委托逐间指定。保留策划区间，原 cap 另存。"
                "两处原筛查下界超出区间上限，不能将区间直接当成几何硬约束。",
            193: "沿用原 project 的 demand-derived 委托。房间米制策划范围由正式入口估算。"
                 "无行程，两个公共入口仅以一条抽象边试验发布。保留限定服务组及共墙要求。",
        }[n],
    )


if __name__ == "__main__":
    result = dict(
        purpose="只核对设计前房表、入口和行程投影，使用统一委托接口验证。既有设计成果、预测边和坐标均未载入。",
        limits="只允许离线接口预检。46 和 80 由原各自的 layers06、brief09 转换，委托编译器另推门厅和总量，"
               "不能证明与原几何或角色权限等价。不得用于生成。193 无临床行程。",
        role_check="原行程各角色目的地与 commission/1 派生到达义务逐项核对，患者服务窗另算。"
                   "缺项不等于禁止通行，也不证明实体可达。无行程记 null。",
        probe="手工规定本测试只用入口角色及患者行程相继到访的组，构成可撤销测试图。未被行程访问的组按"
              "原入口范围占位，保留所有原入口。不代表必须直连、设计采纳或真实模型判断。",
        adapter_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        tasks=[audit(n) for n in (46, 80, 193)],
    )
    target = HERE / "briefs_audit.json"
    content = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if target.exists():
        require(target.read_text("utf8") == content, "Existing audit differs. Keep it for inspection.")
    else:
        with target.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(content)
