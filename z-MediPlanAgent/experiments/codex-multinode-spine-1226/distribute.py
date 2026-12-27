"""Replace only the charged provisional projection, keep the exact final solver."""
from contextlib import contextmanager
from unittest.mock import patch
from arm import experiment as baseline_arm
from expand_contact import necessary, pair, ranked, fronts, motif, site_guard
from layout_engine import receiver_projection, capacity_refinement, layer_search
from layout_engine.floor_concept import owner


def candidates(d, pool):
    groups = {}
    for rid, rows in pool.items():
        forms = [r for r in rows if r["result"]["status"]=="verified"]
        if not forms:
            continue
        members = set(forms[0]["result"]["plan"]["boxes"])
        receivers = {e["b"][1:] for e in forms[0]["graph"]["relations"] if e["type"]=="interface"}
        region = dict(id=rid,members=sorted(members),receivers=sorted(receivers))
        h = motif(d["graph"],d["sizes"],region)
        if h:
            groups[rid] = dict(region=region,h=h,rows=forms)
    return groups


def project_receivers(d, macro, pool, groups, pressure, audit, seed, budget):
    p = d["problem"]
    selected = ranked(d,groups)[0]
    first = pair(p,d,groups,selected,seed=seed,budget=budget*.46,review=False)
    if not first:
        return
    used = first["placement"]["deterministic"]
    last,events = first,[]
    if "state" in first["placement"] and used < budget:
        last,events = fronts(p,d,groups,first,pressure,audit,budget-used)
        used += sum(e["used"] for e in events)
    trial = last["placement"] | dict(deterministic=used,budget=budget)
    if "state" in trial:
        # Partial work corridors are real rooms/segments. Their temporary sizes
        # may not substitute for a complete rigid clinic in the global solve.
        trial["partial_state"] = trial["state"]
        keys = {owner(macro,k) for k in macro["nodes"]}
        trial["state"] = {k:v for k,v in trial["state"].items() if k in keys}
    print("projected",selected,events,"nodes",len(last["graph"]["nodes"]),flush=True)
    return dict(service_pair=[groups[k]["h"]["office"] for k in selected],
                nodes=sorted(last["graph"]["nodes"]),witness=trial,initial=first["placement"],
                audit=audit,selected=list(selected),layers=events,
                scope="Provisional work fronts and complete departments. No floor admission.")


@contextmanager
def experiment(n, *, outreach=False, projection=None):
    if n!=193:
        raise ValueError("Only the commission has this clinical joint pool")
    original = layer_search.solve
    hint = receiver_projection.joint_hint
    refine = capacity_refinement._refine

    def solve(p,d,ctl):
        def metric(parcel,g,sizes,pool,compat,pitch,*,budget,seed,phase=0,guards=None,concept=None):
            kw = dict(budget=budget,seed=seed,phase=phase,guards=guards,concept=concept)
            args = (parcel,g,sizes,pool,compat,pitch)
            if seed != ctl["seed"]:
                return refine(*args,**kw)
            groups = candidates(d,pool)
            if not list(ranked(d,groups)):
                return refine(*args,**kw)
            pressure, audit = necessary(d,groups,pool if outreach else None)
            net = d["staff_network"]
            skeleton = set(net["nodes"])|set(net["skeleton"])

            def guard(m,r):
                if guards:
                    guards(m,r)
                pressure(m,r)
                site_guard(m,{k:v for k,v in r.items() if k in skeleton},g,sizes,pitch)

            def proposal(*args,seed,budget,**kwargs):
                runner = project_receivers
                if outreach:
                    from outreach import outward
                    runner = outward
                pick = (projection or runner)(d,g,pool,groups,pressure,audit,seed,budget)
                return pick or hint(*args,seed=seed,budget=budget,**kwargs)

            with patch.object(receiver_projection,"joint_hint",proposal):
                result = refine(*args,**(kw | dict(guards=guard)))
            result["frontage_demands"] = audit
            return result
        with patch.object(capacity_refinement,"_refine",metric):
            return original(p,d,ctl)

    with baseline_arm(n),patch.object(layer_search,"solve",solve):
        yield
