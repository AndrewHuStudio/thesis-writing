"""Move the measured conflicts together and re-run the unchanged building review."""
from layout_engine.edge_refit import revise
from layout_engine.floor_concept import owner
from layout_engine.floor_policy import wall_load
from layout_engine.floor_check import assemble
from layout_engine.orthogonal import refine_voids


def repair(p,d,result,budget):
    g,s = d["graph"],d["sizes"]
    base = result["position"]
    seed = base["seed"]
    row = result["review"]
    pitch = result["pitch"]
    history = result["repairs"] = []
    for i in range(5):
        if not row.get("gaps"):
            break
        def constrain(m,rects):
            refine_voids(m,rects,row["plan"])
        control = constrain if i%2 else None
        candidate = revise(p,g,s,base,row["gaps"],budget/5,seed,
                           round(pitch*10),{owner(g,k) for k in g["nodes"]},pitch,
                           target=dict(pose="initial",wall_m2=wall_load(base["boxes"])/100),
                           constrain=control)
        event = dict(position=candidate, feedback=row["gaps"],cycle_cuts=bool(control))
        history.append(event)
        if "boxes" not in candidate:
            continue
        check = assemble(p,g,s,candidate,pitch,seed)
        event["review"] = check
        def cost(rev):
            env = rev["enclosure"]
            return env["unassigned_m2"] + max(0,env["shell_m2"]-p["gross"][1])
        if "enclosure" in check and (not check["errors"] or cost(check)<cost(row)):
            row,base = check,candidate
            event["accepted"] = True
    if row.get("plan") and not row.get("gaps"):
        row = protect(p,d,base,row,pitch,seed,history,budget)
    return row


def protect(p,d,base,row,pitch,seed,history,budget):
    from layout_engine.floor_check import clear_widths, passage_errors
    from layout_engine.packing import Conflict
    from layout_engine.post_grid import posts
    from layout_engine.validation import measure
    from layout_engine.traffic_refit import feedback
    from math import ceil
    g,s = d["graph"],d["sizes"]
    widths = {k:s[k]["short"] for k,v in g["nodes"].items() if v["transit"]}
    risk = {}
    for turn in range(4):
        if row.get("gaps") or not row.get("plan"):
            return row
        plan = row["plan"]
        event = dict(grids=[],turn=turn)
        history.append(event)
        for extra in [None,0,1,2]:
            rec = dict(extra=extra,seed=seed,budget=1)
            event["grids"].append(rec)
            try:
                choice = posts(plan|dict(_strip_widths=widths),pitch,seed,extra,rec)
            except Conflict as exc:
                rec["error"] = str(exc)
                continue
            trial = plan | choice
            check = measure(p,d,trial)
            errors = check["errors"] + passage_errors(trial,g,s)
            rec["errors"] = errors
            if not errors:
                return row|dict(plan=trial,errors=[],check=check)
        if turn==3:
            break
        for k,v in feedback(event).items():
            risk[k] = max(risk.get(k,0),v)
        if plan.get("columns"):
            for k,v in clear_widths(plan,g).items():
                if v<widths[k]-1e-6:
                    risk[k] = max(risk.get(k,0),widths[k]+widths[k]-v)
        if not risk:
            break
        event["risk"] = risk.copy()
        trial_sizes = {k:(v|dict(short=max(v["short"],risk[k])) if k in risk else v)
                       for k,v in s.items()}
        candidate = revise(p,g,trial_sizes,base,[],budget/3,seed,round(pitch*10),
                           {owner(g,k) for k in g["nodes"]},pitch,
                           target=dict(pose="initial",wall_m2=wall_load(base["boxes"])/100))
        event["position"] = candidate
        if "boxes" not in candidate:
            break
        row = assemble(p,g,s,candidate,pitch,seed)
        event["review"] = row
        base = candidate
    return row
