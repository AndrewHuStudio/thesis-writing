"""Complete an interrupted CLI delivery from an existing real Topology decision. No model emulation."""

import sys
from core.store import Store
from experiments.layout07_live import ROOT
from experiments.layout05_scale import call, write
from tools.layout07 import REALIZE, KEY
from tools.layout_tools import PUBLISH, FLOOR_LAYOUT, STUDY, inspect, verify_current


def deliver(folder, selected):
    store = Store(folder / "project.sqlite3")

    def read(k):
        return store.read([k])[k][1]

    assert read("floor_layout") is None and read("layout_study") is None
    decision = read("spatial_topology")["basis"][0]["statement"]
    print(decision[:45])
    calls = []
    call(
        store,
        REALIZE,
        STUDY,
        dict(
            expected_revision=0,
            options_revision=1,
            candidate=selected,
            project_revision=1,
            topology_revision=1,
            brief_revision=1,
            decision="服务中断后按已发布拓扑复算",
        ),
        calls,
    )
    result = inspect(store, dict(study_revision=1))
    assert result["recommended"] == 1
    calls.append(dict(tool="inspect_layout", result=result))
    call(
        store,
        PUBLISH,
        FLOOR_LAYOUT,
        dict(
            expected_revision=0,
            study_revision=1,
            candidate=1,
            decision="按已发布的专业判断交付，脚本补完，未完成 Lead 智能体复测",
        ),
        calls,
    )
    proof = verify_current(store, dict(revision=1))
    assert proof["eligible"]
    write(
        folder / "recovery.json",
        dict(
            topology=read("spatial_topology"),
            floor=read("floor_layout"),
            proof=proof,
            metrics=read(KEY)["alternatives"][selected - 1]["metrics"],
            revision=1,
            calls=calls,
        ),
    )
    print(proof["service"])


if __name__ == "__main__":
    deliver(ROOT / sys.argv[1], int(sys.argv[2]))
