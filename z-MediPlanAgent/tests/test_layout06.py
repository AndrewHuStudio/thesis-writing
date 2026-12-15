import pytest

from core.store import Store
from experiments.layout05_scale import call, install
from experiments.layout06_cases import matrix
from tools.layout_tools import GENERATE, STUDY, inspect, PUBLISH, verify_current
from tools.layout_contract import FLOOR_LAYOUT
from core.tools import ToolError


@pytest.mark.parametrize("key", ["T1", "T2", "T3"])
def test_service_organization(tmp_path, key):
    store = Store(tmp_path / "example.sqlite3")
    calls = []
    case = matrix()[key]
    topo = install(store, case, calls)
    rev = call(
        store,
        GENERATE,
        STUDY,
        dict(
            expected_revision=0,
            brief_revision=1,
            topology_revision=1,
            project_revision=1,
            strategy="organize",
            decision="Compare service layouts",
        ),
        calls,
    )
    report = inspect(store, dict(study_revision=rev))
    best = report["recommended"]
    actual = store.read(["layout_study"])["layout_study"][1]["alternatives"][best - 1]
    assert actual["assessment"]["summary"]["eligible"]
    assert actual["details"]["service"]["complete"] == 12
    assert {s["id"] for s in actual["layout"]["spaces"]} == {i["id"] for i in topo["instances"]}
    assert len(actual["layout"]["openings"]) == len(topo["instance_plan"]["relations"]) + len(
        case["project"]["layout_site"]["entrance_anchors"]
    )
    assert all(len(r["paths"]) == 6 for r in actual["assessment"]["waiting"].values())
    version = call(
        store,
        PUBLISH,
        FLOOR_LAYOUT,
        dict(expected_revision=0, study_revision=rev, candidate=best, decision="Lowest qualified journey"),
        calls,
    )
    assert (
        verify_current(store, {"revision": version})["assessment_sha256"]
        == report["alternatives"][best - 1]["assessment_sha256"]
    )
    store.commit(
        "new-condition",
        key="project",
        expected_revision=1,
        value=case["project"] | dict(minimum_waiting_seats=50),
    )
    with pytest.raises(ToolError, match="current floor"):
        verify_current(store, {"revision": version})
