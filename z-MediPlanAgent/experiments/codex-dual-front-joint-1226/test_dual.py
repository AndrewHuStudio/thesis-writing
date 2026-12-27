import json
from run import HERE


def test_commission_full_domain():
    from dual import propose_floor
    from layout_engine.fit_detail import cuts
    from layout_engine.traffic_review import review
    from layout_engine.site import domain
    from layout_engine.boundaries import enclosure
    source = HERE.parent / "codex-clinical-topology-1226/inputs/193-new-compiled.json"
    d = json.loads(source.read_bytes())
    p = d["problem"]
    ctl = json.loads((HERE / "control/checkpoints/dual-control-193.json").read_bytes())["control"]
    new, pos = propose_floor(d, ctl)
    g = new["graph"]
    assert set(p["rooms"]) <= pos["boxes"].keys() == g["nodes"].keys()
    doors = cuts(g, pos)
    assert len(doors) == 282 + len(new["staff_network"]["connections"])
    assert sum(r["kind"] == "interface" for r in doors) == 5
    assert sum(r["kind"] == "window" for r in doors) == 3
    plan = dict(boxes=pos["boxes"], doors=doors, columns=[], pitch=ctl["pitch"])
    site = dict(size=domain(p).bounds[2:], building=True, holes={}, columns=[])
    check = review(g, new['sizes'], site, plan)
    assert not check["errors"], check["errors"]
    assert enclosure(plan)["shell_m2"] <= p["gross"][1]

def test_isolate_contact_failure_from_the_other_obligations():
    from dual import propose_floor
    from layout_engine.floor_check import envelope
    from layout_engine.fit_detail import cuts
    from layout_engine.role_access_audit import role_errors
    from layout_engine.traffic_review import review
    from layout_engine.site import domain
    from diagnosis import verify
    from domain193 import separation
    d = json.loads((HERE.parent / "codex-clinical-topology-1226/inputs/193-new-compiled.json").read_bytes())
    ctl = json.loads((HERE / "control/checkpoints/dual-control-193.json").read_bytes())["control"]
    new, pos = propose_floor(d, ctl)
    p, g = new["problem"], new["graph"]
    assert pos["status"] == "BLOCKED_DIAGNOSTIC" and "state" not in pos
    assert not separation(d["graph"])["planar"]
    assert not pos["wall"] and pos["area"]
    plan = dict(boxes=pos["boxes"], doors=cuts(g,pos), columns=[], pitch=7.8, reference_pitch=7.8)
    check = review(g,new["sizes"],dict(size=domain(p).bounds[2:],building=True,holes={},columns=[]),plan)
    assert check["errors"] == ["brief/shared_wall/0 wall s3:01 s2:01"]
    assert role_errors(p,g,plan,check) == []
    assert all(e["roles"] == ["patient"] for e in plan["doors"] if e["kind"]=="window")
    original = verify.hard_edges(d["graph"],g,check["verified"],new["staff_network"]["nodes"])
    assert original["verified"] == 362 and original["total"] == 363
    assert not any(original[k] for k in ("outside","changed","omitted","unexplained"))
    env = envelope(plan)
    assert env["axis_holes"] == 0 and env["unassigned_m2"] == 0
    assert p["gross"][0] <= env["shell_m2"] <= p["gross"][1] == 7208.1655


def test_clean_connection_is_not_a_clinical_staff_shortcut():
    from diagnosis import crossing
    from layout_engine.fit_detail import cuts
    from layout_engine.traffic_review import review
    from layout_engine.site import domain
    from dual import propose_floor
    d = json.loads((HERE.parent / "codex-clinical-topology-1226/inputs/193-new-compiled.json").read_bytes())
    ctl = json.loads((HERE / "control/checkpoints/dual-control-193.json").read_bytes())["control"]
    new, pos = crossing(*propose_floor(d,ctl))
    plan = dict(boxes=pos["boxes"], doors=cuts(new["graph"],pos),columns=[])
    site = dict(size=domain(d["problem"]).bounds[2:],building=True,holes={},columns=[])
    check = review(new["graph"],new["sizes"],site,plan)
    assert "brief/shared_wall/0" in check["verified"]
    assert len(check["errors"]) == 24
    assert all(e.startswith("clinical/route/") for e in check["errors"])
    assert set(d["problem"]["rooms"]) <= set(plan["boxes"])
