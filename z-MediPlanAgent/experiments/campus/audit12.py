"""Verify only closed application databases, completion references and CLI handoffs."""

from contextlib import closing
from copy import deepcopy
import json, sqlite3, sys
import networkx as nx
from core.tools import ToolError
from agents.brief_design import choose
from agents.scale_design import usage
from layout_engine.validation import fingerprint, measure, geometry_id
from layout_engine.form_intent import public_network
from layout_engine.floor_concept import failures
from layout_engine.joint_search import operations
from layout_engine.brief_grid import exterior
from .delivery12 import W, BRIEF, ORG, STUDY, FLOOR, ALL, PROJECT, read, save, log


def lines(f):
    return [json.loads(l) for l in f.read_text(encoding="utf8").splitlines() if l.startswith("{")]


def history(folder):
    db = folder / "project.sqlite3"
    assert not db.with_name(db.name + "-wal").exists()
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as con:
        assert con.execute("pragma quick_check").fetchone()[0] == "ok"
        return {
            (k, n): (json.loads(v), bool(stale))
            for k, n, v, stale in con.execute("select key,revision,value,stale from artifact_revisions")
        }


def negatives(h, n):
    # Read-only corruptions never enter a write path. Reconstruct the original pre-selection view.
    records = {k: (max(j for s, j in h if s == k), None) for k, j in h if k != FLOOR}
    records = {k: (v, h[k, v][0]) for k, (v, _) in records.items()}
    request = dict(study_revision=n, expected_revision=0, candidate=1, decision="检查当前来源")
    results = {}

    def expect(label, key, alter=None, **args):
        local = deepcopy(records)
        if alter:
            alter(local[STUDY][1])
        try:
            choose(request | args, lambda keys: {k: local.get(k, (0, None)) for k in keys})
        except ToolError as exc:
            assert exc.code == key, (exc, key)
            results[label] = exc.code
        else:
            raise AssertionError(label)

    expect("unknown", "invalid_candidate", candidate=2)
    expect("unrelated", "binding", lambda s: s["intent"].update(binding="alien"))
    expect("not_current", "revision_mismatch", study_revision=1 if n == 2 else 2)
    expect("tampered_audit", "measurement", lambda s: s["trials"][0]["check"].update(plan_id="changed"))
    expect("tampered_geometry", "changed_geometry", lambda s: s["trials"][0]["plan"].update(columns=[]))
    return results


def audit(label):
    f = W / label
    h = history(f)
    n = 2 if label.startswith("tree") else 1
    snap = read(f / "inspect.json")
    ret = lines(f / ("resume.json" if n == 2 else "start.json"))[-1]
    out = read(f / "handoff.json")
    assert ret["status"] == snap["status"] == "completed" and not snap["pending_nodes"]
    assert ret["task_id"] == snap["task_id"] and ret["completion"] == snap["completion_result"]
    assert ret["delivery"] == snap["delivery"] == dict(current=True, revision=1)
    assert ret["handoff_details"] == snap["handoff_details"] and ret["budget"]["used"] <= 68
    assert set(h) == {(PROJECT, 1), (BRIEF, 1), (FLOOR, 1)} | {
        (s, j) for s in (ORG, STUDY) for j in range(1, n + 1)
    }
    for k, j in ((PROJECT, 1), (BRIEF, 1), (ORG, n), (STUDY, n), (FLOOR, 1)):
        assert not h[k, j][1]
    b = h[BRIEF, 1][0]
    p = b["problem"]
    version = read(W / "version.json")
    assert fingerprint(b) == version["current"]
    expected = read(W / "expected.json")
    assert fingerprint(h[PROJECT, 1][0]) == expected["project"] and "rooms" not in h[PROJECT, 1][0]
    assert (
        fingerprint(b["prediction"]) == expected["prior"] and fingerprint(p["rooms"]) == expected["rooms"]
    )
    assert fingerprint(p["trips"][:9]) == version["original9"] and p["trips"][9:] == version["extra_trips"]
    org = h[ORG, n][0]
    i = org["intent"]
    study = h[STUDY, n][0]
    assert len(study["trials"]) == 1
    t = study["trials"][0]
    floor = h[FLOOR, 1][0]
    assert out["floor_revision"] == 1 and floor == out["floor"]
    assert study["sources"] == floor["sources"] == {PROJECT: 1, BRIEF: 1, ORG: n}
    assert not t["errors"] and study["intent"] == floor["intent"]
    assert fingerprint({k: v for k, v in i.items() if k != "binding"}) == i["binding"]
    sol = study["search"][0]["solver"]
    receipt = floor["delivery"]
    assert (
        receipt["concept_binding"]
        == i["binding"]
        == study["intent"]["binding"]
        == sol["contacts"]["policy"]["binding"]
    )
    assert receipt["candidate"] == 1 and receipt["study_revision"] == n
    assert receipt["commission"] == expected["project"] and receipt["room_register"] == expected["rooms"]
    assert receipt["prior_receipt"] == i["prior_receipt"]
    z = floor["plan"]
    g = floor["intent"]["graph"]
    assert z == t["plan"] and g == org["graph_preview"]["graph"] == sol["compiled"]
    assert set(p["rooms"]) <= set(z["boxes"]) and len(p["rooms"]) == 86
    ck = measure(p, floor["intent"], z)
    assert ck == t["check"] == out["check"] and not ck["errors"] and len(ck["legs"]) == 12
    assert (
        ck["plan_id"] == geometry_id(z) == receipt["geometry_sha256"] == ret["handoff_details"]["plan_id"]
    )
    assert receipt["assessment_sha256"] == fingerprint(ck)
    assert ret["completion"] == dict(
        artifact=dict(key=FLOOR, revision=1), sources=floor["sources"], **receipt
    )
    assert usage(ck, p, b) == t["usage_scope"]
    assert not list(failures(floor["intent"]["concept"], z, g))
    ops = operations(p, floor["intent"], z, ck)
    assert not ops["issues"] and not ops["entry"]["review"] and not exterior(p, z, i)["alerts"]
    net = public_network(g)
    doors = nx.Graph(
        [
            (v["a"], v["b"])
            for v in z["doors"]
            if v["a"] in net
            and v["b"] in net
            and "patient" in v["roles"]
            and v["kind"] in ("door", "open")
            and v["id"] in ck["verified"]
        ]
    )
    assert {frozenset(e) for e in doors.edges} == {
        frozenset(e) for e in i["building"]["structure"]["routes"]
    }
    assert len(z["courts"]) == int(n == 1)
    if z["courts"]:
        assert not z["courts"][0]["accessible"]
    chain = [
        (e["agent"], e["tool"], e["artifact"]["key"], e["artifact"]["revision"])
        for e in snap["evidence"]
        if e.get("artifact")
    ]
    need = [("analyst", "program_ground_floor", BRIEF, 1)]
    for j in range(1, n + 1):
        need.extend(
            [("topology", "organize_ground_floor", ORG, j), ("layout", "study_ground_floor", STUDY, j)]
        )
    need.append(("lead", "select_ground_floor", FLOOR, 1))
    assert chain == need, (chain, need)
    priors = [v for v in snap["evidence"] if v["tool"] == "consult_access"]
    assert len(priors) == n and all(e["receipt"]["ok"] and e["agent"] == "topology" for e in priors)
    assert fingerprint(priors[-1]["receipt"]["data"]) == receipt["prior_receipt"]
    assert len(priors[-1]["receipt"]["data"]["candidates"]) == 88
    calls = lines(f / "calls.jsonl")
    assert [x["action"] for x in calls].count("select_ground_floor") == 1
    assert all("select_ground_floor" not in x["allowed"] for x in calls if x["task"] != "ground_delivery")
    feedback = {}
    if n == 2:
        first = h[STUDY, 1][0]
        assert h[STUDY, 1][1] and first["trials"][0]["errors"] and not first["trials"][0].get("plan")
        feedback = first["response"][0]["feedback"]["structure"]
        ack = dict(organization=1, study=1, receipt=fingerprint(first["response"]))
        assert ack == i["respond_to"]
        original = deepcopy(h[ORG, 1][0]["intent"]["building"])
        before = original["structure"]["depth"][0]
        assert before["bays"] == 0.375 and feedback["status"] == "INFEASIBLE"
        before["bays"] = 3
        assert original == i["building"]
        pending = read(f / "pending.json")
        assert pending["task_id"] == ret["task_id"] and pending["pending_nodes"] == ["choose"]
        assert pending["delivery"] == dict(current=False) and pending["status"] == "running"
        assert pending["evidence"] == snap["evidence"]
        assert [c["action"] for c in calls if c["phase"] == "resume"] == ["finish"]
    return dict(
        label=label,
        task=ret["task_id"],
        chain=chain,
        actions=len(calls),
        steps=ret["budget"],
        calls_kb=round(sum(v["bytes"] for v in calls) / 1000, 1),
        rooms=len(p["rooms"]),
        usage=t["usage_scope"],
        seconds=t["seconds"],
        clinical=study.get("clinical_review", []),
        site=exterior(p, z, i),
        delivery=receipt,
        feedback=feedback,
        negatives=negatives(h, n),
        public_paths=list(nx.all_simple_paths(doors, "MAIN", "CLIN")),
        full_plan=fingerprint(z),
        frequency=sol["contacts"]["choice"]["after"],
        prior=i["selection"],
        check=ck["plan_id"],
        area=ck["footprint"],
        trips=list(ck["legs"]),
        public_net=round(sum(ck["areas"][k] for k in net), 2),
    )


def verify(label):
    r = audit(label)
    save(W / label / "verified.json", r)
    log(
        f"{label} 独立复核。候选、正式回执、inspect、handoff 与只读库均绑定 {r['check'][:20]}。12 条行程，负例 {r['negatives']}。"
    )


if __name__ == "__main__":
    for k in sys.argv[1:]:
        verify(k)
