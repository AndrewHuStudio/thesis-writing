"""Initial coordination of explicitly commissioned rooms in the occupied-cell search."""
from collections import Counter

from .cold_floor import REFIT_STEPS
from .contact_growth import suggest
from .coordination_graph import coordinate, sparse_pairs
from .edge_refit import revise
from .floor_check import assemble
from .floor_concept import owner
from .floor_policy import wall_load
from .traffic_refit import active, feedback


def eligible(p, g, ctl):
    if not (active(p,g) and ctl.get("commission_id_contract") and ctl.get("skeleton_seed")
            and ctl.get("solver_mode") == "occupied-cells/1" and ctl.get("skeleton_share")==1):
        return False
    # The explicit compiler assigns each programmed room a separate unit.
    # Never discard a real multi-room offer, or its internal port obligations.
    groups = Counter(v["group"] for v in g["nodes"].values() if v["group"] not in ("public","back"))
    return all(n == 1 for n in groups.values())


def start(p, g, working, sizes, concept, ctl, turn, guards, event):
    """Spend the coarse allowance on actual contacts. A restart reopens every face."""
    seed = ctl["seed"] + turn
    budget = ctl["global"] if turn else ctl["macro"]
    pitch = concept["pitch"]
    can_reduce = not turn and not any(concept.get(k) for k in ("court","exterior_uses","form","frontage"))
    layered = can_reduce and sparse_pairs(len(g["nodes"]))
    hint = None
    if layered:
        hint = suggest(p,g,working,sizes,concept,guards,seed,budget,event.setdefault("contact_growth",{}))
        budget = ctl["global"]
    # On retry propagate gate frontage and the implied size bounds eagerly.
    # They follow from the original clear approach, area and aspect limits.
    raw = coordinate(p, working, sizes, {}, exact=True, constrain=guards, seed=seed,
                     budget=budget, initial_pitch=pitch, report_time=True, frontage_probe=bool(turn),hint=hint)
    event["initial"] = raw
    if not turn:
        event["macro_used"] = (event["contact_growth"] if layered else raw)["deterministic"]
    left = ctl["global"] - (raw["deterministic"] if turn or layered else 0)
    if can_reduce and not layered and raw["status"] == "UNKNOWN":
        # Split the first diagnostic allowance between hints and all-room verification.
        trace = event.setdefault("contact_growth",{})
        hint = suggest(p,g,working,sizes,concept,guards,seed,left/2,trace)
        left -= trace["deterministic"]
        if left <= 0:
            return raw
        raw = coordinate(p,working,sizes,{},exact=True,constrain=guards,seed=seed,
                         budget=left,initial_pitch=pitch,report_time=True,hint=hint)
        left -= raw["deterministic"]
        event["reopened"] = raw
    if "state" not in raw:
        return raw if turn or "contact_growth" in event else None
    if left <= 0:
        return raw
    row = assemble(p,g,sizes,raw,pitch,seed)
    event["initial_errors"] = row["errors"]
    if not row["errors"]:
        return raw

    # Use the same metric move as the subsequent refit, even when the
    # exterior landing failed before a complete plan could be assembled.
    target = dict(pose="initial",wall_m2=wall_load(raw["boxes"])/100)
    trial = revise(p,g,sizes,raw | dict(strip_risk=feedback(row)),row.get("gaps",[]),
                   min(left,ctl["global"]/REFIT_STEPS),seed,
                   round(10*(ctl["clearance"] or pitch/2)),{owner(g,k) for k in g["nodes"]},
                   pitch,constrain=guards,target=target)
    event["initial_fit"] = trial
    if "boxes" not in trial:
        return raw
    state = {k:[round(10*x) for x in box] for k,box in trial["boxes"].items()}
    return trial | dict(state=state,chosen={},exact=True)
