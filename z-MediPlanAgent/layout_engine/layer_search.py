"""Macro reservation, parallel local inventories and conflict neighbourhoods, isolated from legacy studies."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from time import perf_counter
from .cold_floor import refit, linked_units
from .concept_grid import review_with_grid
from .concept_solver import propose
from .coordination_graph import coordinate
from .floor_concept import compile_mass, owner, structural_limits
from .floor_policy import member_bounds, support_span
from .front_options import inventory, shortlist
from .traffic import OPENINGS
from .validation import measure


def reserve(p, g, sizes, c, ctl):
    graph, spans, units = compile_mass(g, sizes, c)
    ports = defaultdict(dict)
    for e in g["relations"]:
        if e["type"] not in OPENINGS or e["level"] != "must":
            continue
        for a, b in ((e["a"], e["b"]), (e["b"], e["a"])):
            u, v = owner(g, a), owner(g, b)
            if u not in units or u == v:
                continue
            ports[u, v][a] = max(ports[u, v].get(a, 0), ceil(sizes[a]["short"] * 10) + 2)
    lengths = {k: max(18, sum(v.values()) - max(v.values()) + 18) for k, v in ports.items()}

    def fit(m, r):
        # A first and last external room may overhang the receiving segment.
        for (u, v), width in lengths.items():
            if v.startswith("@"):
                continue
            a, b = r[u], r[v]
            flags = []
            for i in range(4):
                j = 1 - i % 2
                f = m.new_bool_var("reserve")
                flags.append(f)
                m.add(a[i] == b[(i + 2) % 4]).only_enforce_if(f)
                for x in (a, b):
                    for y in (a, b):
                        m.add(x[j + 2] >= y[j] + width).only_enforce_if(f)
            m.add_exactly_one(flags)
        if "frontage" in c:
            from .joint_search import entry_limits

            entry_limits(m, r, c)
        if ctl.get("brief09") and ctl.get("estimate_groups"):
            from .brief_grid import guide_spans
            structural_limits(m, r, c)
            guide_spans(m,r,spans,units,lengths)
        elif ctl.get("estimate_groups"):
            # Constrain only the initial *aggregate* guide. Never transfer these
            # dimensions to individual rooms or the final assembly.
            from .floor_concept import constraints

            constraints(c, estimates={k: spans[k] for k, v in units.items() if len(v) > 1})(m, r)
        else:
            structural_limits(m, r, c)

    footprint = None
    if "commission09" in p:
        members = member_bounds(units, sizes)
        support = {k: support_span(c["pitch"]) for k, node in g["nodes"].items() if node["group"] == "back"}
        footprint = ("guide", members, support)
    trial = coordinate(p, graph, spans, {}, seed=ctl["seed"], budget=ctl["macro"], footprint=footprint,
                       constrain=fit, reserve_search=ctl.get("reserve_search", False))
    if (trial["status"] == "INFEASIBLE" and ctl.get("reserve_search")
            and ctl.get("brief09") and "form" in c and "commission09" in p):
        # Do not mistake a guide envelope for a room's actual legal dimensions.
        # Reuse only the unspent deterministic reservation budget.
        left = ctl["macro"] - trial["deterministic"]
        single = {u: ids[0] for u, ids in units.items() if len(ids) == 1}
        if single and left > 0:
            before = trial
            spans.update({u: sizes[k] for u, k in single.items()})
            minima = {u: members[u] for u in units if u not in single}
            trial = coordinate(p, graph, spans, {}, seed=ctl["seed"], budget=left, constrain=fit,
                               reserve_search=True, reservation_minima=minima,
                               footprint=("singletons", minima, support))
            trial["envelope_trial"] = before
            trial["single_rooms"] = single
            trial["total_deterministic"] = before["deterministic"] + trial["deterministic"]
    if ctl.get("estimate_groups"):
        trial["estimated_units"] = [k for k, v in units.items() if len(v) > 1]
    trial["frontage_dm"] = {u + "/" + v: n for (u, v), n in lengths.items()}
    return trial, units


def local_options(g, sizes, units, guide, ctl):
    def job(u):
        start = perf_counter()
        if ctl.get("commission_id_contract") and ctl.get("solver_mode") in ("occupied-cells/1", "partitioned-cells/1", "site-capacity/1") and len(units[u])==1:
            # Singletons remain continuous global coordinate variables; do not
            # enumerate irrelevant local placements for them.
            options = []
        elif guide is None:
            options = inventory(g, sizes, u, ctl)
        else:
            sample = propose(g, sizes, guide, u, units[u], ctl)
            options = [sample]
            if len(units[u]) > 1 or sample["result"]["status"] != "verified":
                options += inventory(g, sizes, u, ctl)
        return options, round(perf_counter() - start, 4)

    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {u: pool.submit(job, u) for u in units}
        out = {u: f.result() for u, f in jobs.items()}
    return {u: opt for u, (opt, t) in out.items()}, {
        u: dict(seconds=t, rooms=units[u], status=[v["result"]["status"] for v in opt],
                **(dict(detail=list(dict.fromkeys(
                    err for v in opt for step in v["result"].get("history", [])
                    for err in step.get("check", {}).get("errors", [])
                ))[:6]) if ctl.get("brief09") else {}))
        for u, (opt, t) in out.items()
    }


def assess(p, g, sizes, c, q, ctl, seed, *, pressure=False):
    row = review_with_grid(p, g, sizes, q, c["pitch"], seed)
    trace = []
    policy = c if "commission09" in p else None
    if policy is not None and row.get("plan"):
        from .floor_observation import measured

        trace.append(dict(scope="initial enclosure", status="measured", accepted=False,
                          measured=measured(p, g, policy, row)))
    if "frontage" in c and row.get("gaps"):
        from .joint_search import seam_repair

        row, attempts = seam_repair(p, g, sizes, c, q, row, seed)
        trace.extend(attempts)
    if row.get("gaps") or (g.get("explicit_passages") and row.get("plan") and row["errors"]):

        def limits(m, r):
            structural_limits(m, r, c)

        row, repair = refit(p, g, sizes, q, row, ctl, seed, constrain=limits,
                            evaluate=review_with_grid, concept=policy, pressure=pressure)
        for item in repair:
            sub = item["position"]
            changes = item.get("delta", {}).get("boxes")
            if changes is None:
                changes = {k for k, r in sub.get("boxes", {}).items() if q["boxes"][k] != r}
            changed = sorted(k for k in p["rooms"] if k in changes)
            trace.append(
                dict(
                    scope=item["scope"],
                    gaps=item["source_gaps"],
                    status=sub["status"],
                    changed=changed,
                    accepted=item.get("accepted", False),
                    projection=sub.get("projection"),
                    collision=sub.get("collision"),
                    deterministic=sub.get("deterministic"),
                    radius_dm=sub.get("radius_dm"),
                    **{k:sub[k] for k in ("reference_grid","area_cost_m2") if k in sub},
                    **{k:item[k] for k in ("previous","measurement","strip_risk") if k in item},
                    **{k: item[k] for k in ("source", "measured", "decision", "boundary", "delta") if k in item},
                )
            )
    if ctl.get("wall_repair") and row["errors"]:
        from .layer_patch import retile
        from .layer_bays import shift

        # A bounded escalation after the original local and wider refits.
        # Never discard a verified incumbent or release any clinical constraint.
        for kind in ("partition", "span"):
            if kind == "partition" and row.get("gaps"):
                if policy is not None and row.get("balance", {}).get("protected_gap_m2", 0) > 0:
                    # retile covers every listed void. It cannot preserve this outdoor use.
                    trace.append(dict(scope=kind, accepted=False, status="reserved exterior",
                                      source=row["balance"]["pose"]))
                    continue
                change = retile(g, sizes, row, c["pitch"], seed, ctl["local"])
            elif kind == "span" and row["errors"][:1] == ["post/geometry review"]:
                change = shift(p, g, sizes, row["plan"], c["pitch"], seed, ctl["local"])
            else:
                continue
            event = dict(
                scope=kind,
                status=change["status"],
                accepted=False,
                changed=sorted(k for k in change.get("changed", []) if k in p["rooms"]),
                spaces=change.get("changed", []),
                conflicts=change.get("conflicts", row.get("gaps", [])),
            )
            trace.append(event)
            if "position" not in change:
                continue
            next_result = review_with_grid(p, g, sizes, change["position"], c["pitch"], seed)
            event["errors"] = next_result["errors"][:5]
            if policy is not None:
                from .floor_observation import compare
                if not compare(p, g, c, row, next_result, event):
                    continue
            if not next_result["errors"] or (
                kind == "partition" and next_result["errors"][:1] == ["post/geometry review"]
            ):
                row = next_result
                event["accepted"] = True
    if ctl.get("brief09") and row.get("plan") and row["errors"]:
        from .brief_grid import redistribute
        from .metric09 import recover
        row = recover(p,g,sizes,c,row,seed,trace)
        if row["errors"]:
            row = redistribute(p,g,sizes,c,row,ctl,seed,trace)
    return row, trace


def solve(p, d, ctl):
    original = p
    p = d.get("effective", p)
    g, sizes, c = d["graph"], d["sizes"], d["concept"]
    seed = ctl["seed"]
    start = perf_counter()
    partitioned = ctl.get("solver_mode") in ("partitioned-cells/1", "site-capacity/1")
    exact = ctl.get("solver_mode") in ("occupied-cells/1", "partitioned-cells/1", "site-capacity/1")
    skeleton=None
    reserve_ctl=ctl
    from . import commission_start
    joint_start=commission_start.eligible(p,g,ctl)
    if joint_start:
        reserve_ctl=ctl|dict(macro=0)
    elif exact and not partitioned and ctl.get("skeleton_seed"):
        # Reallocate, not increase, the original coarse budget.
        public={k:v for k,v in g["nodes"].items() if v["group"] in ("public","back")}
        links=[e for e in g["relations"]if e["a"] in public and(e["b"]in public or e["type"]=="interface")]
        half=ctl["macro"]*ctl.get("skeleton_share",.5)
        if not 0<half<=ctl["macro"]:raise ValueError("invalid skeleton reservation budget")
        skeleton=coordinate(p,dict(nodes=public,relations=links),{k:sizes[k]for k in public},{},
                            budget=half,seed=seed,exact=True,report_time=True)
        reserve_ctl=ctl|dict(macro=ctl["macro"]-half)
    if partitioned:
        _,_,units=compile_mass(g,sizes,c)
        coarse=dict(status="partitioned_actual_cells",deterministic=0)
    elif reserve_ctl["macro"]>0:
        coarse, units = reserve(p,g,sizes,c,reserve_ctl)
    else:
        _,_,units=compile_mass(g,sizes,c)
        coarse=dict(status="guide_budget_reallocated",deterministic=0,
                    reason="full room and grid search" if joint_start else "same coarse budget entirely assigned to actual public/controlled skeleton")
    report = dict(coarse=coarse, events=[], workers=4, solver_mode=ctl.get("solver_mode", "envelope/1"),
                  macro_guide_only=exact, skeleton_seed=skeleton)

    def stop(errors, **kw):
        return dict(errors=errors, seconds=round(perf_counter() - start, 4), search=report, **kw)

    if "state" not in coarse and not exact:
        return stop(["macro", coarse["status"]])
    guide = coarse.get("state")
    if guide is None:
        report["macro_exception"] = "Envelope guide unavailable or its budget reallocated; actual occupied-cell search retains original hard constraints"
    all_options, report["locals"] = local_options(g, sizes, units, guide, ctl)
    contacts = ctl.get("contacts")
    if contacts:
        from . import contacts11b

        cache = contacts11b.index(g, all_options, contacts)
        report["contacts"] = dict(policy=contacts, inventory=cache)
    invalid = [u for u, opts in all_options.items() if not (exact and len(units[u]) == 1) and not any(x["result"]["status"] == "verified" for x in opts)]
    if invalid:
        return stop(["local options exhausted", *invalid])
    # A one-room envelope has no internal ordering. Keep both dimensions live in
    # coordinate, rather than committing to a local port orientation. The working
    # graph only controls variable allocation. All audits see the original groups.
    singles = {u: ids[0] for u, ids in units.items() if len(ids) == 1}
    working = g | dict(
        nodes={k: (v | dict(group="back") if k in singles.values() else v) for k, v in g["nodes"].items()}
    )
    report["continuous_rooms"] = list(singles.values())
    branch = ctl.get("branch_policy") if "form" in c else None
    from . import branch_pool
    manifest, reprice, guide_faces = {}, False, None
    footprint = None
    if "commission09" in p:
        support = {k: support_span(c["pitch"]) for k, node in g["nodes"].items() if node["group"] == "back"}
        if guide is not None:
            manifest, costs = branch_pool.inventory_budget(units, sizes, all_options, coarse, c["pitch"])
        else:
            from .floor_policy import profile
            manifest, missing = {}, []
            for u, options in all_options.items():
                if len(units[u]) == 1:
                    continue
                manifest[u] = {j: profile(r) for j,r in enumerate(options) if r["result"]["status"]=="verified"}
                manifest[u] = {j:r for j,r in manifest[u].items() if r["max_short_dm"] <= support_span(c["pitch"])}
                if not manifest[u]:
                    missing.append(u)
            costs = dict(missing=missing, reallocate=False, support_dm=support_span(c["pitch"]),
                         basis="independent occupied-cell inventory without envelope admission")
            support.update({k: support_span(c["pitch"]) for k in singles.values()})
        report["inventory"] = costs
        if costs["missing"]:
            return stop(["no supported local inventory", *costs["missing"]])
        reprice = costs["reallocate"]
        if reprice:
            from .floor_concept import front
            guide_faces = {u: front(g, u, guide) for u in manifest}
            support.update({k: support_span(c["pitch"]) for k in singles.values()})
        footprint = ("assembly", None, support)
    observations = []
    measured = None
    baseline = None
    rejected = defaultdict(list)
    failed_contacts=[]
    previous_indices={}
    joint_units = set()
    blocked = {}
    if ctl.get("solver_mode") == "site-capacity/1":
        from .partitioned_floor import region_contract
        from .front_options import regional_choices
        from .port_compatibility import receiver_conflicts

        # Filter only impossible slots, keeping original indices for remapping,
        # measurements and repair. No new local searches or macro turns.
        for u, options in all_options.items():
            if u in singles:
                continue
            for j, row in enumerate(options):
                if row["result"]["status"] == "verified":
                    issues = receiver_conflicts(g, row, sizes)
                    if issues:
                        blocked.setdefault(u, {})[j] = issues
        if blocked:
            report["receiver_conflicts"] = blocked

        regions = region_contract(g, units, merge_shared_receivers=False)["regions"]
        joint_units = {u for region in regions if len(region["units"]) > 1 for u in region["units"]}
    for turn in range(ctl["rounds"]):
        # A feasible envelope may give a starting witness, never a final geometric
        # restriction. Without a macro guide admit actual-cell search immediately.
        cell_turn = exact and (guide is None or turn >= 2 or baseline is not None)
        pool = {}
        indices = {}
        focus=[]
        if cell_turn and failed_contacts and ctl.get("conflict_neighborhood"):
            from .conflict_neighborhood import focus_units
            focus=focus_units(g,failed_contacts,set(all_options)-set(singles),limit=6)
        for u, opts in all_options.items():
            if u in singles:
                continue
            if cell_turn:
                # Same local inventory and overall budget. Offer independent port/shape alternatives,
                # rather than treating the first envelope or the first local result as a fixed layout.
                valid = [j for j,r in enumerate(opts) if r["result"]["status"]=="verified"]
                if manifest:
                    valid = [j for j in valid if j in manifest[u]]
                # Rank the original contact families before dropping impossible
                # slots. Removing a whole family must not reset the surviving
                # family's ranked members to raw generation order.
                candidates = valid
                if u in blocked:
                    valid = [j for j in valid if j not in blocked[u]]
                    if not valid:
                        return stop(["no receiver-compatible local inventory", u])
                ids = valid[turn%min(4,len(valid)):] + valid[:turn%min(4,len(valid))]
                ids = ids[:min(len(ids), 1 + turn//2)]
                if u in joint_units and len(ids) < 2:
                    ranked = regional_choices(opts, candidates, sizes, c["pitch"], turn)
                    ids = [j for j in ranked if j in valid] or ids
                if focus and u in previous_indices:
                    if u in focus:
                        from .conflict_neighborhood import expand_portfolio
                        ids=expand_portfolio(opts,previous_indices[u],valid,limit=4)
                    else:
                        ids=list(previous_indices[u])
            elif reprice:
                ids = branch_pool.budget_pool(opts, [], guide[u], turn, manifest[u])
            else:
                if not turn and opts[0]["result"]["status"] == "verified":
                    ids = [0]
                else:
                    ids = [i + 1 for i in shortlist(opts[1:], max(0, turn - 1))] if len(opts) > 1 else []
                    if not ids:
                        ids = [0]
                if ctl.get("brief09"):
                    from .brief_grid import select_pool
                    ids=select_pool(opts,ids,sizes,c,turn)
                if branch in ("court", "reflow") and c.get("court") and turn in (1, 2, 4):
                    ids = branch_pool.fit_pool(opts, ids, guide[u], turn)
                if manifest:
                    ids = [i for i in ids if i in manifest[u]] or list(manifest[u])
            indices[u] = ids
            pool[u] = [opts[i] for i in ids]
        frozen = {}
        event = dict(turn=turn, options=indices, occupied_cells=cell_turn)
        if focus:
            event["conflict_neighborhood"]=dict(expanded=focus,unchanged_portfolios=sorted(set(indices)-set(focus)),
                                                origin=[e["id"]for e in failed_contacts])
        if manifest:
            event["reservation"] = "joint redistribution" if reprice else "joint verification"
        if contacts:
            event["contacts"] = dict(binding=contacts["binding"], status="no admitted position")
        stage = "screen" if branch in ("screen", "project") and turn == 2 else "direct"
        if branch:
            event["stage"] = stage
        if baseline and turn % 3 and not joint_start:
            base, gaps, old = baseline
            focus = {owner(g, k) for gap in gaps for k in gap["spaces"]}
            scope = focus if turn % 3 == 1 else linked_units(g, gaps)
            scope = {singles.get(k, k) for k in scope}
            if branch and observations:
                scope = branch_pool.release(g, observations, singles)
                event["observations"] = list(observations)
                for name in sorted(scope & pool.keys()):
                    ids = branch_pool.exchange(all_options[name], indices[name], old[name])
                    if manifest:
                        ids = [i for i in ids if i in manifest[name]]
                    indices[name] = ids
                    pool[name] = [all_options[name][i] for i in ids]
            for name, state in base["state"].items():
                if name in scope:
                    continue
                frozen[name] = state[:4]
                if name in old:
                    # state[4] indexes every rotation and reflection in the original pool.
                    # Reuse its exact order to freeze both shape and orientation.
                    indices[name] = list(old[name])
                    pool[name] = [all_options[name][index] for index in old[name]]
                    frozen[name].append(state[4])
            event["neighbourhood"] = dict(units=sorted(scope), fixed=sorted(frozen), gaps=gaps)
        token = tuple(tuple(v) for v in indices.values())

        def guards(m, r):
            structural_limits(m, r, branch_pool.proposal(c, stage) if branch else c)
            if "frontage" in c:
                from .joint_search import entry_limits

                entry_limits(m, r, c)
            if branch in ("court", "reflow") and c.get("court") and turn:
                branch_pool.section(m, r, g, sizes, c, turn)
            elif ctl.get("brief09") and turn in (1,2):
                from .brief_grid import section_option
                section_option(m,r,g,sizes,c,turn)
            if "area_policy" in d and not turn:
                from .programme_area import preferences

                # In the controlled study keep the non-contact costs identical across
                # arms. Member contacts are solved separately within this turn.
                review = [] if contacts else d["preference"]
                preferences(m, r, g, sizes, c, singles, review, d["main"])

        hint = None
        if guide is not None and (ctl.get("estimate_groups") and not turn or cell_turn and not baseline):
            # A coordinate hint is not a fixed decision. Do not use a coarse
            # dimension as the rotation index of a local candidate.
            hint = {singles.get(u, u): state[:2] + ([0] if u in pool else []) for u, state in guide.items()}
        if cell_turn and skeleton and "state"in skeleton and not frozen:
            from .skeleton_seed import connected_seeds
            generated,detail=connected_seeds(p,g,pool,skeleton["state"],singletons=singles,sizes=sizes)
            hint=(hint or {})|generated
            event["skeleton_hint"]=detail
        # Eager versus delayed propagation changes search order only.
        # Screen restoration and neighbourhood solves have the same admission test.
        eager = not ctl.get("brief09") or turn == 0 or ctl.get("all_turn_area", False) or reprice
        search = dict(guide_faces=guide_faces if turn == 0 else None, reserve_search=bool(reprice and turn))
        if measured and not frozen and reprice and turn:
            search["measured"] = measured
            event["wall_projection"] = dict(source=measured["pose"], wall_m2=measured["wall_m2"])
        q=None
        if joint_start:
            q=commission_start.start(p,g,working,sizes,c,ctl,turn,guards,event)
            if turn==0:
                macro=event["contact_growth"] if "contact_growth" in event and "reopened" not in event else event["initial"]
                coarse["deterministic"]=macro["deterministic"]
                joint_start=bool(q and "state" in q)
        if partitioned:
            from .regional_portfolio import solve_portfolios
            # Actual regional occupancy witnesses are independent of any fixed floor
            # skeleton. Joint macro chooses their relative locations and orientations.
            q=solve_portfolios(p,g,sizes,units,pool,singles,ctl,guards,seed=seed+turn,concept=c,budget=ctl["global"],
                       skeleton_budget=ctl["macro"]/ctl["rounds"])
            event["partitioned"]={"macro_budget":ctl["macro"]/ctl["rounds"],"global_budget":ctl["global"]}
        elif q is None:
            q = coordinate(
            p,
            working,
            sizes,
            pool,
            hint=hint,
            budget=ctl["global"],
            seed=seed + turn,
            excluded=rejected[token],
            exact=cell_turn,
            diagnose_contacts=bool(ctl.get("diagnose_contacts") and cell_turn),
            core_minimize_budget=ctl.get("core_minimize_budget",0) if cell_turn else 0,
            clearance=ctl["clearance"] if not cell_turn and turn % 2 and not (ctl.get("brief09") and turn==1) else 0,
            retain=frozen,
            constrain=guards,
            reserve_area=eager, footprint=footprint,
            report_time=bool(branch), **search,
        )
        if stage == "screen" and "state" in q and branch == "project":
            missed = branch_pool.conflicts(c, q["boxes"])
            left = ctl["global"] - q["deterministic"]
            if missed and left > 0:
                # The same turn, pool, seed and budget. Reintroduce all clauses
                # if the relaxed candidate cannot satisfy the design programme.
                event["screened_out"] = dict(candidate=q, conflicts=missed)
                stage = "direct"
                event["stage"] = "direct_after_screen"
                q = coordinate(
                    p, working, sizes, pool, budget=left, seed=seed+turn,
                    hint=hint, retain=frozen, constrain=guards, excluded=rejected[token],
                    clearance=0, report_time=True, exact=cell_turn, diagnose_contacts=bool(ctl.get("diagnose_contacts") and cell_turn),
                    reserve_area=eager, footprint=footprint, **search,
                )
        if ctl.get("brief09"):
            event.update(aggregate_area=footprint is not None, eager_area=eager)
        for key, rec in q.get("witness", {}).items():
            slot = indices[key][q["chosen"][key]]
            rec["index"] = slot
            if manifest and (rec["area_dm2"] != manifest[key][slot]["area_dm2"]
                             or rec["max_short_dm"] > costs["support_dm"]):
                raise ValueError("different selected local inventory")
        event["position"] = q
        report["events"].append(event)
        if "state" not in q:
            event.update(errors=[q["status"]])
            failed_contacts=q.get("assumption_diagnostic",{}).get("core",[])
            previous_indices={k:list(v)for k,v in indices.items()}
            continue
        rejected[token].append(q["state"])
        if branch:
            event["screen"] = branch_pool.conflicts(c, q["boxes"])
            if event["screen"]:
                event["errors"] = event["screen"]
                continue
        if frozen:
            changed = [k for k in p["rooms"] if baseline[0]["boxes"][k] != q["boxes"][k]]
            assert not any(owner(working, k) in frozen for k in changed)
            event["neighbourhood"]["changed_rooms"] = changed
        if contacts:
            consumed = q["deterministic"]
            if "screened_out" in event:
                consumed += event["screened_out"]["candidate"]["deterministic"]
            event["contacts"] = contacts11b.joint(
                g, contacts, cache, units, q, indices, frozen, ctl["global"] - consumed, seed + turn
            )
        repair_concept = c
        if stage == "screen" and branch == "project" and not footprint:
            # Extend delayed admission to the numerical repair only. This
            # retains any reserved court and never changes the acceptance intent.
            repair_concept = branch_pool.proposal(c, stage)
            event["repair_projection"] = True
        if branch == "reflow":
            repair_concept = repair_concept | dict(reflow=True)
        row, trace = assess(p, g, sizes, repair_concept, q, ctl, seed + turn, pressure=reprice)
        event.update(repair=trace, errors=row["errors"], gaps=row.get("gaps", []))
        if g.get("explicit_passages") and row.get("plan"):
            from .traffic_refit import observed
            event["refit"]=dict(measured=observed(row,p,g,sizes),plan=row["plan"])
        if footprint and row.get("plan"):
            from .floor_observation import capture
            event["assessed"] = capture(p, g, c, row)
            event["gaps"] = event["assessed"]["voids"]
            measured = event["assessed"]["balance"]
        if branch:
            observations.extend(event["gaps"])
        if event["gaps"] and not frozen:
            baseline = q, event["gaps"], indices
        if row["errors"]:
            continue
        intent = dict(version=g["version"], graph=g, sizes=sizes, concept=c, internal=d["internal"])
        if "area_policy" in d:
            intent.update(area_policy=d["area_policy"])
        check = measure(original, intent, row["plan"])
        if ctl.get("solver_mode") == "site-capacity/1":
            from .floor_check import passage_errors

            check["errors"].extend(passage_errors(row["plan"], g, sizes))
        event["errors"] = check["errors"]
        if not check["errors"]:
            if contacts:
                event["contacts"]["after_repairs"] = contacts11b.score(contacts, row["plan"])
            return stop([], plan=row["plan"], check=check, intent=intent)
    return stop(["search budget", *event["errors"][:5]])
