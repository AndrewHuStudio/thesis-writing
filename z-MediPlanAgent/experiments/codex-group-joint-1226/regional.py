"""Run-local integration. Preserve original graph, controls and full final checks."""
from contextlib import contextmanager
from unittest.mock import patch
from threading import Lock

from baseline import replay
from joint import alternatives, motif
from entrance import offer
from layout_engine import regional_portfolio as rp, port_compatibility as pc
from layout_engine.coordination_graph import rotations
from layout_engine.floor_policy import axis_limit, member_floor


def portfolio(p,g,sizes,units,pool,singles,ctl,guards,*,seed,**kw):
    # Second turn retains the entire original search policy, including other
    # clinical organizations and room dispositions. Nonmatching regions pass through.
    if seed != ctl["seed"]:
        return original(p,g,sizes,units,pool,singles,ctl,guards,seed=seed,**kw)
    local, check, reconstruct = rp.local_portfolio, pc.compatibility, rp.original_state
    accepted, groups, remap = {}, {}, {}
    lock = Lock()

    def make(graph, specs, region, rows, single, *, budget, seed, receiving=None):
        h = motif(graph,specs,region)
        if not h or receiving or "reference_pitch" not in region:
            return local(graph,specs,region,rows,single,budget=budget,seed=seed,receiving=receiving)
        trials = alternatives(p,graph,specs,region,h,seed,budget)
        key = region["id"]
        remaining = sum(member_floor(v) for k,v in specs.items()
                        if k not in region["members"] and k not in region["receivers"])
        offers = []
        for q in trials:
            v = q["result"]
            if not v["accepted"]:
                continue
            v["other_axis_min_dm2"] = remaining
            if round(v["enclosure"]["axis_m2"]*100) + remaining > axis_limit(p):
                v.update(accepted=False, status="axis budget")
                continue
            form = offer(key,region["members"],graph,q["cp"]["boxes"])
            assert set(form["ports"]) == {e["id"] for e in region["ports"]}
            offers.append(form)
        used = sum(r["deterministic"] for r in trials)
        data = dict(seed=seed,budget=budget,deterministic=used,mode="joint",topology=h,
                    candidates=trials,poses=8*len(offers), status="MEASURED" if offers else "DEFERRED")
        if offers:
            with lock:
                accepted[key] = offers
                groups[key] = region
        return dict(region=key,status=data["status"],witness=data,offer=offers[0] if offers else None)

    def expand(parcel, graph, specs, compact):
        # Install the other verified member geometries before pose propagation.
        for k, opts in accepted.items():
            if k in compact:
                assert compact[k][0] == opts[0]
                compact[k].extend(opts[1:])
        report = check(parcel,graph,specs,compact)
        report["joint_slots"] = {k:[x["ports"] for x in opts] for k,opts in sorted(accepted.items())
                                 if k in compact}
        return report

    def restore(graph, units, rows, single, boxes):
        # A joint proposal is new, so one cannot use a historical rigid slot
        # for reconstruction. Verify the macro pose against a measured shape,
        # decompose that shape back to original units and re-run the stock CP.
        for key, forms in accepted.items():
            if graph["nodes"][groups[key]["members"][0]]["group"] not in groups[key]["units"]:
                raise ValueError("unit provenance")
            def normalized(cells):
                low = [min(r[j] for r in cells.values()) for j in (0,1)]
                return {k:[v-low[j%2] for j,v in enumerate(r)] for k,r in cells.items()}
            target = normalized({k:rp.dm(boxes[k]) for k in groups[key]["members"]})
            slot = next(i for i,row in enumerate(forms) if any(c == target for c,_ in rotations(row)))
            for u in groups[key]["units"]:
                if u in single:
                    continue
                rows[u] = [offer(u,units[u],graph,boxes)]
                remap[u] = dict(region=key,pose_source=slot,unit_slot=0,ports=rows[u][0]["ports"])
        return reconstruct(graph,units,rows,single,boxes)

    # Independent threads own disjoint regions; the original code joins them
    # before compatibility. No write to a source module or a cached inventory.
    with patch.object(rp,"local_portfolio",make), patch.object(pc,"compatibility",expand), \
            patch.object(rp,"original_state",restore):
        outcome = original(p,g,sizes,units,dict(pool),singles,ctl,guards,seed=seed,**kw)
    outcome["partition"]["joint_unit_slot_override"] = remap
    return outcome


original = rp.solve_portfolios


@contextmanager
def experiment(n, family):
    if n != 193:
        yield
        return
    import corner
    import sys
    from functools import partial
    run = alternatives if family=="joint" else partial(corner.alternatives,return_side=family=="reverse")
    if family=="recess":
        run = partial(corner.alternatives,clearance="recess")
    with patch.object(rp,"solve_portfolios",portfolio), patch.object(sys.modules[__name__],"alternatives",run):
        yield
