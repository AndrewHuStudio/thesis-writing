"""Optional second phase of a single assembly turn. No door or sizing objective."""

from itertools import product
from math import ceil
from ortools.sat.python import cp_model as cp
from shapely import box, union_all
from .coordination_graph import rotations
from .floor_concept import owner
from .form_lines import spans
from .traffic import OPENINGS
from .validation import fingerprint, measure


def inputs(d, binding, mode):
    if mode not in ("off", "equal", "rank") or not binding:
        raise ValueError("Missing contact policy or intent")
    edges = []
    for e in d["preference"]:
        if e["action"] != "prefer":
            continue
        a, b = [d["main"] if e[t] == "FOY" else e[t] for t in ("a", "b")]
        if a == b or {a, b} - d["graph"]["nodes"].keys():
            raise ValueError("Unresolved contact endpoints")
        edges.append(
            dict(
                id=e["id"], a=a, b=b, logit=e["logit"], weight=0 if mode == "off" else e["frontage_weight"]
            )
        )
    return dict(mode=mode, binding=binding, approved=fingerprint(d["preference"]), edges=edges)


def overlap(a, b):
    for j in (0, 1):
        if a[j] == b[j + 2] or a[j + 2] == b[j]:
            return max(0, min(a[3 - j], b[3 - j]) - max(a[1 - j], b[1 - j]))
    return 0


def score(cfg, plan):
    r = spans(plan["boxes"])
    total = 0
    detail = {}
    for e in cfg["edges"]:
        a, b = e["a"], e["b"]
        width = overlap(r[a], r[b])
        hit = e["weight"] if width >= 18 else 0
        detail[e["id"]] = dict(
            wall_dm=width,
            credit=hit,
            openings=[x["id"] for x in plan.get("doors", []) if {x["a"], x["b"]} == {a, b}],
        )
        total += hit
    return dict(value=total, detail=detail)


def potential(r, edges):
    """Which approved endpoints can be exposed on each side of this inventory pose?"""
    boundary = [(min if i < 2 else max)(b[i] for b in r.values()) for i in range(4)]
    return [
        sum(
            e["weight"]
            for e in edges
            for k in (e["a"], e["b"])
            if k in r and r[k][i] == boundary[i] and r[k][3 - i % 2] - r[k][1 - i % 2] >= 18
        )
        for i in range(4)
    ]


def index(g, options, cfg):
    """A parallel index, never prune the feasibility inventory for a soft edge."""
    wanted = {owner(g, e[s]) for e in cfg["edges"] for s in ("a", "b")}
    groups = {}
    for u, opts in options.items():
        if u not in wanted:
            continue
        groups[u] = {}
        for n, z in enumerate(opts):
            if z["result"]["status"] == "verified":
                groups[u][n] = [potential(boxes, cfg["edges"]) for boxes, _ in rotations(z)]
    return groups


def pose(src, turn):
    item = dict(result=dict(plan=dict(boxes=src)), ports={})
    cells = list(rotations(item))[turn][0]
    base = spans(src)
    origin = [min(b[j] for b in base.values()) for j in range(2)]
    return {k: [x + origin[j % 2] for j, x in enumerate(b)] for k, b in cells.items()}


def shell(cells):
    return union_all([box(*b) for b in cells.values()])


def choices(src, indexed, chosen):
    # Absolute offer order survives frozen pools. Relative transforms apply to the
    # actual pose, which may have been rotated already by the joint solver.
    base = spans(src)
    yield 0, base
    if chosen not in indexed or len(src) == 1:
        return
    shape = shell(base)
    seen = {fingerprint(base)}
    for i in range(1, 8):
        row = pose(src, i)
        key = fingerprint(row)
        if key not in seen and shape.equals(shell(row)):
            seen.add(key)
            yield i, row


def joint(g, cfg, cache, units, q, ids, fixed, available, seed):
    """One finite orientation choice per selected unit, coupled by actual room contacts."""
    before = score(cfg, q)
    info = dict(
        binding=cfg["binding"],
        budget=max(0, available),
        incumbent=before,
        selected={},
        options={},
        deterministic=0.0,
    )
    if available <= 0.001 or not any(e["weight"] for e in cfg["edges"]):
        info["status"] = "no residual budget" if available <= 0.001 else "objective off"
        return info
    m = cp.CpModel()
    cells = spans(q["boxes"])
    variants = {}
    moved = []
    for u, slot in sorted(q["chosen"].items()):
        if u in fixed or u not in cache:
            continue
        chosen = ids[u][slot]
        src = {k: q["boxes"][k] for k in units[u]}
        rows = list(choices(src, cache[u], chosen))

        # Map the absolute inventory index to the rotated contact facing the opposite endpoint.
        # This only orders search hints, never removes a non-facing feasible option.
        def facing(rec):
            faces = potential(rec[1], cfg["edges"])
            if faces not in cache[u][chosen]:
                raise ValueError("pose does not belong to the selected offer")
            weights = 0
            for e in cfg["edges"]:
                a, b = e["a"], e["b"]
                if b in src:
                    a, b = b, a
                if a not in src or b in src:
                    continue
                r = rec[1][a]
                x = cells[b]
                weights += sum(
                    faces[j] for j in range(4) if (x[(j + 2) % 4] - r[j]) * (1 if j < 2 else -1) <= 0
                )
            return weights

        rows.sort(key=lambda rec: -facing(rec))
        info["options"][u] = dict(offer=chosen, turns=[n for n, _ in rows])
        if len(rows) == 1:
            continue
        variants[u] = []
        for turn, r in rows:
            v = m.new_bool_var(u + ":" + str(turn))
            m.add_hint(v, int(turn == rows[0][0]))
            variants[u].append((turn, r, v))
            if turn:
                moved.append(v)
        m.add_exactly_one(v for _, _, v in variants[u])

    def assignments(a, b):
        scope = sorted({owner(g, k) for k in (a, b)} & variants.keys())
        for items in product(*(variants[u] for u in scope)):
            form = {k: r for _, patch, _ in items for k, r in patch.items()}
            yield overlap(form.get(a, cells[a]), form.get(b, cells[b])), [v for _, _, v in items]

    # Existing outside portals remain fixed. All cross-group clinical contacts
    # stay mandatory, including ones not under study. Recheck the final cuts too.
    for e in g["relations"]:
        if e["type"] not in OPENINGS or e["level"] != "must":
            continue
        a, b = e["a"], e["b"]
        if e["type"] == "interface":
            for _, patch, v in variants.get(owner(g, a), []):
                if patch[a] != cells[a]:
                    m.add(v == 0)
            continue
        if owner(g, a) == owner(g, b):
            continue
        required = ceil(10 * e.get("width", 1.8 if e["type"] == "open" else 1.1) + 4.8)
        for width, lits in assignments(a, b):
            if width < required and lits:
                m.add_bool_or([v.Not() for v in lits])
    terms = []
    for e in cfg["edges"]:
        feasible = 0
        for width, lits in assignments(e["a"], e["b"]):
            if width < 18:
                continue
            feasible += 1
            hit = m.new_bool_var(e["id"])
            m.add_bool_and(lits).only_enforce_if(hit)
            m.add_bool_or([v.Not() for v in lits] + [hit])
            terms.append(e["weight"] * hit)
        info.setdefault("geometric_pairs", {})[e["id"]] = feasible
    m.maximize((len(variants) + 1) * sum(terms) - sum(moved))
    s = cp.CpSolver()
    s.parameters.max_deterministic_time = available
    s.parameters.num_search_workers = 1
    s.parameters.random_seed = seed
    status = s.solve(m)
    if status == cp.MODEL_INVALID:
        raise ValueError(m.validate())
    info.update(status=s.status_name(status), deterministic=s.response_proto.deterministic_time)
    if status in (cp.OPTIMAL, cp.FEASIBLE):
        for u, items in variants.items():
            for n, patch, v in items:
                if s.value(v) and n:
                    info["selected"][u] = n
        info["credit"] = sum(s.value(t) for t in terms)
        if info["credit"] <= before["value"]:
            info["selected"] = {}
    return info


def apply_choice(g, plan, selected, units):
    from .fit_detail import cuts
    from .layer_patch import schedule

    boxes = dict(plan["boxes"])
    for u, n in selected.items():
        src = {k: boxes[k] for k in units[u]}
        trial = pose(src, n)
        if not shell(spans(src)).equals(shell(trial)):
            return None
        boxes.update({k: [v / 10 for v in b] for k, b in trial.items()})
    item = dict(boxes=boxes, gates=schedule(plan))
    doors = cuts(g, item)
    gates = {e["id"]: e for e in plan["doors"] if e["kind"] == "interface"}
    for d in doors:
        if d["id"] in gates:
            old = gates[d["id"]]
            if old["point"] != d["point"]:
                return None
            d.update(old)
    return plan | dict(boxes=boxes, doors=doors)


def select(p, d, result, cfg):
    """Refinement has priority. Compare only peers on the same audited building envelope."""
    from .joint_search import operations
    from .brief_grid import exterior
    from .packing import Conflict

    report = result["search"]
    plan = result["plan"]
    ref = report["events"][-1]["contacts"]
    decision = dict(binding=cfg["binding"], before=score(cfg, plan), accepted=False, errors=[])
    report["contacts"]["choice"] = decision
    decision["after"] = decision["before"]
    if not ref["selected"]:
        decision["reason"] = "no improving orientation"
        return
    try:
        alt = apply_choice(d["graph"], plan, ref["selected"], d["concept"]["form"]["units"])
    except Conflict as exc:
        decision["errors"] = [str(exc)]
        return
    if not alt:
        decision["errors"] = ["different envelope or exterior gate after repair"]
        return
    check = measure(p, result["intent"], alt)
    decision["errors"] = check["errors"][:]
    decision["candidate"] = score(cfg, alt)
    if decision["errors"]:
        return
    ops = operations(p, d, alt, check)
    decision["errors"].extend(ops["issues"] + ops["entry"]["review"] + exterior(p, alt, d)["alerts"])
    if not decision["errors"] and decision["candidate"]["value"] > decision["before"]["value"]:
        decision.update(after=decision["candidate"], accepted=True, original=plan)
        result.update(plan=alt, check=check)
