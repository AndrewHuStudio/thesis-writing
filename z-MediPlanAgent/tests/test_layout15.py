from copy import deepcopy

import pytest

from experiments.layout12.commissions import questions, request
from experiments.layout14.draw_dims import measurements
from tools.layout15.generate import generate
from tools.layout15.measure import assess, schedule, straight
from tools.layout15.program import prepare, profiles


def test_schedule_is_conditional_and_backed_by_observations():
    base = request("small", 2, 6)
    before = deepcopy(base)
    c = prepare(base)
    assert base == before
    items = c["schedule"]
    assert all(r["count"] == 1 for r in items)
    assert {r["use"] for r in items} >= {
        "dispensing",
        "medicine_store",
        "ordinary",
        "specialist",
        "weak_current",
    }
    assert not any(r["use"] == "draw" for r in items)
    expanded = prepare(request("big", 6, 8))
    assert {r["use"] for r in expanded["schedule"]} >= {"draw", "duty", "equipment", "expert", "linen"}
    assert all(r["basis"]["n"] > 0 for r in expanded["schedule"])
    assert not any(r["kind"] == "pharmacy" for r in prepare(base | {"pharmacy": False})["schedule"])
    with pytest.raises(ValueError):
        prepare(base | {"schedule": []})


def test_only_supported_inputs_are_replanned():
    with pytest.raises(ValueError):
        prepare(request("X", 2, 6) | {"room_area": -10, "departments": {"A": 0}})


@pytest.fixture(scope="module")
def standard():
    result = generate(questions()["Base"], pitches=(8.4,))
    assert result["ok"], result["issues"]
    return result


def test_training_partition_and_sparse_fallback():
    ref = profiles()
    for group in ("kinds", "labels"):
        for t in ref[group].values():
            assert all(ref["partition"][key] == "train" for key in t["plans"])
    assert len(ref["annotations"]) == 110 and len(ref["metric_plans"]) == 7
    c = prepare(request("high", 5, 8))
    for s in c["schedule"]:
        if s["use"] == "expert":
            assert s["basis"]["source"] == "kinds/consultation"
        if s["use"] == "linen":
            assert s["basis"]["source"] == "kinds/storage"


def test_same_pitch_control_changes_final_geometry(standard):
    control = generate(questions()["Base"], pitches=(8.4,), empirical=False)
    assert control["ok"]
    s, v = [schedule(r["plan"])["rooms"] for r in (standard, control)]
    assert s.keys() == v.keys()
    assert sum(r["m"] != v[k]["m"] for k, r in s.items() if r["kind"] == "consultation") >= 3
    a = assess(standard["plan"])
    med = a["median_m2"]
    assert med["weak_current"] < med["ordinary"] < med["specialist"] < med["dispensing"]
    assert a["distinct_consult"] >= 4 and a["clinic_share"] < 0.50
    assert med["waiting"] > med["ordinary"] * 1.5


def test_windows_supply_waiting_and_routes(standard):
    p = standard["plan"]
    ids = {r.get("use"): r["id"] for r in p["rooms"]}
    assert any(
        d["kind"] == "window" and set(d["spaces"]) == {ids["dispensing"], ids["counter"]} for d in p["doors"]
    )
    assert any(d["kind"] == "window" and set(d["spaces"]) == {"lobby", ids["counter"]} for d in p["doors"])
    assert all(r["zone"] == "back" for r in p["rooms"] if r.get("sector") in ("store", "rear"))
    assert standard["clearance"]["ok"] and standard["check"]["ok"]
    assert not standard["clearance"]["square_post_hits"]
    assert p["metrics"]["lobby_usable"] and p["metrics"]["same_wait"] == 12
    forbidden = {r["id"] for r in p["rooms"] if r.get("zone") == "back"}
    assert all(forbidden.isdisjoint(t["rooms"]) for t in standard["report"]["routes"]["full"])


def test_dimensions_follow_final_faces_and_column_losses(standard):
    p = standard["plan"]
    measurement = measurements(p)
    data = schedule(p)
    for r in p["rooms"]:
        x, y, u, v = r["clear"]
        key = r["id"]
        assert measurement["room_mm"][key] == [str(round((u - x) * 1000)), str(round((v - y) * 1000))]
        assert data["rooms"][key]["sqm"] == pytest.approx(measurement["room_usable_m2"][key])
    assert sum(r["net"] for r in p["rooms"]) - sum(r["sqm"] for r in data["rooms"].values()) > 0
    assert len(data["units"]) == 2
    assert straight(p)["m"] < max(map(int, measurement["outside_mm"])) / 1000 * 0.81
    changed = deepcopy(p)
    changed["rooms"][0]["target"] = 123456
    assert schedule(changed) == data


def test_failed_capacity_does_not_return_unreviewed_solution():
    r = generate(questions()["Base"], pitches=())
    assert not r["ok"] and r["plan"] is None


def test_single_dept_does_not_need_a_second_frontage():
    result = generate(questions()["Small"], pitches=(8.4,))
    assert result["ok"]
    plan = result["plan"]
    assert not any(r["id"] in {"pickup", "drugrail", "work"} for r in plan["rooms"])
    assert any(r.get("use") == "weak_current" and r.get("zone") == "back" for r in plan["rooms"])
    assert plan["metrics"]["lobby_usable"] and plan["metrics"]["clinics"] == 3


def test_linked_approach_is_a_design_choice_not_a_brief_edit():
    raw = questions()["Mixed"]
    brief = prepare(raw)
    result = generate(raw, form="linked", pitches=(8.4,))
    assert result["ok"]
    assert result["plan"]["project"] == result["case"]["project"] == brief["project"]
    assert result["report"]["metrics"]["waste_public"] == 0


def test_sparse_sheet_recomputes_external_dimensions_and_has_disjoint_labels(standard):
    from itertools import combinations

    import pymupdf as pdf

    from experiments.layout15.draw import issue_sheet

    plan = standard["plan"]
    with pdf.open() as doc:
        result = issue_sheet(doc, plan, "门诊首层平面", "01", "单位为毫米")
        text = doc[0].get_text()
        assert all(z in text for z in measurements(plan)["outside_mm"])
    labels = result["labels"]
    measured = {k for k, item in labels.items() if any("×" in s for s in item["lines"])}
    assert {"lobby", "windlock", "pickup"} <= measured and len(measured) < len(labels) / 2
    assert all(
        not pdf.Rect(a["box"]).intersects(pdf.Rect(b["box"])) for a, b in combinations(labels.values(), 2)
    )


def test_research_roles_keep_separate_write_permissions(tmp_path):
    from core.store import Store
    from tools.layout15.agents import bundle

    store = Store(tmp_path / "test.sqlite3")
    store.seed({"project": questions()["Base"]})
    rt = bundle(None, store)
    assert "select_plan" not in rt.agents["reviewer"].tools
    assert "assess_plan" not in rt.agents["layout"].tools
    assert "linked" in rt.tools["organize_care"].parameters["properties"]["forms"]["items"]["enum"]
