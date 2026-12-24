"""Replay recorded real and offline trials with a common frozen schedule. Never feed controls back to live."""

import json
from collections import Counter

from core.store import Store
from experiments.coordination.results import evaluate
from experiments.coordination.results import study as prior
from experiments.spatial.sites import frozen
from layout_engine.public_space import read_design
from layout_engine.skeleton import check_program
from layout_engine.validation import fingerprint
from tools.architect import catalogue, retain_options, targets
from tools.group_brief import BRIEF, ORG, PROJECT, STUDY
from tools.group_design import handoff
from tools.spatial_advice import audit

from .live import DATA, project


def source(k, label):
    path = DATA / label
    db = Store(path / (k + ".sqlite3"))
    p = project(k)
    assert db.read([PROJECT])[PROJECT][1] == p
    assert json.loads((path / (k + ".input")).read_bytes())["sha"] == fingerprint(frozen(k))
    b = db.read([BRIEF])[BRIEF][1]
    assert b["problem"] == p and b["waiting"] == p["seats"]
    o = db.read([ORG])[ORG][1]["intent"]
    assert b["programme"] == o["programme"]
    result = json.loads((path / (k + ".result")).read_bytes())
    events = [json.loads(x) for x in (path / (k + ".events")).read_bytes().splitlines() if x.startswith(b"{")]
    resumed = path / (k + "-resume.result")
    if resumed.exists():
        continuation = json.loads(resumed.read_bytes())
        assert continuation["task_id"] == result["task_id"] and result["stop_reason"] == "task_budget"
        events.extend(
            json.loads(x)
            for x in resumed.with_suffix(".events").read_bytes().splitlines()
            if x.startswith(b"{")
        )
        result = continuation
    report = {
        "batch": label,
        "budget": result["budget"],
        "actions": [
            [x["agent"], x["receipt"]["tool"]]
            for x in events
            if x["kind"] == "tool_result" and x["receipt"]["ok"] and "ground" in x["receipt"]["tool"]
        ],
        "status": result["status"],
        "stop": result["stop_reason"],
        "model": result["model"],
        "requests": dict(Counter(x["agent"] for x in events if x["kind"] == "model_request")),
        "input": fingerprint(frozen(k)),
        "brief": b["programme"],
        "prediction_used": bool(b["prediction"]),
        "organization_revision": db.read([ORG])[ORG][0],
        "studies": db.read([STUDY])[STUDY][0],
    }
    return db, o, report


def summary(x):
    p, o, plan, check = [x[i] for i in ("p", "org", "plan", "check")]
    m = x["proof"]["movement"]
    return {
        **x["metrics"],
        **read_design(p, o, plan, check),
        "journeys": x["usage"]["journeys"],
        "count": len(x["routes"]),
        "rooms": len(p["rooms"]),
        "columns": x["proof"]["columns"],
        "crossing_pairs": m["waste_patient_pairs"],
        "coincident_m": m["shared_unique_m"],
        "id": check["plan_id"],
        "work_doors": x["proof"]["links"]["work"],
        "gates": plan["entries"],
    }


def verify(k, baseline, trial, o):
    targets(baseline, o)
    assert baseline["programme"] == o["programme"] and not trial["errors"]
    p = project(k)
    check_program(p, o)
    catalogue(p, o)
    info = evaluate(k, trial, o)
    assert {r["id"] for r in info["routes"]} == {t["id"] for t in p["trips"]}
    assert not info["proof"]["columns"]["door_hits"]
    assert len(info["plan"]["entries"]) == len(
        {d["b"] for d in info["plan"]["doors"] if d["kind"] == "entry"}
    )
    return info


def actual_run(k, group):
    db, o, meta = source(k, "D5" if k == "S" else "D6")
    assert meta["status"] == "completed" and meta["prediction_used"]
    assert {"analyst", "topology", "layout", "lead"} == {a for a, t in meta["actions"]}
    verified = handoff(db)["floor"]
    delivery = verified["delivery"]
    meta["delivery"] = delivery
    assert verified["intent"] == o

    def record(name, n, index):
        study = db.read_revision(STUDY, n)[0]
        trial = study["trials"][index - 1]
        group[name] = verify(k, o, trial, study["intent"])
        return study

    latest = record("live", delivery["study_revision"], delivery["candidate"])
    assert group["live"]["check"]["plan_id"] == delivery["geometry_sha256"]
    assert not group["live"]["proof"]["mismatches"]
    for variant in ["closed", "Doors0", "Scale0"] if k == "L" else ["closed"]:
        data = json.loads((DATA / f"{variant}{k}.json").read_bytes())
        if variant == "closed":
            assert data["intent"] == o and data["attempts"][0]["prior"] == delivery["geometry_sha256"]
        item = verify(k, o, data["trial"], data["intent"])
        assert item["metrics"]["unassigned_m2"] == 0 and not item["proof"]["mismatches"]
        group[variant] = item
    if k == "L":
        assert group["closed"]["plan"]["boxes"] == group["Doors0"]["plan"]["boxes"]
    f = db.read([BRIEF])[BRIEF][1]["prediction"]
    assert f == json.loads((DATA / f"GCN{k}.json").read_bytes())
    meta["candidate_count"] = len(f["candidates"])
    advice = latest["evaluations"][delivery["candidate"] - 1]["advice"]
    meta["advice"] = advice
    for r in advice:
        assert {a: r[a] for a in ("pair", "decision", "realized")} in [
            {**x, "pair": list(x["pair"])} for x in audit(f, o, verified["plan"])
        ]
    if k == "S":
        record("local", 3, 1)
        record("initial", 1, 4)
        assert (
            db.read_revision(STUDY, 3)[0]["trials"][0]["attempts"][0]["prior"]
            == group["initial"]["check"]["plan_id"]
        )
        extra, org, meta["supplement"] = source(k, "D7")
        picked = handoff(extra)["floor"]["delivery"]
        source_row = extra.read_revision(STUDY, picked["study_revision"])[0]["trials"][
            picked["candidate"] - 1
        ]
        group["missed"] = verify(k, org, source_row, org)
        replay = json.loads((DATA / "split-clear.json").read_bytes())
        coordinated = next(t for t in replay if t.get("coordinated_from"))
        base = replay[coordinated["coordinated_from"] - 1]
        assert base["control"] == extra.read_revision(STUDY, 1)[0]["trials"][1]["control"]
        group["reserved"] = verify(k, org, coordinated, org)
        assert group["missed"]["proof"]["mismatches"]["split:全科"]["target"] == "W1"
        assert not group["reserved"]["proof"]["mismatches"]
        assert group["reserved"]["metrics"]["unassigned_m2"] == 0
    if k == "M":
        earlier = record("initial", 1, 3)
        assert latest["sources"] == earlier["sources"]
        rows = [t for t in latest["trials"] if not t.get("retained")]
        retain_options(rows, earlier, 1)
        meta["retention_replay"] = [t.get("retained") for t in rows if t.get("retained")]
        assert [1, 3] in meta["retention_replay"]
    return meta


def cases(k):
    label = "D2" if k == "L" else "D3"
    db, base, provenance = source(k, label)
    result = {}
    if k == "L":
        assert provenance["status"] == "completed"
        floor = handoff(db)["floor"]
        pick = floor["delivery"]
        s = db.read_revision(STUDY, pick["study_revision"])[0]
        assert floor["intent"] == base and pick["candidate"] == 5
        for i, row in enumerate(s["trials"], 1):
            if not row["errors"]:
                result[f"real{i}"] = verify(k, base, row, base)
        cleaned = json.loads((DATA / "D2L-offline.json").read_bytes())["selected"]
        result["cleaned"] = verify(k, base, cleaned, base)
    for tag in {
        "L": ["Lock94", "R3", "R0"],
        "M": ["O8B", "O10", "V5", "W0", "V6"],
        "S": ["O4B", "RX", "W0", "RXB"],
    }[k]:
        value = json.loads((DATA / f"{tag}{k}.json").read_bytes())
        result[tag] = verify(k, base, value["trial"], value["intent"])
    if k == "M":
        # An additional paired test with the east family access. The original run remains unchanged.
        assert base["entries"] == {}
        for tag in ("V6", "W0", "O10"):
            value = json.loads((DATA / f"C{tag}M.json").read_bytes())
            assert value["intent"] == result[tag]["org"] | {"entries": {"儿科": "C"}}
            pair = verify(k, base | {"entries": {"儿科": "C"}}, value["trial"], value["intent"])
            assert result[tag]["plan"]["boxes"] == pair["plan"]["boxes"]
            assert pair["plan"]["entries"]["split:儿科"]["space"] == "W3"
            result["C" + tag] = pair
    latest = result[{"L": "R0", "M": "CV6", "S": "RXB"}[k]]
    assert not latest["proof"]["mismatches"]
    assert latest["metrics"]["unassigned_m2"] == 0
    before = result[{"L": "R3", "M": "CW0", "S": "W0"}[k]]
    assert before["plan"]["boxes"] == latest["plan"]["boxes"]
    actual = actual_run(k, result)
    if k == "L":
        latest = result["Scale0"]
    result["final"] = latest
    # Historical drawings are an explicit post-hoc measurement only.
    _, _, trial, floor = prior("C8" if k == "L" else "C7", k)
    result["reference"] = evaluate(k, trial, floor["intent"])
    forecast = json.loads((DATA / f"GCN{k}.json").read_bytes())
    assert forecast["model"] == "GCN" and forecast["seed"] == 20261207
    relations = audit(forecast, latest["org"], latest["plan"])
    evidence = {key: forecast[key] for key in ("model", "checkpoint_sha256", "seed", "epoch", "input_sha256")}
    evidence.update(total=len(relations), coinciding=sum(r["realized"] for r in relations))
    return result, {
        "agent": actual,
        "run": provenance,
        "posthoc_gcn": evidence,
        "plans": {n: summary(x) for n, x in result.items()},
    }


def collect():
    plans, results = {}, {}
    for k in "LMS":
        plans[k], results[k] = cases(k)
    (DATA / "review.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), "utf8")
    return plans


if __name__ == "__main__":
    for k, values in collect().items():
        for name, x in values.items():
            s = summary(x)
            print(
                k,
                name,
                s["centres_min_net"]["FOY"],
                s["hall_axes"],
                s["patient_m"],
                s["work_via_wait"],
                s["shared_pairs"],
                s["crossing_pairs"],
                s["steps"],
            )
