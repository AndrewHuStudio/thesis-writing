import pytest

from experiments.layout05_diagnostics import ARCHIVE, COMPOUND, challenge, read
from tools.layout_quality import permitted_routes


@pytest.mark.parametrize("suffix", [COMPOUND, "另需独立的洁净专用流线。"])
def test_room_schedule_does_not_discharge_other_text(suffix):
    result, _, _ = challenge(suffix=suffix)
    assert not result["summary"]["eligible"]
    assert any(c == "unverified_text" for c, _ in result["summary"]["blocks"])


def test_transit_is_not_a_service_destination():
    result, state, _ = challenge(
        assignment=True, review=read(ARCHIVE.parent / "layout05/reviews.json")["feedback"]
    )
    assert result["summary"]["eligible"]
    topology = state["spatial_topology"][1]
    audit = result["audit"]
    assert audit["status"] == "passed"
    assert permitted_routes(topology, audit, set()) == []
    assert permitted_routes(topology, audit, {"topology:C_corridor:1"})
    audit["openings"] = [
        d for d in audit["openings"] if "topology:E_entry:1" not in (d["from_id"], d["to_id"])
    ]
    assert "topology:C_corridor:1" in permitted_routes(topology, audit, set())


def test_old_approval_cannot_be_replayed_for_a_changed_requirement():
    review = read(ARCHIVE.parent / "layout05/reviews.json")["feedback"]
    assert challenge(review=review)[0]["summary"]["eligible"]
    assert not challenge(review=review, suffix=COMPOUND)[0]["summary"]["eligible"]
    assert not challenge(mapping=False, review=review)[0]["summary"]["eligible"]


def test_unassigned_rooms_cannot_be_relabelled_as_transit():
    _, sources, _ = challenge(assignment=True)
    audit = challenge(assignment=True)[0]["audit"]
    assignment = audit["entrances"]["assignments"][0]
    key = "brief:R_store:1"
    assignment["reached_ids"].remove(key)
    assignment["transit_ids"].append(key)
    assert key in permitted_routes(sources["spatial_topology"][1], audit, set())


from experiments.layout05_cases import program
from experiments.layout05_scale import run


def test_balanced_banks_publish_from_both_corridor_faces(tmp_path):
    case = program(20, "B")
    before = run(tmp_path / "before", case, "spine")
    assert before["status"] == "geometry_failed" and before["outside_m2"] > 0
    after = run(tmp_path / "after", case, "balanced")
    assert after["status"] == "published" and after["outside_m2"] == 0
    assert after["direct"] == [19, 19] and after["journey"]["lengths_m"]["n"] == 10


def test_local_shortfall_cannot_be_filled_by_spare_seats_elsewhere(tmp_path):
    case = program(20, "A", "two_units")
    good = run(tmp_path / "unit", case, "spine")
    assert good["status"] == "published"
    case["project"]["waiting_units"][0]["minimum_seats"] = 10
    bad = run(tmp_path / "short", case, "spine")
    assert bad["status"] == "checks_blocked"
    assert any(code == "unit_capacity" for code, _ in bad["blocks"])
    assert sum(x["seats"] for x in bad["waiting"].values()) >= 14
    case["project"]["waiting_units"][1]["serves"] = ["consult"]
    assert run(tmp_path / "duplicate", case, "spine")["status"] == "missing_input"
