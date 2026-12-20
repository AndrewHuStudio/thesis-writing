"""Test real versioned returns, geometry, doors and the indoor-only review population."""

from copy import deepcopy
from math import dist

import pytest
import shapely as sh

from core.store import Store
from core.tools import ToolError
from experiments.reviewer.process import CASES, EXAMPLE, execute
from experiments.reviewer.replay import read, source
from tools.layout18.repair import service_order
from tools.layout18.revisions import baseline, organize_revision
from tools.reviewer import validate
from tools.reviewer.changes import indoor_stats, requests, verify


@pytest.fixture(scope="module")
def runs():
    return {r["key"]: r for r in read(EXAMPLE)["cases"]}


def intersections(scene):
    staff = [r for r in scene["routes"] if r["role"] == "staff"]
    halls = {r["id"] for r in scene["rooms"] if r["kind"] == "hall"}
    clean = sh.union_all([sh.LineString(t["points"]) for t in scene["routes"] if t["role"] == "logistics"])
    waste = [sh.LineString(t["points"]) for t in scene["routes"] if t["role"] == "waste"]
    return sum(bool(halls.intersection(r["roomIds"])) for r in staff), sum(t.intersects(clean) for t in waste)


def test_all_trials_use_real_indoor_paths_and_preserve_destinations(runs):
    assert set(runs) == set(CASES)
    assert sum(len(r["requests"]) for r in runs.values()) == 31
    for run in runs.values():
        pair = validate(run["pair"])
        a, b = pair["before"], pair["after"]
        assert a["planId"] != b["planId"]
        assert sorted(r["id"] for r in a["rooms"]) == sorted(k for step in run["steps"] for k in step["rooms"])
        assert not pair["comparison"]["rooms"]["removed"]
        assert len(pair["comparison"]["rooms"]["added"]) == 2
        assert not pair["comparison"]["veto"]
        assert run["requests"] == requests(a)
        assert verify(a, b, run["requests"]) == run["recheck"]
        assert run["recheck"]["status"] == "resolved"
        assert all(row["status"] == "resolved" for row in run["recheck"]["checks"])
        assert 1 <= len(run["trials"]) <= 3
        assert sum(t["selected"] for t in run["trials"]) == 1
        assert intersections(a) == (4, a["metrics"]["clean_pairs"])
        assert intersections(b) == (0, 0)
        assert indoor_stats(a)["patient"]["meanM"] < a["metrics"]["total"]
        for i, scene in enumerate([a, b]):
            assert indoor_stats(scene) == run["flows"][i]
            entries = {e["id"]: e for e in scene["entries"]}
            for t in scene["routes"]:
                assert abs(sh.LineString(t["points"]).length - t["indoorM"]) < .001
                for j in (0, -1):
                    e = entries.get(t["stops"][j])
                    if e:
                        assert dist(e["points"][-1], t["points"][j]) < .00001
                        assert e["doorId"] == t["doorIds"][j]
    assert runs["Large"]["trials"][1]["ok"] is False
    assert runs["Diagonal"]["trials"][1]["through"][0]["target"] == "brief:R031:1"
    assert any(t.get("junction") for t in runs["Diagonal"]["edits"])


def test_evidence_coverage_and_new_conflicts(runs):
    run = runs["Medium"]
    a, b = run["pair"]["before"], run["pair"]["after"]
    changed = deepcopy(run["requests"])
    changed[0]["evidence"]["routeIds"] = ["staff/9"]
    with pytest.raises(ValueError, match="stale_review"):
        verify(a, b, changed)
    with pytest.raises(ValueError, match="coverage"):
        verify(a, b | {"routes": b["routes"][1:]}, run["requests"])
    with pytest.raises(ValueError, match="commission"):
        verify(a, runs["Large"]["pair"]["after"], run["requests"])
    assert verify(b, a, [])["new"] == [q["evidence"]["finding"] for q in run["requests"]]
    assert verify(a, a, run["requests"])["open"] == 5


@pytest.mark.parametrize("key", ["Fork", "Trap"])
def test_shared_discharge_cannot_be_fixed_by_mirroring_one_local_bank(key):
    original, _, _, _ = source("study-" + key)
    rooms = {r["id"]: r for r in original["plan"]["rooms"]}
    waste = next(t for t in original["review"]["journeys"]["routes"]["waste"]
                 if rooms[t["target"]]["group"] == "儿科")
    entry = original["clearance"]["entries"][waste["stops"][-1]]
    door = next(d for d in original["plan"]["doors"] if d["id"] == entry["door"])
    assert rooms[waste["target"]]["via"] == "儿科:rail"
    assert door["spaces"][0] == "骨科:rail"
    saved = deepcopy(rooms)
    with pytest.raises(ValueError, match="nonlocal_discharge"):
        service_order(rooms, waste["target"], door)
    assert rooms == saved


def test_specialist_receipts_and_stale_review_rejection(tmp_path, runs):
    record = execute("Medium", tmp_path)
    published = read(tmp_path / "Medium.json")
    assert published == runs["Medium"]
    assert [r["agent"] for r in record["receipts"]] == [
        "layout", "reviewer", "topology", "layout", "layout", "reviewer"
    ]
    store = Store(tmp_path / "Medium.sqlite3")
    first, stale, _ = store.read_revision("review", 1)
    assert stale
    latest = store.read(["review", "organization", "study"])
    assert first["verdict"] == "revise"
    assert latest["review"][1]["verdict"] == "accept"
    assert {q["suggested_agent"] for q in first["metrics"]["requests"]} == {"topology", "layout"}
    assert latest["study"][1]["plans"][0]["parent"] == first["selected"]
    with pytest.raises(ToolError, match="当前退回版本"):
        organize_revision({"repair_review": 1}, store.read)
    with pytest.raises(ToolError, match="版本已变动"):
        baseline(store.read, latest["study"][1]["sources"], latest["organization"][1]["options"]["repair"])
