"""Rebuild the optional objectives, check immutable publication chains and remeasure each plan."""

from contextlib import closing
from copy import deepcopy
from pathlib import Path
import json, sys, sqlite3
from .bridge11 import (
    W,
    read,
    save,
    log,
    ORG,
    STUDY,
    BRIEF,
    PROJECT,
    FLOOR,
    measure,
    failures,
    fingerprint,
    public_network,
    nx,
)
from tools.organization11 import authorize
from core.tools import ToolError
from agents.scale_design import usage
from layout_engine.programme_area import preferences
from layout_engine.joint_search import operations
from layout_engine.brief_grid import exterior
from layout_engine.openings import common
from ortools.sat.python import cp_model as cp


def history(k):
    file = W / k / "project.sqlite3"
    assert not file.with_name(file.name + "-wal").exists()
    with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        assert db.execute("pragma quick_check").fetchone()[0] == "ok"
        return {
            (key, n): (json.loads(v), bool(obsolete))
            for key, n, v, obsolete in db.execute("select key,revision,value,stale from artifact_revisions")
        }


def objective(d):
    m = cp.CpModel()
    g = d["graph"]
    c = d["concept"]
    units = c["form"]["units"]
    singles = {u: members[0] for u, members in units.items() if len(members) == 1}

    def owner(k):
        group = g["nodes"][k]["group"]
        if group in ("public", "back"):
            return k
        return singles.get(group, group)

    rects = {owner(k): [m.new_int_var(0, 2000, k) for j in range(4)] for k in sorted(g["nodes"])}
    preferences(m, rects, g, d["sizes"], c, singles, d["preference"], d["main"])
    assert not m.validate()
    proto = m.proto
    obj = dict(zip(proto.objective.vars, proto.objective.coeffs))
    flags = [-obj[j] for j, item in enumerate(proto.variables) if item.name == "optional face"]
    assert flags == [x["frontage_weight"] for x in d["preference"] for _ in range(4)]
    return [
        dict(
            id=x["id"], weight=flags[n * 4], rooms=[x["a"], x["b"]], interfaces=[owner(x["a"]), owner(x["b"])]
        )
        for n, x in enumerate(d["preference"])
    ]


def contrast():
    a, b = [read(W / k / "handoff1.json") for k in ("preA", "preOff")]
    i, j = [z["organization"]["intent"] for z in (a, b)]
    x, y = [z["compiled"] for z in (a, b)]
    assert i["review"] == j["review"] and x["graph"] == y["graph"]
    assert (
        x["pods"] == y["pods"] and i["building"]["structure"]["limit"] == j["building"]["structure"]["limit"]
    )
    first, second = [read(W / k / "topology1.json") for k in ("preA", "preOff")]
    z = deepcopy(first["replies"][1]["arguments"])
    z["concept"]["structure"]["scoring"] = False
    assert z == second["replies"][1]["arguments"]
    assert first["receipts"][0]["data"] == second["receipts"][0]["data"]
    ranking = objective(x)
    neutral = objective(y)
    assert {e["id"] for e in ranking} - {e["id"] for e in neutral} == {"P2"}
    assert {e["id"] for e in neutral} - {e["id"] for e in ranking} == {"P52"}
    return dict(
        ordered=ranking,
        equal=neutral,
        same_graph=fingerprint(x["graph"]),
        fixed_pool=fingerprint(i["review"]),
    )


def feedback():
    base = W / "cycleA"
    h = history("cycleA")
    prior, obs = h[STUDY, 1]
    assert obs and prior == read(base / "study1.json") and not h[STUDY, 2][1]
    seen = read(base / "feedback_seen.json")
    ack = read(base / "topology2.json")["replies"][1]["arguments"]
    assert seen["attempts"] == prior["response"] and seen["receipt"] == fingerprint(prior["response"])
    old = h[ORG, 1][0]
    assert old == read(base / "handoff1.json")["organization"]

    def before(keys):
        return {k: (1, h[k, 1][0]) for k in keys}

    authorize(ack, before)
    corrupt = deepcopy(ack)
    corrupt["respond_to"]["receipt"] = "wrong"
    try:
        authorize(corrupt, before)
    except ToolError as ex:
        assert ex.code == "feedback_source"
    else:
        raise AssertionError
    c1 = deepcopy(old["intent"]["building"])
    c2 = h[ORG, 2][0]["intent"]["building"]
    assert c1["structure"]["depth"][0]["bays"] == 0.375
    c1["structure"]["depth"][0]["bays"] = 3
    assert c1 == c2
    assert read(base / "handoff2.json")["compiled"] == read(W / "preA/handoff1.json")["compiled"]
    return dict(
        ack=ack["respond_to"],
        detail=seen["attempts"][0]["feedback"]["structure"],
        stale_study=obs,
        reject_wrong_receipt=True,
        bindings=[h[ORG, n][0]["intent"]["binding"] for n in (1, 2)],
    )


def verify(folder, n, source):
    h = history(folder)
    base = W / folder
    assert not any(key == FLOOR for key, j in h)
    s, stale = h[STUDY, n]
    assert not stale and s == read(base / f"study{n}.json")
    problem = source[BRIEF]["problem"]
    assert h[PROJECT, 1][0] == source[PROJECT] and h[BRIEF, 1][0] == source[BRIEF]
    saved = read(base / f"handoff{n}.json")
    assert saved["organization"] == h[ORG, n][0]
    org = h[ORG, n][0]["intent"]
    assert s["sources"] == {ORG: n, PROJECT: 1, BRIEF: 1} and s["intent"]["binding"] == org["binding"]
    assert fingerprint({k: v for k, v in org.items() if k != "binding"}) == org["binding"]
    d = saved["compiled"]
    assert d == read(W / ("preCourt" if "court" in d["concept"] else "preA") / "handoff1.json")["compiled"]
    r = s["search"][0]["solver"]
    assert r["prefer"] == d["preference"] == org["ranked"]
    assert (
        r["compiled"] == d["graph"] == s["intent"]["graph"] == saved["organization"]["graph_preview"]["graph"]
    )
    assert r["geometry_input"] == s["intent"]["concept"] == d["concept"]
    trial = s["trials"][0]
    plan = trial["plan"]
    assert set(problem["rooms"]) <= set(plan["boxes"])
    check = measure(problem, s["intent"], plan)
    assert check == trial["check"] and not check["errors"] and len(check["legs"]) == 9
    assert not check["posts"]["door_hits"] and not check["enclosure"]["unassigned_m2"]
    assert usage(check, problem, source[BRIEF]) == trial["usage_scope"]
    op = operations(problem, d, plan, check)
    assert not op["issues"] and not op["entry"]["review"] and not exterior(problem, plan, d)["alerts"]
    assert not list(failures(d["concept"], plan, d["graph"]))
    net = public_network(d["graph"])
    real = nx.Graph()
    for e in plan["doors"]:
        if "patient" in e["roles"] and e["kind"] in ("door", "open") and e["a"] in net and e["b"] in net:
            real.add_edge(e["a"], e["b"], id=e["id"])
    assert {frozenset(e) for e in real.edges} == {
        frozenset(e) for e in org["building"]["structure"]["routes"]
    }
    if "court" in d["concept"]:
        y = plan["courts"][0]
        assert set(y["borders"]) == set(d["concept"]["court"]["fronts"]) and not y["accessible"]
        bad = plan | dict(doors=[e for e in plan["doors"] if {e["a"], e["b"]} != {"LINK", "WALK"}])
        assert list(failures(d["concept"], bad, d["graph"]))
        assert list(failures(d["concept"], plan | dict(courts=[]), d["graph"]))
    else:
        assert not plan["courts"]
    return dict(
        control=trial["control"],
        id=check["plan_id"],
        rooms=len(problem["rooms"]),
        usage=trial["usage_scope"],
        area=check["footprint"],
        public_net=round(sum(check["areas"][k] for k in net), 2),
        paths=list(nx.all_simple_paths(real, "MAIN", "CLIN")),
        openings=list(real.edges(data=True)),
        court=plan["courts"],
        seconds=trial["seconds"],
        clinical=s["clinical_review"],
        coarse=r["coarse"]["status"],
        rounds=[e["position"]["status"] for e in r["events"]],
        sources=s["sources"],
        binding=org["binding"],
        entry={e["b"]: e["point"] for e in plan["doors"] if e["kind"] == "interface"},
        actual_contact={
            x["id"]: bool(common(plan["boxes"][x["a"]], plan["boxes"][x["b"]])) for x in d["preference"]
        },
    )


import os
from agents.brief_design import organize
from tools.group_brief import PROJECT, BRIEF
import copy

os.environ["MEDIPLAN_ROOM_TARGETS"] = "programme-area/1"


def legacy_and_swap():
    inputs = read(W / "input.json")

    def fetch(keys):
        return {key: (1, inputs[key]) if key in (PROJECT, BRIEF) else (0, None) for key in keys}

    t = read(W / "preA/topology1.json")
    prior = t["receipts"][0]["data"]["typology"]
    original = t["replies"][1]["arguments"]
    a = copy.deepcopy(original)
    a["concept"]["structure"]["routes"][2] = ["TRIAGE", "PHARM"]
    i = organize(a, fetch, prior=prior)
    assert i["intent"]["parents"]["PHARM"] == "MAIN"
    edges = [
        (r["a"], r["b"])
        for r in i["graph_preview"]["graph"]["relations"]
        if r["type"] == "open" and r["b"] == "PHARM"
    ]
    assert edges == [("TRIAGE", "PHARM")]
    a = copy.deepcopy(original)
    del a["concept"]["structure"], a["respond_to"]
    old = organize(a, fetch, prior=prior)
    assert old["intent"]["parents"] == i["intent"]["parents"]
    assert "selection" not in old["intent"]
    assert ("MAIN", "PHARM") in public_network(old["graph_preview"]["graph"]).edges
    assert "structure" not in old["intent"]["building"]
    return dict(ownership=["MAIN", "PHARM"], replaced=edges[0], legacy=True)


def run():
    f = read(W / "input.json")
    out = dict(replacement=legacy_and_swap(), contrast=contrast(), feedback=feedback(), studies={})
    for k, n in [("cycleA", 2), ("treeB", 1), ("courtA", 1), ("courtB", 1)]:
        item = verify(k, n, f)
        print(k, item["id"][:20], item["area"], item["paths"])
        out["studies"][k] = item
    t = out["studies"]
    assert len({fingerprint(x["control"]) for x in t.values()}) == 1
    for folder, other, n in (("cycleA", "treeB", 2), ("courtA", "courtB", 1)):
        assert (
            read(W / folder / f"study{n}.json")["trials"][0]["plan"]
            == read(W / other / "study1.json")["trials"][0]["plan"]
        )
    tree, ring = [read(W / k / "handoff1.json")["compiled"] for k in ("preA", "preCourt")]
    assert all(
        tree[k] == ring[k]
        for k in ("pods", "preference", "access", "internal", "effective", "area_policy", "gates")
    )
    assert all(ring["sizes"][k] == v for k, v in tree["sizes"].items())
    assert all(e in ring["graph"]["relations"] for e in tree["graph"]["relations"])
    assert len(ring["graph"]["relations"]) == len(tree["graph"]["relations"]) + 3
    if "--record" in sys.argv:
        save(W / "audit.json", out)


if __name__ == "__main__":
    run()
