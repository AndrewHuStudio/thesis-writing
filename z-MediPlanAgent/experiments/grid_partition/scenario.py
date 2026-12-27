"""Authored functional brief for a relative-scale concept study, no input geometry."""

from collections import defaultdict

import json
from core.workspace import ACCEPTANCE

OUT = ACCEPTANCE / "grid-partition-1227"


def programme():
    rooms = json.loads((OUT / "program.json").read_text(encoding="utf8"))
    assert all(set(v) == {"name", "kind", "level", "share"} for v in rooms.values())
    names = defaultdict(list)
    for key, r in rooms.items():
        names[r["name"]].append(key)

    # Design assumptions only. A receiving surface is not a prescribed shape.
    sections = {
        "门诊大厅": ["公共楼梯及电梯", "挂号、收费", "药房", "卫生间"],
        "宣传展示通廊": ["咖啡吧", "交通核", "名称未确认"],
        "牙科诊疗通道": ["牙科诊室"],
        "医护电梯厅": ["医护办公", "医护更衣", "库房"],
        "办公门厅": ["办公电梯组", "办公楼梯", "收发室"],
        "前室": ["弱电监控室", "消控中心"],
    }
    graph = {}
    for head, services in sections.items():
        (hub,) = names[head]
        graph[hub] = [key for item in services for key in names[item]]
    ids = list(graph) + sum(graph.values(), [])
    assert sorted(ids) == sorted(rooms)
    hall, exhibit, dental, team, admin, service = graph
    links = [
        (hall, exhibit, "public"),
        (hall, dental, "public"),
        (team, dental, "controlled"),
        (team, admin, "staff"),
        (admin, service, "controlled"),
    ]
    roles = {hall: "patient", admin: "office"}
    entrance = {hall: "south", admin: "exterior"}
    # Provide a window and a controlled service door on the public interface.
    interfaces = {}
    for h, destinations in graph.items():
        for k in destinations:
            name = rooms[k]["name"]
            if name in ("挂号、收费", "药房"):
                mode = "counter"
            elif name == "名称未确认":
                mode = "pending"
            elif h in (service, admin, team):
                mode = "staff"
            else:
                mode = "patient"
            interfaces[k] = mode
    return dict(
        rooms=rooms, graph=graph, links=links, entrance=entrance, roles=roles, interfaces=interfaces
    )


if __name__ == "__main__":
    (OUT / "brief.json").write_text(
        json.dumps(programme(), ensure_ascii=False, indent=2), encoding="utf8"
    )
