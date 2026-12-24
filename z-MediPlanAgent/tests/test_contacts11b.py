from layout_engine import contacts11b as soft
from copy import deepcopy


def sample(mode="rank", blocked=False):
    # An invariant rectangular bay, two rooms, west and east receivers.
    boxes = dict(A=[0, 0, 2, 5], B=[2, 0, 4, 5], R=[4, 0, 6, 5], L=[-2, 0, 0, 5])
    g = dict(nodes={k: dict(group="bay" if k in "AB" else "public") for k in boxes}, relations=[])
    if blocked:
        g["relations"].append(dict(type="door", level="must", id="access", a="A", b="L", roles=["patient"]))
    else:
        g["relations"].append(dict(type="door", level="must", id="inside", a="A", b="B", roles=["staff"]))
    d = dict(
        graph=g,
        preference=[
            dict(
                id="e" + k,
                a="A",
                b=k,
                logit=z,
                action="prefer",
                frontage_weight=v if mode == "rank" else 120,
            )
            for k, z, v in (("R", 3, 180), ("L", 2, 170))
        ],
    )
    cfg = soft.inputs(d, "fixture", mode)
    q = dict(boxes=boxes, chosen=dict(bay=0))
    opts = dict(
        bay=[dict(result=dict(status="verified", plan=dict(boxes={k: boxes[k] for k in "AB"})), ports={})]
    )
    cache = soft.index(g, opts, cfg)
    units = dict(bay=list("AB"))
    before = deepcopy(q)
    info = soft.joint(g, cfg, cache, units, q, dict(bay=[0]), {}, 0.05, 1)
    plan = soft.apply_choice(g, q | dict(doors=[]), info["selected"], units)
    assert q == before
    assert {d["id"] for d in plan["doors"]} == {e["id"] for e in g["relations"]}
    assert not any("R" in (e["a"], e["b"]) for e in plan["doors"])
    return dict(
        mode=mode,
        blocked=blocked,
        graph=g,
        source=before,
        trace=info,
        plan=plan,
        score=soft.score(cfg, plan),
        policy=cfg,
    )


def test_contact_changes_orientation_and_never_adds_a_door():
    a, b, c = [sample(s) for s in ("off", "equal", "rank")]
    assert a["plan"] == b["plan"]
    assert b["score"]["value"] == 120
    assert c["score"]["value"] == 180
    assert c["plan"]["boxes"]["A"] == [2, 0, 4, 5]
    assert c["trace"]["credit"] == c["score"]["value"]


def test_impossible_soft_contact_preserves_patient_access():
    d = sample(blocked=True)
    assert d["trace"]["status"] == "OPTIMAL"
    assert d["score"]["value"] == 170
    assert d["score"]["detail"]["eR"]["wall_dm"] == 0
    assert d["plan"]["doors"][0]["roles"] == ["patient"]
    assert d["plan"]["boxes"] == d["source"]["boxes"]


def test_no_budget_or_frozen_never_displaces_any_candidate():
    z = sample()
    cfg = z["policy"]
    g = z["graph"]
    q = z["source"]
    src = {k: q["boxes"][k] for k in "AB"}
    opts = dict(bay=[dict(result=dict(status="verified", plan=dict(boxes=src)), ports={})])
    cache = soft.index(g, opts, cfg)
    for fixed, budget in (({}, 0), ({"bay": [0, 0, 40, 50, 0]}, 0.1)):
        row = soft.joint(g, cfg, cache, dict(bay=list("AB")), q, dict(bay=[0]), fixed, budget, 1)
        assert not row["selected"]
        assert row["deterministic"] <= budget
        assert row["binding"] == "fixture"


def test_rejected_recut_keeps_the_verified_plan(monkeypatch):
    # Only rejection is stubbed. The orientation, wall score and recut are real.
    z = sample()
    d = dict(graph=z["graph"], concept=dict(form=dict(units=dict(bay=list("AB")))))
    base = sample("off")["plan"]
    result = dict(
        plan=deepcopy(base),
        check=dict(errors=[]),
        intent={},
        search=dict(events=[dict(contacts=z["trace"])], contacts={}),
    )

    def reject(p, intent, plan):
        assert plan["boxes"]["A"] == [2, 0, 4, 5]
        return dict(errors=["synthetic column conflict"])

    monkeypatch.setattr(soft, "measure", reject)
    soft.select({}, d, result, z["policy"])
    choice = result["search"]["contacts"]["choice"]
    assert choice["errors"] == ["synthetic column conflict"] and not choice["accepted"]
    assert result["plan"] == base and not result["check"]["errors"]


def test_after_refit_new_shape_cannot_be_mirrored_with_old_approval():
    z = sample()
    base = deepcopy(z["plan"])
    base["boxes"]["B"][3] = 4.5
    assert soft.apply_choice(z["graph"], base, z["trace"]["selected"], dict(bay=list("AB"))) is None
