"""Full-graph acceptance of contact hints after a timed-out joint start."""
from copy import deepcopy

from layout_engine.commission_start import start
from layout_engine.floor_concept import structural_limits
from layout_engine.openings import common
from test_commission_flows import example, publish


def attempt(monkeypatch, budget):
    monkeypatch.setenv("MEDIPLAN_ACCESS_MODEL","none")
    monkeypatch.delenv("MEDIPLAN_LAYOUT_SOLVER",raising=False)
    project, draft = example()
    d = publish(project,draft)["compiled"]
    p,g,s,c = (d[k] for k in ("problem","graph","sizes","concept"))
    working = g | dict(nodes={k:v if v["group"]=="public" else v | dict(group="back")
                              for k,v in g["nodes"].items()})
    ctl = dict(seed=17,macro=1e-7,local=.12,clearance=3.2,rounds=2,**{"global":budget})
    event = {}
    old = deepcopy(d)
    q = start(p,g,working,s,c,ctl,0,lambda m,r:structural_limits(m,r,c),event)
    assert d == old
    assert event["initial"]["status"]=="UNKNOWN"
    return q,event,g


def test_timed_out_start_can_reopen_all_rooms_without_losing_a_door(monkeypatch):
    q,event,g = attempt(monkeypatch,2)
    assert q and set(q["boxes"]) == set(g["nodes"])
    trace = event["contact_growth"]
    assert trace["deterministic"] <= 2.01
    assert len(trace["receivers"]) < len(g["nodes"])
    assert q["reference_grid"] and not q["chosen"]
    for e in g["relations"]:
        if e["type"] in ("door","open"):
            assert common(q["boxes"][e["a"]],q["boxes"][e["b"]])
        if e["type"]=="interface":
            assert e["id"] in q["gates"]


def test_exhausted_contact_search_cannot_return_a_partial_floor(monkeypatch):
    q,event,g = attempt(monkeypatch,1e-7)
    assert "contact_growth" in event
    assert not q or "boxes" not in q
    assert "plan" not in event
