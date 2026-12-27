"""Negative integration tests. All proposals intentionally retain unresolved conditions."""
from copy import deepcopy
from core.tools import ToolError
from tools.commission_contract import compile_project


def check_conditions(c, project):
    errors = {}
    for key, room in c["rooms"].items():
        kind = room["kind"]
        if room["service"] == "staff":
            if "patient" in c["destination_obligations"][key]["roles"]:
                errors[key] = "automatic public access conflicts with staff-only use"
        for role, gate, kinds in [
            ("patient", "arrival", {"operating_room", "corridor", "retail_service", "vestibule"}),
            ("waste", "return", {"sterile_supply", "operating_room"}),
            ("logistics", "goods", {"operating_room"})]:
            if kind not in kinds:
                continue
            p = deepcopy(project)
            p["commission_contract"]["circulation"]["requirements"].append(
                dict(role=role, origin="@" + gate, destination=key,
                     controlled=role != "patient" or kind == "operating_room", basis="专项条件单独验证"))
            try:
                compile_project(p)
            except ToolError as e:
                errors[role + "/" + key] = str(e)
    return errors


def proposal(c, pool):
    nodes = dict(front="patient", care="patient", team="staff", clean="logistics", receiving="logistics", soiled="waste")
    gates = dict(arrival="front", personnel="team", goods="receiving", **{"return":"soiled"})
    groups = {group: "care" if group in {"dental","surgery","diagnostic"} else "front"
              for group in c["groups"]}
    edges = []
    def edge(a,b,mode,basis):
        edges.append(dict(a=a,b=b,mode=mode,basis=basis))

    edge("clean","receiving","supply","补给收货分流")
    edge("team","receiving","work","收货岗位人员接入，仅人员。不承担物品交接")
    edge("team","front","work","职工受控进入接待区")
    for k, room in c["rooms"].items():
        kind, group = room["kind"], room["service"]
        if kind == "consultation":
            edge("team", k, "work", "仅测试委托要求的受控职工接入，不代替洁品窗")
        if kind == "sterile_supply":
            edge("clean", k, "window", "仅探测洁品传递窗表达，绝不授权患者或人员穿越")
            edge("soiled", k, "disposal", "污区后勤回收，须分区")
        if kind == "operating_room":
            edge("clean", k, "window", "仅探测手术洁品交接，不允许人员穿越")
            edge("soiled", k, "disposal", "污侧仅交接，须另核实体隔离")
            edge("team", k, "work", "仅医护本人进入。患者受控缓冲不能用该门替代")
        elif kind == "pharmacy":
            edge("front", k, "window", "患者取药窗口")
        elif group in {"public","dental","diagnostic"} and kind != "office":
            edge(groups[group], k, "open" if kind in {"hall","corridor"} else "patient",
                 "模拟到达，不允许借道诊疗空间")
        elif group in {"staff","support"} or kind == "office":
            edge("team", k, "work", "内部职工")
        if kind in {"sterile_supply","pharmacy","storage"}:
            edge("receiving",k,"supply","受控到货，仅补给接收端，不替代传递窗")
    review = []
    for id_, (a,b,_) in pool.items():
        if {c["rooms"][k]["kind"] for k in (a,b) if k in c["rooms"]} == {"office","corridor"}:
            review.append(dict(id=id_, action="reject", reason="公共通廊不能证明受控办公接入"))
            break
    assert {e["b"] for e in edges} == set(c["rooms"]) | {"front","receiving"}
    return dict(brief_revision=1, expected_revision=0, nodes=[dict(id=k,role=v) for k,v in nodes.items()],
                entrances=gates, groups=groups, public_links=[["front","care"]], passages=edges,
                decision="离线负例，仍缺受控手术缓冲、洁污分区和逐诊室器械交接。不得作为授权组织。",
                review=review)
