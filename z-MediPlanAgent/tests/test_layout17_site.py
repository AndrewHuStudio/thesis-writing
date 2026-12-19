"""Acceptance probes for the planning contracts, negative cases and geometry invariance."""

from copy import deepcopy

import shapely as sh
from shapely.affinity import rotate, scale, translate

from experiments.layout12.commissions import questions
from experiments.layout17.cases import inputs, parcel
from tools.layout10.location import domain
from tools.layout17.design import generate
from tools.layout17.frame import world
from tools.layout17.generate import unchanged
from tools.layout17.measure import distance, facts, mass
from tools.layout17.topology import intent, prior, program


def test_d4_is_not_new_architecture():
    a = sh.union_all([sh.box(0, 0, 30, 15), sh.box(25, 5, 38, 19)])
    b = translate(rotate(scale(a, -1, 1), 90), 30, 500)
    assert distance(a, b) == 0
    assert distance(a, sh.box(0, 0, 23, 38)) > 0.16


def test_original_site_and_local_frame_agree():
    raw = inputs()["Diagonal"]
    c = program(raw)
    assert abs(c["basis"]["ccw_deg"]) > 15
    before = domain(raw["project"])
    after = world(domain(c["project"]), c)
    assert (before ^ after).area < 1e-6
    assert c["hospital"] == raw["departments"]


def test_approved_demands_and_gates_remain_hard():
    q = questions()["Base"]
    r = generate(q, samples=1, budget=4, limit=4)
    assert r["ok"] and r["check"]["ok"] and r["clearance"]["ok"]
    c = program(q)
    assert not unchanged(c, r["case"], r["organization"])
    bad = deepcopy(r["case"])
    bad["vertical"]["1"].clear()
    bad["project"]["layout_site"]["entrance_anchors"][0]["point"] = [0, 0]
    errors = unchanged(c, bad, r["organization"])
    assert "changed:vertical" in errors and any(k.startswith("changed:anchor") for k in errors)
    assert domain(q["project"]).covers(mass(r["plan"]).buffer(0.16, join_style="mitre"))
    assert facts(r)["waste_public"] == 0
    assert facts(r)["staff_wait"] < 8
    assert not r["clearance"]["square_post_hits"]
    assert {t["function_zone"] for t in r["plan"]["rooms"]} >= {"Z01", "Z02", "Z03", "Z14"}


def test_site_alone_resolves_proposals_to_actual_gate():
    raw = inputs()["ElbowAuto"]
    c = program(raw)
    assert set(raw) == {"entrance_anchors", "boundary", "buildable_areas"} and c["inferred"]
    g = intent(c)
    assert all(a.get("shared_site_gate", "gate0") == "gate0" for a in g["entrances"])
    assert len(c["vertical"]) >= 2
    assert {x["split"] for x in prior()["plans"]} == {"train"}


def test_narrow_strip_refuses_excess_width_even_if_area_is_large():
    raw = questions()["Base"]
    raw["project"]["layout_site"] = parcel([(0, 0), (23, 0), (23, 380), (0, 380)], (13, 0))
    raw["project"]["layout_site"]["units"] = "m"
    result = generate(raw, budget=1, limit=1)
    assert not result["ok"] and result["plan"] is None
    assert all("no_buildable_placement" in t["issues"] for t in result["trials"])
