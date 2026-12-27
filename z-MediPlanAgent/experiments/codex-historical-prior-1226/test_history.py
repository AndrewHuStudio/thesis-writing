"""Acceptance tests for the shared local evidence contract."""
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


def test_training_sources_are_disjoint_and_bound():
    from extract import training, verified

    plans = training()
    assert len(plans) == 50
    assert len({r["source"] for r in plans.values()}) == 49
    assert "09" not in plans and "30" not in plans
    assert plans["49"]["source"] == plans["50"]["source"]
    with pytest.raises(ValueError, match="hash"):
        verified(HERE / "PROTOCOL.md", "0" * 64)


def test_dimensionless_shape_and_no_degenerate_imputation():
    from math import pi
    from extract import shape, polygon

    for side in [1, 120]:
        obs = shape(polygon([(0, 0), (0, side), (side, side), (side, 0)]))
        assert obs["compactness"] == pytest.approx(pi / 4)
        assert obs["rectangularity"] == obs["aspect"] == 1
    with pytest.raises(ValueError):
        polygon([(0, 0), (1, 0), (2, 0)])


def test_build_uses_reviewed_pairs_and_separates_outdoor_context():
    from extract import build

    data = build()
    audit = data["audit"]
    assert audit["rooms"] == 5030 and audit["unknown_type"] == 747
    assert (audit["positive"], audit["negative"], audit["unknown"]) == (5062, 4853, 513193)
    assert audit["opening_count"] == 4084 and audit["located_pairs"] == 3897
    assert audit["entrances"] == 275 and audit["observed_members"] == 1205
    assert audit["legacy_invalid"] == 5030
    assert all(0 < row["values"]["compactness"] <= 1 for row in data["tables"]["space"])
    cases = data["tables"]["courtyard"]
    assert any(r["sid"] == "107" and "S111" in r["ref"] and
               r["label"] == "open_courtyard" for r in cases)
    assert all(r["label"] != "open_courtyard" for r in cases if r["sid"] == "07" and "S404" in r["ref"])
    assert all("S111" not in r["ref"] for r in data["tables"]["space"] if r["sid"] == "107")


def test_query_sources_and_ranges_never_impute():
    from history_service import Archive
    from core.tools import ToolError

    archive = Archive(HERE)
    space = archive.search({"topic": "space", "label": "consultation"})
    assert space["observations"] == 455 and space["basis"] == "original_polygon"
    assert 1 < space["metrics"]["aspect"]["source_quantiles"][2] < 2
    assert archive.search({"topic": "open_shape"})["sources"] == 3
    assert archive.search({"topic": "space", "label": "absent"})["status"] == "no_evidence"
    assert archive.search({"topic": "network", "min_rooms": 900})["status"] == "no_evidence"
    with pytest.raises(ToolError):
        archive.search({"topic": "space", "label": "hall", "polygon_px": [2, 3]})
    with pytest.raises(ToolError):
        archive.search({"topic": "network", "access": [["S001","S002"]]})


def test_pure_arms_and_source_exclusion():
    from history_service import Archive
    from core.tools import ToolError

    archive = Archive(HERE, exclude_sources={"G049"})
    results = archive.search({"topic": "network"}, arm="B")
    assert "49" not in results["cases"] and "50" not in results["cases"]
    assert results["sources"] == 48 and results["observations"] == 48
    for topic, arm in (("network", "A"), ("coverage", "B"), ("waiting", "C")):
        with pytest.raises(ToolError):
            archive.search({"topic": topic}, arm=arm)
    with pytest.raises(ToolError):
        archive.search({"topic": "unit"})
    for label, arm in (("svg","C"), ("svg","D"), ("primary","D")):
        result = archive.search({"topic": "unit_shape", "label": label}, arm=arm)
        assert "composition" not in result
        assert "members" not in result["metrics"]
    assert Archive(HERE).search({"topic":"unit","label":"svg"})["observations"] == 124
    assert archive.search({"topic":"unit","label":"svg"})["observations"] == 107  # 49 and 50 have 10+7


def test_citation_requires_this_roles_bound_receipt():
    from history_binding import citations
    from core.tools import ToolError
    from history_service import Archive
    from tools.access_policy import digest

    facts = Archive(HERE).search({"topic": "network"})
    request = dict(brief_revision=1, organization_revision=0, contract="a")
    row = dict(id=facts["evidence"], metric="cycle_rank", action="reject", entities=["r"],
               reason="只有局部委托，不能要求形成闭环。", proposal="保留对多节点组织的比较。")
    event = dict(agent="topology", tool="consult_history", task_id="t",
                 receipt=dict(ok=True, data=dict(binding=digest(request), records=[facts])))
    assert citations([row], [event], "topology", "t", digest(request), {"r"})[0]["sources"] == 49
    for role, task, req, entities in [
        ("layout", "t", request, {"r"}), ("topology", "t2", request, {"r"}),
        ("topology", "t", request | {"brief_revision":2}, {"r"}),
        ("topology", "t", request, {"q"}),
    ]:
        with pytest.raises(ToolError):
            citations([row], [event], role, task, digest(req), entities)


def test_no_hidden_conditioning_and_ledger_is_citable():
    from history_service import Archive
    from core.tools import ToolError

    for bad in ("G049", {"49"}, {"G000"}):
        with pytest.raises(ToolError, match="source"):
            Archive(HERE, exclude_sources=bad)
    archive = Archive(HERE)
    for query in [dict(topic="unit_shape", label="primary"),
                  dict(topic="unit_shape", label="svg", contains=["consultation"])]:
        with pytest.raises(ToolError):
            archive.search(query, arm="C")
    yard = archive.search({"topic":"courtyard", "label":"open_courtyard"}, arm="B")
    assert yard["metrics"]["records_per_matching_plan"]["n"] == 3
    assert yard["metrics"]["records_per_matching_plan"]["raw_range"] == [1,5]


def test_no_history_handoff_to_another_arm_or_stale_revision():
    from history_service import Archive
    from history_binding import evidence_context, scope_id
    from tools.group_brief import ORG, STUDY

    archive = Archive(HERE)
    stamp = scope_id(archive, "D")
    class Readback:
        def __init__(self, stale=False):
            self.rows = {ORG:(1, {"history_scope":stamp}, False),
                         STUDY:(1, {"history_scope":stamp, "history_feedback":{"organization_revision":1}}, stale)}

        def describe(self, keys):
            return {key:self.rows[key] for key in keys}

    for arm in "ABCD":
        result = evidence_context({}, "topology", Readback(), (archive,arm))
        assert ("layout_feedback" in result) == (arm == "D")
    assert not evidence_context({}, "topology", Readback(True), (archive,"D"))


def test_free_design_projection_never_expands_a_room_choice():
    from history_service import Archive
    from history_binding import shape_advice
    from core.tools import ToolError

    fact = Archive(HERE).search(dict(topic="space",label="consultation"))
    rooms = {k:dict(kind="consultation") for k in ("u", "v")}
    row = dict(action="prefer", metric="aspect", query=fact["query"], entities=["u"],
               statistic=fact["metrics"]["aspect"], id=fact["evidence"], aspect_reference="q1")
    one = shape_advice([row], rooms)
    assert one["consumer"]["types"] == {}
    assert set(one["rooms"]) == {"u"} and one["limited"] == ["consultation"]
    same = shape_advice([row, row|dict(entities=["v"])], rooms)
    assert same["consumer"]["types"] == {"consultation":{"aspect":1.25489}}
    different = shape_advice([row, row|dict(entities=["v"], aspect_reference="q3")], rooms)
    assert different["consumer"]["types"] == {}
    assert different["rooms"]["v"]["aspect"] == 1.467359
    assert shape_advice([row|dict(aspect_reference=None)],rooms)["rooms"] == {}
    for wrong in (dict(action="reject"), dict(metric="share"), dict(entities=["x"]),
                  dict(query=dict(topic="space",label="hall"))):
        with pytest.raises(ToolError):
            shape_advice([row|wrong], rooms)


def test_cross_study_same_donor_geometry_and_reviewed_pairs():
    import json
    from history_service import Archive

    history = json.loads((HERE.parent/"codex-free-design-1226/history.json").read_bytes())
    archive = Archive(HERE)
    assert history["training"]["samples"] == {k:v["source"] for k,v in archive.cases.items()}
    for use, other in history["types"].items():
        response = archive.search(dict(topic="space",label=use))
        assert (response["observations"], response["sources"]) == (other["rooms"], other["sources"])
        for field, source in (("aspect","aspect"), ("to_median","area_ratio"),
                              ("rectangularity","rectangularity")):
            assert response["metrics"][field]["source_quantiles"][2] == other[source], (use, source)
    for pair, other in history["pairs"].items():
        response = archive.search(dict(topic="access", label=pair))
        assert response["observations"] == other["reviewed"]
        assert response["sources"] == other["support"]
        assert response["metrics"]["reviewed_positive"]["mean_of_source_fractions"] == other["rate"]
