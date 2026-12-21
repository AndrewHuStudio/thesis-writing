"""Translate the archived commission into neutral requirements, never use old geometry."""

import json
from zipfile import ZipFile
from core.workspace import ROOT


def project():
    with ZipFile(ROOT.parent / "docs/phase1.8/evidence.zip") as z:

        def read(key):
            return json.loads(z.read("controlled/B/versions/" + key + "-1.json"))

        site = read("project")["layout_site"]
        schedule = read("design_brief")["ground_program"]["case"]["schedule"]
        tasks = read("floor_review_report")["routes"]
    # Only identity, activity, performance floors and journey obligations cross the interface.
    rooms = {
        r["key"]: dict(
            name=r["name"],
            kind=r["kind"],
            service=r["group"],
            area=r["area"],
            short=r["mindim"],
            cap=r["max_area"],
            minimum=r["min_area"],
        )
        for r in schedule
    }

    def endpoint(k):
        return k.split(":")[1] if k.startswith("brief:") else "@"

    trips = [dict(id=t["id"], role=t["role"], stops=list(map(endpoint, t["stops"]))) for t in tasks]
    assert len(rooms) == 52 and len(trips) == 69
    return dict(
        layout_site=site,
        rooms=rooms,
        trips=trips,
        commission="中型综合门诊 B",
        scale=dict(全科=4, 儿科=2),
        minimum_lobby=44.9,
        source="Phase 1.8 controlled/B, design_brief-1 and floor_review_report-1",
    )


GOAL = """在同一用地独立完成一份中型综合门诊首层概念方案。场地60×80m、四周退5m，南主路、东次路、北可后勤。
B1/2/3仅为候选，入口分工及启用数自主决定。全科4间、儿科2间，相对独立，共享必要的公共服务、
药房调剂取药、检验采样。保留任务书全部功能、医护支持、洁污和设备以及原有行程，避免无效大厅、
绕行和流线交叉。请五角色各自完成专业设计、审查和实测，交付一份带依据的平面并说明尚存冲突。"""
