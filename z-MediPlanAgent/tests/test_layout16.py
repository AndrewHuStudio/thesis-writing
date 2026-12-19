from copy import deepcopy

import pytest

from experiments.layout12.commissions import questions
from tools.layout16.analyst import program
from tools.layout16.topology import organize


def test_hospitalwide_brief_is_conserved():
    raw = questions()["Campus"]
    initial = deepcopy(raw)
    c = program(raw)
    assert initial == raw
    v = c["vertical"]
    assert sum(sum(t.values()) for t in v.values()) == 80
    assert 0 < len(v["1"]) < 10 and "耳鼻喉科" in v["1"]
    assert set(v["1"]) == set(c["departments"])
    assert {"ct", "rescue", "bed_lift", "parent", "slow", "specimen", "medicine_store"} <= {
        r["use"] for r in c["schedule"]
    }
    assert organize(c, "ring")["adjacency"]


def test_site_only_with_one_valid_anchor():
    project = questions()["Regional"]["project"]
    site = deepcopy(project["layout_site"])
    site["entrance_anchors"] = site["entrance_anchors"][:1]
    c = program({"layout_site": site})
    assert c["inferred"] and c["acute"] and c["inpatient"]
    assert c["floors"] >= 2


def test_lock_and_scope():
    q = questions()["Base"]
    c = program(q | {"floors": 1, "acute": False, "inpatient": False})
    assert c["vertical"] == {"1": q["departments"]}
    assert not any(r["use"] == "rescue" for r in c["schedule"])
    with pytest.raises(ValueError):
        program(q | {"schedule": []})
