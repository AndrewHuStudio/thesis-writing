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

    trial = coordinate(p, graph, spans, {}, seed=ctl["seed"], budget=ctl["macro"],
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
            minima = {
                u: sum(ceil(sizes[k]["area"] * 100 - 1e-7) for k in ids)
                for u, ids in units.items() if u not in single
            }
            trial = coordinate(p, graph, spans, {}, seed=ctl["seed"], budget=left, constrain=fit,
                               reserve_search=True, reservation_minima=minima)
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


def assess(p, g, sizes, c, q, ctl, seed):
    row = review_with_grid(p, g, sizes, q, c["pitch"], seed)
    trace = []
    if "frontage" in c and row.get("gaps"):
        from .joint_search import seam_repair

        row, trace = seam_repair(p, g, sizes, c, q, row, seed)
    if row.get("gaps"):

        def limits(m, r):
            structural_limits(m, r, c)

        row, repair = refit(p, g, sizes, q, row, ctl, seed, constrain=limits, evaluate=review_with_grid)
        for item in repair:
            sub = item["position"]
            before = q["boxes"]
            changed = sorted(k for k in p["rooms"] if k in sub.get("boxes", {}) and sub["boxes"][k] != before[k])
            trace.append(
                dict(
                    scope=item["scope"],
                    gaps=item["source_gaps"],
                    status=sub["status"],
                    changed=changed,
                    accepted=item.get("accepted", False),
                )
            )
    if ctl.get("wall_repair") and row["errors"]:
        from .layer_patch import retile
        from .layer_bays import shift

        # A bounded escalation after the original local and wider refits.
        # Never discard a verified incumbent or release any clinical constraint.
        for kind in ("partition", "span"):
            if kind == "partition" and row.get("gaps"):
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
    coarse, units = reserve(p, g, sizes, c, ctl)
    report = dict(coarse=coarse, events=[], workers=4)

    def stop(errors, **kw):
        return dict(errors=errors, seconds=round(perf_counter() - start, 4), search=report, **kw)

    if "state" not in coarse:
        return stop(["macro", coarse["status"]])
    guide = coarse["state"]
    all_options, report["locals"] = local_options(g, sizes, units, guide, ctl)
    contacts = ctl.get("contacts")
    if contacts:
        from . import contacts11b

        cache = contacts11b.index(g, all_options, contacts)
        report["contacts"] = dict(policy=contacts, inventory=cache)
    invalid = [u for u, opts in all_options.items() if not any(x["result"]["status"] == "verified" for x in opts)]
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
    if branch:
        from . import branch_pool
    observations = []
    baseline = None
    rejected = defaultdict(list)
    for turn in range(ctl["rounds"]):
        pool = {}
        indices = {}
        for u, opts in all_options.items():
            if u in singles:
                continue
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
            indices[u] = ids
            pool[u] = [opts[i] for i in ids]
        frozen = {}
        event = dict(turn=turn, options=indices)
        if contacts:
            event["contacts"] = dict(binding=contacts["binding"], status="no admitted position")
        stage = "screen" if branch in ("screen", "project") and turn == 2 else "direct"
        if branch:
            event["stage"] = stage
        if baseline and turn % 3:
            base, gaps, old = baseline
            focus = {owner(g, k) for gap in gaps for k in gap["spaces"]}
            scope = focus if turn % 3 == 1 else linked_units(g, gaps)
            scope = {singles.get(k, k) for k in scope}
            if branch and observations:
                scope = branch_pool.release(g, observations, singles)
                event["observations"] = list(observations)
                for name in sorted(scope & pool.keys()):
                    ids = branch_pool.exchange(all_options[name], indices[name], old[name])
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
        if ctl.get("estimate_groups") and not turn:
            # A coordinate hint is not a fixed decision. Do not use a coarse
            # dimension as the rotation index of a local candidate.
            hint = {singles.get(u, u): state[:2] + ([0] if u in pool else []) for u, state in guide.items()}
        q = coordinate(
            p,
            working,
            sizes,
            pool,
            hint=hint,
            budget=ctl["global"],
            seed=seed + turn,
            excluded=rejected[token],
            clearance=ctl["clearance"] if turn % 2 and not (ctl.get("brief09") and turn==1) else 0,
            retain=frozen,
            constrain=guards,
            reserve_area=(not ctl.get("brief09") or turn==0 or ctl.get("all_turn_area",False)),
            report_time=bool(branch),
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
                    clearance=0, report_time=True,
                    reserve_area=(not ctl.get("brief09") or ctl.get("all_turn_area",False)),
                )
        if ctl.get("brief09"):
            event["aggregate_area"]=turn==0 or ctl.get("all_turn_area",False)
        event["position"] = q
        report["events"].append(event)
        if "state" not in q:
            event.update(errors=[q["status"]])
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
        if stage == "screen" and branch == "project":
            # Extend delayed admission to the numerical repair only. This
            # retains any reserved court and never changes the acceptance intent.
            repair_concept = branch_pool.proposal(c, stage)
            event["repair_projection"] = True
        if branch == "reflow":
            repair_concept = repair_concept | dict(reflow=True)
        row, trace = assess(p, g, sizes, repair_concept, q, ctl, seed + turn)
        event.update(repair=trace, errors=row["errors"], gaps=row.get("gaps", []))
        if branch:
            observations.extend(row.get("gaps", []))
        if row.get("gaps") and not frozen:
            baseline = q, event["gaps"], indices
        if row["errors"]:
            continue
        intent = dict(version=g["version"], graph=g, sizes=sizes, concept=c, internal=d["internal"])
        if "area_policy" in d:
            intent.update(area_policy=d["area_policy"])
        check = measure(original, intent, row["plan"])
        event["errors"] = check["errors"]
        if not check["errors"]:
            if contacts:
                event["contacts"]["after_repairs"] = contacts11b.score(contacts, row["plan"])
            return stop([], plan=row["plan"], check=check, intent=intent)
    return stop(["search budget", *event["errors"][:5]])
