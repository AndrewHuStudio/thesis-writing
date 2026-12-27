"""Offline acceptance checks against the actual registered receipts and frozen inputs."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import json
import sqlite3

import pytest

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1]
PREVIOUS = HERE.parent / "codex-group-joint-1226"
CHECKS = HERE / "checkpoints"
RUNS = APP / "workspace/acceptance" / HERE.name


def load(path):
    return json.loads(path.read_bytes())


def frozen(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        return {k: (r, json.loads(v)) for k, r, v in db.execute("SELECT key,revision,value FROM project_state")}


def digest(item, compact=False):
    style = {"separators": (",", ":")} if compact else {}
    return sha256(json.dumps(item, sort_keys=True, ensure_ascii=False, allow_nan=False, **style).encode()).hexdigest()


def test_v11_protected_files_and_archived_readback_are_byte_identical():
    # Fingerprints only. Never deserialize the archived floor geometry into this experiment.
    reference = load(PREVIOUS / "v11-readback.json")["input_sha256"]
    assert len(reference) == 6
    for relative, expected in reference.items():
        assert sha256((APP / relative).read_bytes()).hexdigest() == expected, relative


@pytest.mark.parametrize("n,turns,received", [(193, 2, 8), (80, 5, 15), (46, 10, 30)])
def test_control_reproduces_previous_full_floor_status(n, turns, received):
    key = f"first-control-{n}"
    control = load(CHECKS / f"{key}.json")
    previous = load(PREVIOUS / f"checkpoints/study-control-{n}-new.json")
    assert control["input_sha256"] == previous["input_sha256"]
    assert control["status"] == previous["status"] == {"REGIONAL_MACRO_UNKNOWN": turns}
    assert control["plan"] is previous["plan"] is False
    assert control["floor_errors"] == previous["floor_errors"]
    study = load(RUNS / key / "study.json")
    searches = [study["geometry_trial"]["search"]] if n == 193 else [s["solver"] for s in study["search"]]
    events = [event for search in searches for event in search["events"]]
    assert sum(e["position"]["partition"]["verified_regions"] for e in events) == received


@pytest.mark.parametrize("n", [193, 80, 46])
def test_only_the_staff_network_may_change_in_the_registered_handoff(n):
    previous = load(PREVIOUS / f"checkpoints/study-control-{n}-new.json")
    reference = load(PREVIOUS / f"paired/{n}-group.json")
    assert (CHECKS / f"first-control-{n}.json").is_file()
    for path in sorted(CHECKS.glob(f"*-{n}.json")):
        receipt = load(path)
        if "baseline_input_sha256" not in receipt:
            continue
        target = RUNS / path.stem
        assert receipt["original"] == reference["source_hash"]
        assert receipt["baseline_input_sha256"] == previous["input_sha256"]
        assert receipt["control"] == previous["control"]
        assert receipt["model"] == previous["model"]
        assert receipt["seed"] == previous["seed"]
        assert Counter(r["status"] for r in receipt["rounds"]) == receipt["status"]
        scheduled = frozen(RUNS / f"first-control-{n}/organize.sqlite3")
        assert frozen(target / "organize.sqlite3") == scheduled
        actual = frozen(target / "layout.sqlite3")
        revision, org = actual.pop("ground_organization")
        assert actual == scheduled and revision == 1
        assert org == load(target / "organization.json")
        study = load(target / "study.json")
        assert study["intent"] == org["intent"]
        trial = study["geometry_trial"] if n == 193 else study["trials"][0]
        assert trial["control"] == receipt["control"]
        assert receipt["plan"] == ("plan" in trial)
        assert trial["errors"] == receipt["errors"]
        intent = org["intent"]
        assert intent.pop("binding") == receipt["topology"] == digest(intent, compact=True)
        network = intent.pop("staff_network", None)
        if network is None:
            assert receipt["staff_network_sha256"] is None
            assert receipt["input_sha256"] == previous["input_sha256"]
        else:
            assert receipt["staff_network_sha256"] == digest(network)
            assert receipt["input_sha256"] != previous["input_sha256"]
        intent["binding"] = previous["topology"]
        assert org == reference["organization"]


@pytest.mark.parametrize("n,run,index,rooms,cuts,clinical", [
    (46, "run6", 1, 16, 33, 4),
    (80, "run10", 0, 17, 36, 2),
])
def test_conditional_floor_serves_each_junction_without_admitting_a_partial_plan(n,run,index,rooms,cuts,clinical):
    case = RUNS / f"secondary{n}-{run}"
    repeat = RUNS / f"secondary{n}-repeat"
    raw = load(case / f"{index}.json")
    item = load(case / f"review-{index}.json")
    check = load(repeat / "review-0.json")
    intent = load(RUNS / f"net-arm-{n}/organization.json")["intent"]
    assert intent["binding"] == raw["binding"]
    network = next(v for v in intent["staff_network"].values() if v["source"] == raw["source"])
    for key in ("summary", "plan", "paths", "faces", "source", "rooms"):
        assert check[key] == item[key], key
    assert (HERE / f"local-{n}.png").read_bytes() == (repeat / "0.png").read_bytes()
    summary = item["summary"]
    assert not summary["floor_pass"] and summary["missing"] == n-rooms
    assert summary["rooms"] == summary["named"] == rooms and not summary["off_target_band"]
    assert summary["shell_m2"] < summary["gross_range"][0]
    assert summary["verified"] == summary["openings"] == summary["paths"]["post_crossings"] == cuts
    assert summary["entries"] == summary["gates_expected"] == len(item["anchors"]) == 4
    assert summary["staff_connected"] and len(summary["staff_nodes"]) == 3
    assert not summary["errors"] and item["geometry"]["setbacks_cover_shell"]
    assert summary["unassigned_m2"] == summary["axis_holes"] == summary["courts"] == 0
    assert summary["paths"]["staff_no_wait"] == summary["paths"]["patient_ordered"] == clinical
    assert summary["min_strip_m"] >= 2.4 and summary["columns"] > 0
    assert summary["diagnostic_grid"] == (n==80)
    assert item["source"]["outside"] and not any(item["source"][k] for k in ("omitted","changed","unexplained"))
    for key, ports in network["nodes"].items():
        face = item["faces"][key]
        assert face["strip_m"] >= face["required_strip_m"]
        actual = {d["id"] for side in face["sides"].values() for d in side["cuts"] if d["verified"]}
        assert actual.intersection(ports), key
    if n == 80:
        window, = [d for d in item["plan"]["doors"] if d["id"] == "L26/RX01"]
        assert window["kind"] == "window" and window["roles"] == ["patient"]
        assert not any(set(nodes) == {"RX01","RX02"} for nodes in item["review"]["access"]["patient"])
