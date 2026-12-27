"""Do not count solver status, room count or changed names as success."""
import json
import os
from copy import deepcopy

from commission import HERE


def read(file):
    return json.loads((HERE/file).read_text(encoding="utf8"))


def test_three_real_designs():
    batch=os.environ.get("FREEDOM_BATCH","accepted")
    if batch=="baseline":
        trial=read("baseline/study.json")["geometry_trial"]
        rows=[trial] if trial and trial.get("plan") else []
        assert len(rows)==3, (trial or {}).get("errors")
    else:
        rows=[read(f"{batch}/{i}/plan.json") for i in range(1,4)]
    frozen=read("frozen.json")["contract"]
    from compare import compare
    from verify import audit_row
    for row in rows:
        assert row["rooms"]==frozen["rooms"]
        assert row["source"]==frozen["source_contract_sha256"]
        assert row["binding"]==read("preflight/registration.json")["binding"]
        assert not row["errors"]
        check=audit_row(row, frozen)
        assert not check["errors"],check["errors"]
        assert set(frozen["rooms"]) <= row["plan"]["boxes"].keys()
        assert row["plan"]["columns"]
        assert all(e["id"] in check["verified"] for e in row["graph"]["relations"] if e["level"]=="must")
    result=compare(rows)
    assert result["passed"]
    assert all(not pair["isomorphic"]["trunk"] for pair in result["pairs"])


def test_source_work_doors():
    batch=os.environ.get("FREEDOM_BATCH","accepted")
    if batch=="baseline":
        graph=read("baseline/study.json")["compiled"]["graph"]
    else:
        graph=read(f"{batch}/1/plan.json")["graph"]
    c=read("frozen.json")["contract"]
    for a,b in c["source"]["local_rules"]["work_doors"]:
        assert any(e["type"]=="door" and {a,b}=={e["a"],e["b"]} and
                   e["roles"]==["staff"] and e["level"]=="must" for e in graph["relations"]), (a,b)


def test_mirror_does_not_count():
    from compare import compare
    r=read("accepted/1/plan.json")
    other=deepcopy(r)
    p=other["plan"]
    p["boxes"]={k:[-u,y,-x,v] for k,(x,y,u,v) in p["boxes"].items()}
    for d in p["doors"]:
        d["point"][0]*=-1
    p["columns"]=[[-x,y] for x,y in p["columns"]]
    assert not compare([r,other])["passed"]


def test_controlled_door_is_not_a_wall():
    from verify import audit_row
    r=read("accepted/1/plan.json")
    c=read("frozen.json")["contract"]
    pair=set(c["source"]["local_rules"]["work_doors"][0])
    r["plan"]["doors"]=[d for d in r["plan"]["doors"] if {d["a"],d["b"]}!=pair]
    assert any("missing door" in e for e in audit_row(r,c)["errors"])


def test_same_start_and_real_effect():
    r=read("counter/results.json")
    assert len({x["initial"] for x in r["out"].values()})==1
    assert len(r["pairs"])==3
    assert all(x["moved_doors"] and x["changed_rectangles"] for x in r["pairs"])
    assert r["out"]["B"]["waiting_door"]<r["out"]["free"]["waiting_door"]
    assert all(not v["issues"] for v in read("access.json").values())
