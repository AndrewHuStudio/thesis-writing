"""Place actual contact interfaces on freely located public spaces in a metric parcel."""

from itertools import combinations
from math import ceil
from time import perf_counter
from ortools.sat.python import cp_model as cp
from .orthogonal import FACES, dimensions, contact, separate
from .parcel import Parcel
from .packing import rotate
from .site import domain, approach_face
from .traffic import OPENINGS
from .floor_policy import Occupation, admit, profile


def rotations(offer):
    plan = offer["result"]["plan"]
    for turn in range(4):
        for reverse in [False, True]:
            rects = {}
            for k, r in plan["boxes"].items():
                a, b, c, d = rotate([round(v * 10) for v in r], turn)
                rects[k] = (-c, b, -a, d) if reverse else (a, b, c, d)
            base = [min(r[j] for r in rects.values()) for j in (0, 1)]
            cells = {k: [v - base[j % 2] for j, v in enumerate(r)] for k, r in rects.items()}
            faces = {}
            for eid, f in offer["ports"].items():
                i = (FACES.index(f) + turn) % 4
                faces[eid] = (2 - i) % 4 if reverse else i
            yield cells, faces


def merged_cell_sets(cells):
    """Rectangular decomposition of the actual union, never the enclosing box.
    Only perfectly touching rectangles with additive area can merge.
    """
    groups=[(frozenset([k]),list(r)) for k,r in sorted(cells.items())]
    def area(r):return (r[2]-r[0])*(r[3]-r[1])
    again=True
    while again:
        again=False
        for i,(a,x) in enumerate(groups):
            for j,(b,y) in enumerate(groups[i+1:],i+1):
                hull=[min(x[0],y[0]),min(x[1],y[1]),max(x[2],y[2]),max(x[3],y[3])]
                if area(hull)!=area(x)+area(y):continue
                if all(min(x[d+2],y[d+2])>max(x[d],y[d]) for d in (0,1)):continue
                groups=[z for k,z in enumerate(groups) if k not in (i,j)]+[(a|b,hull)]
                again=True;break
            if again:break
    return [sorted(a) for a,_ in groups]


def link_poses(m, q, key, options, guide_faces):
    """Try an argued side allocation for one turn. No former positions enter CP."""
    if not guide_faces:
        return
    desired = {k: FACES.index(f) for k, f in guide_faces.get(key, {}).items() if f}
    if not desired:
        return
    allowed = [(i,) for i, (_, faces, _) in enumerate(options) if desired.items() <= faces.items()]
    if allowed:
        m.add_allowed_assignments([q], allowed)


def reservation_search(m, budget, seed, workers, *, preferred=None):
    """One budget. Conditional wall guidance cannot prove the base model infeasible."""
    if m.has_objective():
        raise ValueError("Reservation search requires a satisfaction model")
    phases = []
    remaining = budget
    for level in (0, None):
        solver = cp.CpSolver()
        params = solver.parameters
        params.num_search_workers = workers
        params.random_seed = seed
        if level == 0:
            params.linearization_level = 0
        params.max_deterministic_time = budget / 4 if level == 0 else remaining
        projected = preferred is not None and level == 0
        trial = m
        if projected:
            trial = m.clone()
            trial.add(preferred)
        status = solver.solve(trial)
        used = solver.response_proto.deterministic_time
        phases.append(dict(linearization=params.linearization_level, status=solver.status_name(status),
                           limit=params.max_deterministic_time, deterministic=used,
                           branches=solver.num_branches, conflicts=solver.num_conflicts,
                           lp_iterations=solver.response_proto.num_lp_iterations))
        if preferred is not None:
            phases[-1]["projected"] = projected
        remaining -= used
        if projected and status == cp.INFEASIBLE:
            status = cp.UNKNOWN
        if status != cp.UNKNOWN or remaining <= 0:
            break
    return solver, status, phases


def shared_wall(m, row, rects, enabled=1):
    """Physical adjacency only. No door margin or artificial access permission."""
    a,b=(rects[row[k]]for k in ("a","b"))
    width=ceil(10*row.get("width",1.2)-1e-7)
    flags=[]
    for i in range(4):
        j=1-i%2;f=m.new_bool_var("shared-wall/"+row["id"])
        flags.append(f);m.add(a[i]==b[(i+2)%4]).only_enforce_if(f)
        for x in (a,b):
            for y in (a,b):
                m.add(x[j+2]>=y[j]+width).only_enforce_if(f)
    m.add(sum(flags)==enabled)

def shrink_contact_core(model, ids, metadata, *, budget=1.0, seed=0):
    """Bounded diagnostic only. Every published solve still enforces all gates/contacts.
    Return sufficient core and proof trace; never return a relaxed placement."""
    core=list(ids);remaining=budget;trace=[]
    # First remove entire sets incident to a common endpoint; finish with
    # individual clauses. UNKNOWN is not evidence of dispensability.
    groups={}
    for i in core:
        e=metadata[i]
        for name in (e["a"],e["b"]):
            groups.setdefault(name,[]).append(i)
    sequence=[v for v in sorted(groups.values(),key=lambda a:-len(a)) if len(v)>1]
    sequence += [[i]for i in core]
    for omit in sequence[:24]:
        if remaining<=0:break
        gone=set(omit)&set(core)
        if not gone:continue
        selected=[i for i in core if i not in gone]
        trial=model.clone();trial.clear_assumptions()
        trial.add_assumptions([trial.get_bool_var_from_proto_index(i)for i in selected])
        s=cp.CpSolver();s.parameters.num_search_workers=1;s.parameters.random_seed=seed
        s.parameters.max_deterministic_time=min(.12,remaining)
        state=s.solve(trial);used=s.response_proto.deterministic_time
        trace.append(dict(omitted=[metadata[i]["id"]for i in gone],status=s.status_name(state),deterministic=used))
        remaining-=max(used,0.001)
        if state==cp.INFEASIBLE:core=selected
    return core,dict(trace=trace,deterministic_budget=budget,remaining=max(remaining,0),
                     minimality="bounded deletion tests; UNKNOWN does not prove minimality")

def sparse_pairs(count):
    pairs = count * (count - 1) // 2
    params = cp.CpSolver().parameters
    return pairs > getattr(params, "max_pairs_pairwise_reasoning_in_no_overlap_2d", pairs)


def coordinate(
    p,
    g,
    sizes,
    offers,
    *,
    budget=2,
    exact=False,
    seed=0,
    limits=None,
    excluded=(),
    workers=1,
    clearance=0,
    hint=None,
    wide=(),
    retain=None,
    constrain=None,
    reserve_area=True,
    report_time=False,
    reserve_search=False,
    reservation_minima=None,
    footprint=None,
    guide_faces=None,
    measured=None,
    diagnose_contacts=False,
    core_minimize_budget=0,
    compact_occupancy=False,
    frontage_probe=False,
    pose_domains=None,
    pose_pairs=(),
    gate_anchor_tolerance=None,
    initial_pitch=None,
    receiver_network=None,
):
    start = perf_counter()
    fronts = None
    initial = initial_pitch is not None
    if initial:
        if offers or not exact or diagnose_contacts or gate_anchor_tolerance is not None:
            raise ValueError("joint start requires unobstructed room variables and hard contacts")
        from .floor_policy import allowance, axis_area
        from .receiver_fronts import ReceiverFronts, max_span
        areas = []
        capacity = ReceiverFronts()
        neighbours = {k: set() for k in g["nodes"]}
    elif exact and gate_anchor_tolerance is not None and not diagnose_contacts:
        from .receiver_fronts import ReceiverFronts, max_span

        fronts = ReceiverFronts()
    m = cp.CpModel()
    parcel = Parcel(domain(p), 0.24)
    X, Y, U, V = [round(x * 10) for x in domain(p).bounds]

    def var(name, lo=min(0, X, Y), hi=max(U, V)):
        return m.new_int_var(lo, hi, name)

    rects = {}
    regions = {}
    intervals = [[], []]

    def reserve(name, r):
        x, y, u, v = r
        parcel.contain(m, r)
        for j in (0, 1):
            w = var("span", 1)
            a, b = var("start"), var("end")
            m.add(a == r[j])
            m.add(b == r[j + 2])
            intervals[j].append(m.new_interval_var(a, w, b, name))

    # In the opt-in commission study account for occupied floor area while choosing
    # units. Offers may be non-rectangular; charge their occupied cells, not envelopes.
    ledger = None
    if footprint is not None or reservation_minima is not None or ("commission09" in p and offers):
        label, minima, support = footprint or ("assembly", None, None)
        ledger = Occupation(p, label, reservation_minima if reservation_minima is not None else minima, support)
    public = {k for k, v in g["nodes"].items() if v["group"] in {"public", "back"}}
    public_dimensions={}
    optimize_traffic = bool(p.get("traffic_design") and exact and constrain and not ledger)
    net_costs=[]
    for k in sorted(public):
        x, y = var("x"), var("y")
        w, h = var("w", 1), var("h", 1)
        public_dimensions[k]=(w,h)
        spec = sizes[k]
        traffic=k in p.get("traffic_design",{}).get("nodes",())
        effective=spec if traffic else spec | dict(area=spec["area"] + 1)
        slack = dimensions(m, k, effective, w, h)
        if initial:
            areas.append(axis_area(effective, slack, w, h))
        if optimize_traffic:
            from .traffic_refit import objective
            net_costs.append(objective(m,k,effective,slack,traffic))
        if fronts or (initial and frontage_probe):
            limit = max_span(spec)
            m.add(w <= limit)
            m.add(h <= limit)
        if ledger:
            ledger.cell(k, spec, slack, w, h)
        if initial:
            # Expose both ends to precedence propagation across contact cycles.
            u, v = var("u"), var("v")
            m.add(u == x + w)
            m.add(v == y + h)
            regions[k] = rects[k] = [x, y, u, v]
        else:
            regions[k] = rects[k] = [x, y, x + w, y + h]
        reserve(k, rects[k])
    if reservation_minima is not None:
        if offers or set(reservation_minima) - public:
            raise ValueError("reservation minima require mass nodes")
        ledger.apply(m)
    choices = {}
    compact_receipt = {}
    candidates = {}
    face = {}
    for key, items in sorted(offers.items()):
        options = []
        for i, d in enumerate(items):
            if d["result"]["status"] == "verified":
                options.extend((cells, faces, i) for cells, faces in rotations(d))
        if not options:
            return dict(status="missing_embedding", unit=key)
        candidates[key] = options
        q = choices[key] = var(key, 0, len(options) - 1)
        link_poses(m, q, key, options, guide_faces)
        if pose_domains is not None and key in pose_domains:
            m.add_allowed_assignments([q],[(i,)for i in pose_domains[key]])

        def select(values):
            if len(set(values)) == 1:
                return values[0]
            out = var(key, min(values), max(values))
            m.add_element(q, values, out)
            return out

        x, y = var("x"), var("y")
        spans = [select([max(r[j] for r in cells.values()) for cells, _, _ in options]) for j in (2, 3)]
        if ledger:
            ledger.offer(key, q, options, select, reserve_area)
        regions[key] = [x, y, x + spans[0], y + spans[1]]
        if limits and key in limits:
            for j, cap in enumerate(limits[key]):
                m.add(spans[j] <= round(10 * cap))
        if not exact:
            reserve(key, regions[key])
        ports = {e["a"] for e in items[0]["graph"]["relations"] if e["type"] == "interface"}
        ports |= {k for e in g["relations"]if e["type"]=="wall"and e["level"]=="must"for k in (e["a"],e["b"])if k in options[0][0]}
        for k in options[0][0]:
            if not exact and k not in ports:
                continue
            rects[k] = [(x, y)[j % 2] + select([c[k][j] for c, _, _ in options]) for j in range(4)]
            if exact and not compact_occupancy:
                reserve(k, rects[k])
        if exact and compact_occupancy:
            groups=merged_cell_sets(options[0][0])
            def bounds(cells,keys):
                r=[min(cells[k][i]for k in keys)for i in (0,1)]+[max(cells[k][i]for k in keys)for i in (2,3)]
                area=(r[2]-r[0])*(r[3]-r[1])
                return r,area==sum((cells[k][2]-cells[k][0])*(cells[k][3]-cells[k][1])for k in keys)
            # All offered rotations/shapes must witness the identical occupied union.
            if not all(bounds(cells,ks)[1]for cells,_,_ in options for ks in groups):
                groups=[[k]for k in options[0][0]]
            for i,ks in enumerate(groups):
                z=[bounds(cells,ks)[0]for cells,_,_ in options]
                r=[(x,y)[j%2]+select([a[j]for a in z])for j in range(4)]
                reserve(key+"/occupied/"+str(i),r)
            compact_receipt[key]=dict(rooms=len(options[0][0]),actual_cells=len(groups),members=groups)
        for eid in options[0][1]:
            face[key, eid] = select([f[eid] for _, f, _ in options])
    for a,b,allowed in pose_pairs:
        m.add_allowed_assignments([choices[a],choices[b]],allowed)
    m.add_no_overlap_2d(*intervals)
    if not exact:
        for a, b in combinations(regions.values(), 2):
            separate(m, [x[j + 2] <= y[j] for x, y in ((a, b), (b, a)) for j in (0, 1)])
    if clearance:
        for ka, kb in combinations(regions, 2):
            a, b = regions[ka], regions[kb]
            for j in (0, 1):
                i = 1 - j
                for x, y in [(a, b), (b, a)]:
                    gap = y[j] - x[j + 2]
                    width = 76 if (ka, kb, j) in wide or (kb, ka, j) in wide else round(clearance * 10)
                    separate(m, [gap <= 0, gap >= width, x[i] >= y[i + 2], y[i] >= x[i + 2]])
    for key, r in (retain or {}).items():
        for x, v in zip(regions[key], r):
            m.add(x == v)
        if len(r) > 4:
            m.add(choices[key] == r[4])
    if hint:
        for k, r in hint.items():
            for j in (0, 1):
                m.add_hint(regions[k][j], r[j])
            if k in choices:
                m.add_hint(choices[k], r[-1])
            elif k in public_dimensions and len(r)>=4:
                for j,v in enumerate(public_dimensions[k]):
                    m.add_hint(v,r[j+2]-r[j])
    for record in excluded:
        variables = []
        for k in record:
            variables.extend(regions[k])
            if k in choices:
                variables.append(choices[k])
        separate(m, [v != n for v, n in zip(variables, sum(record.values(), []))])
    gates = {}
    assumptions = {}
    gate_flags = {}
    def assume(edge):
        if not diagnose_contacts:
            return None
        flag = m.new_bool_var("required/"+edge["id"])
        m.add_assumption(flag)
        assumptions[flag.index] = dict(id=edge["id"],a=edge["a"],b=edge["b"],kind=edge["type"],roles=edge["roles"])
        return flag
    def guard(expr,flag):
        clause=m.add(expr)
        if flag is not None:
            clause.only_enforce_if(flag)
        return clause
    for e in g["relations"]:
        a, b = e["a"], e["b"]
        if e["type"] == "interface":
            i = approach_face(p, b[1:])
            if FACES[i] != e.get("face", FACES[i]):
                return dict(status="direction_conflict", relation=e)
            flag=assume(e)
            gate_flags[e["id"]]=flag
            handle = (g["nodes"][a]["group"], e["id"])
            if handle in face:
                guard(face[handle] == i,flag)
            # Clear exterior approach perpendicular to the road-facing door.
            j = 1 - i % 2
            margin = ceil(e.get("width", 1.1) * 5) + (11 if constrain and (e.get("primary") or b == "@main") else 6)
            u = var("gate")
            if gate_anchor_tolerance is not None:
                from .site import anchors
                from math import floor
                lateral=anchors(p)[b[1:]][j]*10
                tolerance=gate_anchor_tolerance*10
                guard(u>=ceil(lateral-tolerance-1e-7),flag)
                guard(u<=floor(lateral+tolerance+1e-7),flag)
            guard(u >= rects[a][j] + margin,flag)
            guard(u <= rects[a][j + 2] - margin,flag)
            for k, cell in (rects if exact else regions).items():
                if k == a or k == g["nodes"][a]["group"]:
                    continue
                outside = cell[i] >= rects[a][i] if i < 2 else cell[i] <= rects[a][i]
                if flag is None:
                    separate(m, [outside, cell[j + 2] <= u - margin, cell[j] >= u + margin])
                else:
                    separate(m,[outside,cell[j+2]<=u-margin,cell[j]>=u+margin],flag)
            for k, (v, other, _) in gates.items():
                if other == a:
                    from .site import anchors

                    previous = next(link["b"][1:] for link in g["relations"] if link["id"] == k)
                    order = anchors(p)[previous][j] < anchors(p)[b[1:]][j]
                    clause=m.add(u >= v + 40 if order else v >= u + 40)
                    if flag is not None:
                        clause.only_enforce_if([flag,gate_flags[k]])
            if initial and frontage_probe:
                capacity.gate(a,i,b,margin)
            if fronts:
                fronts.gate(a, i, b, margin)
            gates[e["id"]] = (u, a, i)
            continue
        if a not in public and b not in public and g["nodes"][a]["group"] == g["nodes"][b]["group"]:
            continue
        if e["type"]=="wall" and e["level"]=="must":
            flag=assume(e)
            shared_wall(m,e,rects,1 if flag is None else flag)
            continue
        if e["type"] not in OPENINGS or e["level"] != "must":
            continue
        flag=assume(e)
        q, centre, width = contact(m, e, rects, {}, [U, V], {}, [], 1 if flag is None else flag)
        if initial:
            neighbours[a].add(b)
            neighbours[b].add(a)
            capacity.link(m, e, q, centre, width, public)
        if fronts:
            fronts.link(m, e, q, centre, width, public)
        for end in (a, b):
            handle = (g["nodes"][end]["group"], e["id"])
            if handle in face:
                for flag, _, _, i in q:
                    m.add(face[handle] == ((i + 2) % 4 if end == b else i)).only_enforce_if(flag)
    if fronts:
        fronts.apply(m, public_dimensions)
    if "commission09" in p:
        from .brief_grid import controls

        controls(m, regions, p, g, gates)
        if offers and reserve_area:
            if guide_faces or reserve_search:
                ledger.tighten(m, regions)
            else:
                ledger.apply(m)
    if constrain is not None:
        constrain(m, regions)
    if initial:
        from .traffic_refit import grid
        # NoOverlap2D always covers every room. Once the solver's pairwise
        # reasoning budget is exceeded, duplicate only the disjunctions for
        # neighbours competing for the same receiver, never restrict poses.
        sparse = sparse_pairs(len(regions))
        for a,b in combinations(regions, 2):
            if b not in neighbours[a] and (not sparse or neighbours[a] & neighbours[b]):
                separate(m, [regions[i][j+2] <= regions[k][j]
                             for i,k in ((a,b),(b,a)) for j in (0,1)])
        capacity.apply(m, {k: [x[2]-x[0], x[3]-x[1]] for k,x in regions.items()})
        axes = grid(m, None, regions, regions, 0, initial_pitch, [], parcel=(X,Y,U,V))
        allowance(m, areas, p)
        if receiver_network is not None:
            from .contact_growth import propagate
            propagate(m, regions, sizes, capacity, receiver_network)
    elif net_costs and not m.has_objective():
        # In dm², charge surplus traffic and lost programme fit together.
        m.minimize(sum(net_costs))
    if reserve_search:
        preferred = None
        if measured and ledger and ledger.enforced:
            from .floor_policy import axis_limit

            preferred = sum(ledger.items.values()) <= axis_limit(p, measured)
        solver, status, phases = reservation_search(m, budget, seed, workers, preferred=preferred)
    else:
        solver = cp.CpSolver()
        solver.parameters.max_deterministic_time = budget
        solver.parameters.random_seed = seed
        solver.parameters.num_search_workers = workers
        if frontage_probe or (initial and not sparse):
            solver.parameters.linearization_level = 0
        if initial and not sparse and hasattr(solver.parameters, "no_overlap_2d_boolean_relations_limit"):
            # All pairs already have explicit face or separation literals.
            # Keep the global propagator without a second Boolean encoding.
            solver.parameters.no_overlap_2d_boolean_relations_limit = 0
        status = solver.solve(m)
    elapsed = sum(p["deterministic"] for p in phases) if reserve_search else solver.response_proto.deterministic_time
    if ledger:
        solver, status, account, extra = admit(
            m, regions, ledger, solver, status, budget - elapsed,
            seed, workers, reservation_search,
        )
        elapsed += extra
    if status == cp.MODEL_INVALID:
        raise ValueError(m.validate())
    result = dict(
        status=solver.status_name(status),
        budget=budget,
        seed=seed,
        exact=exact,
        workers=workers,
        wide=sorted(wide),
        clearance=clearance,
        seconds=perf_counter() - start,
    )
    if compact_occupancy:
        result["compact_occupation"] = compact_receipt
    if ledger:
        result["occupation"] = account
    if reserve_search:
        result["phases"] = phases + (account.get("separation", []) if ledger else [])
    if reserve_search or report_time or ledger:
        result["deterministic"] = elapsed
    if initial:
        result["frontage_probe"] = frontage_probe
        result["propagation"] = dict(shared_receivers_only=sparse, cells=len(regions),
                                     variables=len(m.proto.variables), constraints=len(m.proto.constraints),
                                     branches=solver.num_branches, conflicts=solver.num_conflicts)
    if diagnose_contacts:
        result["assumption_diagnostic"]=dict(total=len(assumptions),all_enabled=True,
             scope="CP contact/gate assumptions; baseline physical geometry and safety constraints retained")
        if status==cp.INFEASIBLE:
            core=solver.sufficient_assumptions_for_infeasibility()
            known_core=[i for i in core if i in assumptions]
            if known_core and core_minimize_budget:
                known_core,proof=shrink_contact_core(m,known_core,assumptions,budget=core_minimize_budget,seed=seed)
                result["assumption_diagnostic"]["shrink_proof"]=proof
            result["assumption_diagnostic"]["core"]=[assumptions[i] for i in known_core]
            result["assumption_diagnostic"]["classification"]="sufficient conflict subset, not guaranteed minimum" if core else "base constraints suffice without assumed contacts"
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return result
    val = solver.value
    record = {
        k: [val(v) for v in r] + ([val(choices[k])] if k in choices else []) for k, r in regions.items()
    }
    placed = {k: [val(v) / 10 for v in r] for k, r in rects.items()}
    for key, q in choices.items():
        cells, faces, index = candidates[key][val(q)]
        if ledger:
            witness = profile(offers[key][index], cells, faces)
            witness.update(slot=index, rotation=val(q) % 8)
            result.setdefault("witness", {})[key] = witness
        for k, r in cells.items():
            placed[k] = [(v + record[key][j % 2]) / 10 for j, v in enumerate(r)]
    if fronts:
        result["landing_intervals"] = fronts.witness(val, placed)
    if initial:
        result["reference_grid"] = [sorted({val(x)/10 for x in axis}) for axis in axes]
        result["area_cost_m2"] = val(sum(net_costs))/100
    return result | dict(
        boxes=placed,
        gates={k: [val(v) / 10, i] for k, (v, _, i) in gates.items()},
        state=record,
        chosen={k: candidates[k][val(v)][2] for k, v in choices.items()},
    )
