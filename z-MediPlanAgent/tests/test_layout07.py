"""Exercise isolated alternatives and the normal revision-bound delivery."""

from copy import deepcopy
import pytest

from core.store import Store
from core.tools import ToolError
from experiments.layout07_cases import commission
from experiments.layout05_scale import call
from tools.layout07 import EXPLORE, OPTIONS, KEY, ADOPT, REALIZE, select, realize, same_organization
from tools.layout_tools import STUDY, PUBLISH, inspect, verify_current, FLOOR_LAYOUT
from tools.spatial_topology import SPATIAL_TOPOLOGY


def test_exploration_and_return(tmp_path):
    store = Store(tmp_path / "trial.sqlite3")
    case = commission()
    store.seed({"project": case["project"], "design_brief": case["brief"]})
    log = []
    call(
        store,
        EXPLORE,
        OPTIONS,
        dict(expected_revision=0, project_revision=1, brief_revision=1, decision="比较不同服务方式"),
        log,
    )
    assert store.read(["floor_layout", "spatial_topology"]) == {
        k: (0, None) for k in ("floor_layout", "spatial_topology")
    }
    options = store.read([KEY])[KEY][1]
    choices = options["comparison"]
    assert all(c["extended"]["complete"] == 19 for c in choices)
    assert min(c["extended"]["median_m"] for c in choices if c["front"]) < min(
        c["extended"]["median_m"] for c in choices if not c["front"]
    )
    assert any("rerun" in a for a in options["journal"]["attempts"])
    assert any(r.get("court_m2", 0) > 0 and r["direct_hall"] for r in choices)
    a = choices[0]
    b = next(c for c in choices if c["cycles"] != a["cycles"])
    results = []
    for rev, choice in enumerate((a, b, a)):
        call(
            store,
            ADOPT,
            SPATIAL_TOPOLOGY,
            dict(
                expected_revision=rev,
                brief_revision=1,
                options_revision=1,
                candidate=choice["candidate"],
                decision="患者按组先候诊，核对替代交通",
            ),
            log,
        )
        if not rev:
            top = store.read(["spatial_topology"])["spatial_topology"][1]
            patch = options["alternatives"][choice["candidate"] - 1]["patch"]
            changed = deepcopy(top)
            changed["instance_plan"]["relations"].pop()
            assert not same_organization(changed, patch)
            with pytest.raises(ToolError, match="exact organization"):
                realize(
                    dict(
                        project_revision=1,
                        brief_revision=1,
                        topology_revision=1,
                        options_revision=1,
                        candidate=b["candidate"],
                    ),
                    store.read,
                )
        if rev:
            assert store.describe(["floor_layout"])["floor_layout"][2]
        call(
            store,
            REALIZE,
            STUDY,
            dict(
                expected_revision=rev,
                project_revision=1,
                brief_revision=1,
                topology_revision=rev + 1,
                options_revision=1,
                candidate=choice["candidate"],
                decision="按选定组织复算",
            ),
            log,
        )
        report = inspect(store, {"study_revision": rev + 1})
        assert report["recommended"] == 1
        call(
            store,
            PUBLISH,
            FLOOR_LAYOUT,
            dict(expected_revision=rev, study_revision=rev + 1, candidate=1, decision="复核同版服务和使用"),
            log,
        )
        result = verify_current(store, {"revision": rev + 1})
        assert result["eligible"] and result["service"]["complete"] == 19
        assert result["instances"] == 60
        results.append(result["service"])
    assert results[0] == results[2]
    store.commit(
        "change",
        key="project",
        expected_revision=1,
        value=case["project"] | dict(minimum_waiting_seats=200),
    )
    assert store.describe([KEY])[KEY][2]
    with pytest.raises(ToolError):
        select(dict(options_revision=1, brief_revision=1, candidate=1), store.read)
