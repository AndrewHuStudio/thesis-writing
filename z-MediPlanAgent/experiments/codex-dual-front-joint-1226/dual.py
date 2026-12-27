"""Isolated portfolio replacement. Keep the registered compiler and admission tests."""
from contextlib import contextmanager
from unittest.mock import patch
from copy import deepcopy

import arm
from domain193 import Domain, separation
from entrance import offer
from layout_engine import regional_portfolio, coordination_graph
from layout_engine.floor_policy import Occupation
from layout_engine.coordination_graph import coordinate
from layout_engine.port_compatibility import compatibility, receiver_conflicts
from layout_engine.traffic_review import review
from layout_engine.site import domain
from layout_engine.fit_detail import cuts


def propose_floor(d, ctl, remaining=None):
    """One explanatory residual. Never expose this as a solver state or verified floor."""
    revised, q = Domain(d).solve(ctl["seed"], remaining if remaining is not None else ctl["macro"]/ctl["rounds"], wall=False)
    if "boxes" in q:
        q["cp_status"] = q["status"]
        q["status"] = "BLOCKED_DIAGNOSTIC"
        plan = dict(boxes=q["boxes"], doors=cuts(revised["graph"], q), columns=[])
        site = dict(size=domain(d["problem"]).bounds[2:], building=True, holes={}, columns=[])
        result = review(revised["graph"], revised["sizes"], site, plan)
        q["errors"] = result["errors"]
        q["verified"] = result["verified"]
        assert q["errors"] == ["brief/shared_wall/0 wall s3:01 s2:01"]
    return revised, q


def rebuild(p, d, contract, witness, guards, seed, budget):
    """Free the skeleton, services, singletons and gate positions. No old room locations."""
    g, sizes = d["graph"], d["sizes"]
    pool, membership = {}, {}
    for reg in contract["regions"]:
        ids = set(reg["members"])
        if len(ids) < 2 or any(e["type"] == "wall" and {e["a"],e["b"]} & ids for e in g["relations"]):
            continue
        internal = [e["id"] for e in g["relations"] if {e["a"],e["b"]} <= ids]
        if set(internal) - set(witness["verified"]):
            continue
        key = reg["id"]
        form = offer(key, ids, g, witness["boxes"])
        if receiver_conflicts(g, form, sizes):
            continue
        pool[key] = [form]
        membership.update(dict.fromkeys(ids, key))
    graph = g | dict(nodes={k:n | dict(group=membership.get(k,"back")) for k,n in g["nodes"].items()})
    compat = compatibility(p,graph,sizes,pool)
    counts = {k:len(v) for k,v in compat["domains"].items()}
    if not all(counts.values()):
        return dict(status="EMPTY_POSE_DOMAIN", counts=counts)
    ledger = Occupation(p,"joint",None,None)
    def bounds(m,r):
        ledger.apply(m)
        guards(m,r)
        # Noncrossing exterior approaches have a planar obstruction. In this
        # alternative allow the west staff approach to pass north of supply.
        m.add(r["staff_node"][0] >= r["supply_node"][0]+14)
        m.add(r["staff_node"][3] >= r["supply_node"][3]+14)
    # commission/1 lacks the older commission09 eager ledger switch.
    with patch.object(coordination_graph,"Occupation",lambda *args:ledger):
        trial = coordinate(p,graph,sizes,pool,budget=budget,seed=seed,exact=True,
                           footprint=("joint",None,None), constrain=bounds,report_time=True,
                           compact_occupancy=True, gate_anchor_tolerance=d["concept"]["pitch"],
                           pose_domains=compat["domains"],pose_pairs=compat["pairs"])
    if "witness" in trial:
        trial["region_witness"] = trial.pop("witness")
    trial["released"] = dict(poses=counts,cells=len(g["nodes"])-len(membership),
                             scopes="All translations and orientations free. Shared pharmacy decomposed.")
    return trial


@contextmanager
def experiment(n):
    if n != 193:
        yield
        return
    state = {}

    def propose(p,d):
        state["base"] = deepcopy(d)
        instance = Domain(d)
        instance.compose()
        expanded = instance.compile()
        state["expanded"] = expanded
        state["contract"] = instance.contract
        return expanded["staff_network"]

    def portfolios(p,g,sizes,units,pool,singles,ctl,guards,*,seed,budget,skeleton_budget,concept):
        d = state["expanded"]
        assert g == d["graph"] and sizes == d["sizes"] and p == d["problem"]
        if seed == ctl["seed"]:
            _, hard = Domain(state["base"]).solve(seed, skeleton_budget*.70)
            if hard.get("boxes"):
                return hard | dict(state={k:regional_portfolio.dm(v) for k,v in hard["boxes"].items()})
            _, diagnostic = propose_floor(state["base"],ctl,skeleton_budget*.29)
            state["diagnostic"] = diagnostic
            assert hard["deterministic"]+diagnostic["deterministic"] <= skeleton_budget
            failure = dict(conditional=hard, diagnostic=diagnostic, contract=state["contract"],
                           boundary=separation(state["base"]["graph"]))
            return dict(status="JOINT_SECTION_"+hard["status"], partition=failure)
        return rebuild(p,d,state["contract"],state["diagnostic"],guards,seed,budget)

    with patch.object(arm,"propose",propose), arm.experiment(n), \
            patch.object(regional_portfolio,"solve_portfolios",portfolios):
        yield
