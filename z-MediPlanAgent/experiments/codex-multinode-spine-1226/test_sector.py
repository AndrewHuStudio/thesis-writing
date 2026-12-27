"""Audit the registered four-clinic probe and its independent service sibling."""
from pathlib import Path
from hashlib import sha256
import json

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1] / "workspace/acceptance" / HERE.name


def read(path):
    return json.loads(path.read_bytes())


def verified(name):
    check = read(HERE / "checkpoints" / (name + "-fronts.json"))
    for path, key in ((WORK / check["study"] / "study.json", "study_sha256"),
                      (WORK / check["geometry_receipt"], "receipt_sha256"),
                      (HERE / check["figure"], "figure_sha256")):
        assert sha256(path.read_bytes()).hexdigest() == check[key]
    assert check["used"] <= check["joint_budget"]
    assert not check["full_plan"] and check["full_status"] == "REGIONAL_MACRO_UNKNOWN"
    review = read(WORK / check["geometry_receipt"])
    assert check["summary"] == review["summary"]
    return check, review


def test_whole_budget_and_original_endpoints():
    check, review = verified("sector")
    study = read(WORK / check["study"] / "study.json")
    base = read(WORK / "first-control-193/study.json")
    assert base["compiled"]["problem"] == study["compiled"]["problem"]
    assert check["control"] == base["geometry_trial"]["control"]
    first = study["geometry_trial"]["search"]["events"][0]["position"]
    macro = first["partition"]["joint_macro"]
    audit = macro["frontage_demands"]
    witness = macro["capacity_refinement"]["joint_receivers"]["witness"]
    keys = set(audit["bounds_dm"])
    assert len(keys) == 14 and keys <= witness["state"].keys()
    boxes = [witness["state"][key] for key in keys]
    area = sum((x1-x0)*(y1-y0) for x0,y0,x1,y1 in boxes)
    assert area == 103422 and area <= audit["available_axis_dm2"]
    assert review["geometry"]["openings_by_kind"] == {"door":74, "open":23, "interface":5}
    assert review["geometry"]["verified_cuts"] == 102
    assert review["source"]["verified"] + len(review["source"]["outside"]) == 363
    assert not any(review["source"][key] for key in ("omitted", "changed", "unexplained"))


def test_coincident_faces_remain_blocked():
    check, review = verified("sector")
    pending = check["registered"]["pending"]
    peds = pending["staff_node"]["remaining"]["L77/local4_staff"]
    assert peds["max_clear_m"] < peds["width_m"] <= peds["longest_axis_m"]
    assert pending["staff_node_branch2"]["remaining"]["L29/local1_staff"]["max_clear_m"] == 0
    tasks = [r["rigid"] for host in pending.values() for r in host["remaining"].values() if "rigid" in r]
    assert len(tasks) == 6 and all(t["joint_no_overlap"] == 0 for t in tasks)
    assert all(v["strip_m"] >= v["required_strip_m"] for v in review["faces"].values())
    s = review["summary"]
    assert s["paths"]["staff_no_wait"] == s["paths"]["patient_ordered"] == 32
    assert s["rooms"] == s["named"] == 60 and not s["off_target_band"]
    assert s["diagnostic_grid"] and s["unassigned_m2"] > 1000 and not s["courts"]
    assert not s["floor_pass"] and s["missing"] == 133


def test_window_probe_is_separate():
    case, sibling = verified("counter")
    primary, _ = verified("sector")
    assert primary["study"] != case["study"]
    assert primary["summary"]["paths"]["windows"] == 0
    assert sibling["summary"]["paths"]["windows"] == 2
    assert sibling["summary"]["rooms"] == 21 and not sibling["summary"]["floor_pass"]
