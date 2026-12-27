"""Receiver subproblems only. Run from z-MediPlanAgent with Python -B -X utf8."""
import json
from collections import Counter
from math import ceil, floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "codex-clinical-topology-1226"
sys.path[:0] = [str(HERE.parents[2]), str(PRIOR), str(PRIOR / "local")]
from cases import inputs, OUT, replay
from layout_engine.building_review import check_posts
from layout_engine.coordination_graph import coordinate
from layout_engine.floor_check import assemble, entries, passage_errors
from layout_engine.floor_concept import compile_mass, structural_limits
from layout_engine.floor_policy import span_limits, member_floor, axis_limit
from layout_engine.front_options import inventory
from layout_engine.joint_search import entry_limits
from layout_engine.metric_precision import box
from layout_engine.openings import exterior_errors
from layout_engine.receiver_projection import joint_hint
from layout_engine.regional_portfolio import local_portfolio
from layout_engine.site import anchors, domain
from layout_engine.traffic import OPENINGS
from layout_engine.traffic_review import review
from layout_engine.clinical_routes import clinical_witness
from review_receivers import supports
from measure import clear_strip
from probe import walks
from shapely import union_all


def read(n, variant=0):
    label = "07" if n == 80 else "08"
    src = OUT / label / "new" / f"{n}.json"
    frozen = json.loads(src.read_bytes())
    metadata = frozen["metadata"]
    p, d = inputs(n, variant)
    code = f"-v{variant}" if variant else ""
    compiled = PRIOR / "inputs" / f"{n}-new{code}-compiled.json"
    assert replay.digest(d) == replay.digest(json.loads(compiled.read_bytes()))
    record = metadata["graph"][str(variant)]
    assert replay.digest(p["layout_site"]) == record["site_hash"]
    assert replay.digest(p["rooms"]) == record["room_hash"]
    assert p["gross"] == record["gross"]
    return p, d, metadata, frozen["study"]["search"][variant]["solver"]


def subgraph(g, keys):
    return g | dict(nodes={k: v for k, v in g["nodes"].items() if k in keys},
                    relations=[e for e in g["relations"] if e["a"] in keys and
                               (e["b"] in keys or e["b"].startswith("@"))])


def current(n, turn=None, variant=0, extra=False):
    p, d, meta, search = read(n,variant)
    ctl, g, sizes, c = meta["control"], d["graph"], d["sizes"], d["concept"]
    turn = (1 if n == 80 else 0) if turn is None else turn
    e = search["events"][turn]
    part = e["position"]["partition"]
    macro = part["joint_macro"]
    old = macro["capacity_refinement"]["joint_receivers"]
    seed = ctl["seed"] + turn
    assert seed == macro["seed"]
    w = old["witness"]
    budget = w["budget"] + (old.get("entry_trial") or {}).get("deterministic", 0)
    # Regenerate local offers. Archived box values are for equality assertions only.
    units = compile_mass(g, sizes, c)[2]
    singles = {u: ks[0] for u, ks in units.items() if len(ks) == 1}
    remap, pool, slots = {}, {}, {}
    for loc in part["local"]:
        region = next(a for a in part["contract"]["regions"] if a["id"] == loc["region"])
        if not set(region["members"]) & set(old["nodes"]):
            continue
        options = {}
        for u in region["units"]:
            if u not in singles:
                inv = inventory(g, sizes, u, ctl)
                slots[u] = e["options"][u]
                options[u] = [inv[i] for i in slots[u]]
        row = local_portfolio(g, sizes, region, options, singles, seed=loc["witness"]["seed"],
                              budget=part["local_budget"])
        assert replay.digest(row["offer"]) == replay.digest(loc["offer"])
        pool[region["id"]] = [row["offer"]]
        remap.update(dict.fromkeys(region["members"], region["id"]))
    macro_graph = g | dict(nodes={k: v | dict(group=remap[k]) if k in remap else v
                                  for k, v in g["nodes"].items()})
    q = joint_hint(p, macro_graph, sizes, pool, ctl["pitch"], seed=seed, budget=budget, concept=c)
    assert old["nodes"] == q["nodes"] and q["witness"]["status"] == w["status"]
    assert old["witness"].get("boxes") == q["witness"].get("boxes")
    rec = dict(n=n, control=ctl, turn=turn, seed=seed, hint_budget=budget, model=meta["model"],
               hash=meta["input_sha256"], variant=variant, source_graph=meta["graph"][str(variant)], slots=slots,
               original=q, trials={})
    print(n, seed, "baseline", q["nodes"], q["witness"]["status"], budget, flush=True)
    if extra:
        from unittest.mock import patch
        from layout_engine import receiver_projection as rp
        from layout_engine.capacity_refinement import _receiver_hint
        grow, fits, payload = staff_guard(p,g,sizes,"staffN")
        def with_guard(*args, **kw):
            first = kw["constrain"]
            def constrained(m, r):
                first(m, r)
                grow(m, r)
                for k,z in r.items():
                    if k in sizes and g['nodes'][k].get('transit'):
                        for j in (0,1):
                            m.add(z[j+2]-z[j]>=ceil(sizes[k]['short']*10-1e-7)+4)
            return coordinate(*args, **(kw | dict(constrain=constrained)))
        with patch.object(rp,"coordinate",with_guard):
            changed = joint_hint(p,macro_graph,sizes,pool,ctl["pitch"],seed=seed,budget=budget,concept=c)
        assert changed["nodes"]==q["nodes"]
        xx = q["witness"]["state"]["staffN"]
        zz = changed["witness"].get("state",{}).get("staffN")
        rec["service"] = payload | dict(guarded=changed, before_max= fits(xx), after_max=fits(zz) if zz else None,
                                        direct_resize_dm=_receiver_hint(p,g,sizes,"staffN",xx))
        print("staffN",xx,fits(xx),zz,rec["service"]["after_max"],rec["service"]["direct_resize_dm"],flush=True)
    return p, d, rec


def measure(p, d, sub, pos, rec):
    pitch, seed = rec["control"]["pitch"], rec["seed"]
    s = {k: d["sizes"][k] for k in sub["nodes"]}
    row = assemble(p, sub, s, pos | dict(gate_anchor_tolerance=pitch), pitch, seed)
    if not row.get("plan"):
        return row
    plan = row["plan"]
    if not plan.get("columns"):
        row["post_trials"] = supports(plan, sub, s, pitch, seed)
    shape = union_all([box(*r) for r in plan["boxes"].values()])
    errors = []
    columns = plan.get("columns", [])
    if columns:
        row["posts"] = check_posts(plan, shape, errors)
        errors.extend(passage_errors(plan, sub, s))
        row["strip_m"] = {k: clear_strip(plan["boxes"][k], columns) for k in s if sub["nodes"][k]["transit"]}
    else:
        errors.append("grid unverified")
    if (not domain(p).covers(shape.buffer(.16, join_style="mitre"))
            or any(not domain(p).covers(box(x-.18,y-.18,x+.18,y+.18)) for x,y in columns)):
        errors.append("setback")
    gates = entries(plan)
    errors.extend(exterior_errors(p, plan | dict(doors=gates, columns=columns)))
    offsets = {a["b"]: abs(a["point"][1-a["axis"]] - anchors(p)[a["b"][1:]][1-a["axis"]]) for a in gates}
    assert max(offsets.values()) <= pitch + 1e-6
    assert not plan["courts"]
    site = dict(size=domain(p).bounds[2:], building=True, holes={}, columns=columns)
    audit = row["review"] = review(sub, s, site, plan)
    ok = set(audit["verified"])
    opened = {e["id"] for e in sub["relations"] if e["type"] in OPENINGS and e["level"] == "must"}
    assert opened == {a["id"] for a in plan["doors"]}
    row["clinical"] = {e["b"]: clinical_witness(sub, e, ok) for e in sub["relations"] if "clinical_route" in e}
    row["bands"] = {k: dict(expected=b, net=audit["areas"][k], within=b[0] <= audit["areas"][k] <= b[1])
                    for k in s if (b := s[k].get("range_m2"))}
    row["walks"] = {}
    for k in sub["nodes"]:
        targets = [e for e in sub["relations"] if e["a"] == k and "clinical_route" in e]
        if targets:
            rooms = [targets[0]["clinical_route"]["waiting"], k, *(e["b"] for e in targets)]
            row["walks"][k] = walks(dict(graph=sub, rooms=rooms), plan, audit)
    if "RX02" in s:
        assert ["RX01", "RX02"] not in audit["access"]["patient"]
        assert ["RX01", "RX03"] not in audit["access"]["staff"]
    env = row["enclosure"]
    row["measured"] = dict(gate_offsets_m=offsets, columns=len(columns), missing_cuts=sorted(opened-ok),
                           verified_cuts=len(opened & ok), expected=len(opened),
                           errors=errors + audit["errors"], assembly_errors=row["errors"],
                           min_strip_m=min(row.get("strip_m", {}).values(), default=None),
                           site_gross=p["gross"], shell_m2=env["shell_m2"], void_m2=env["unassigned_m2"],
                           clinic_post={k:r["counts"]["no_wait_post"] for k,r in row["walks"].items()},
                           outside_bands=[k for k,t in row["bands"].items() if not t["within"]])
    return row


def run(p, d, rec, key, nodes, faces):
    sub = subgraph(d["graph"], nodes)
    c, pitch = d["concept"], d["concept"]["pitch"]
    seed, budget = rec["seed"], rec["hint_budget"]
    s = {k: d["sizes"][k] for k in sub["nodes"]}
    original = {e["id"]: e for e in sub["relations"]}
    assert all(original[k].get("face", f) == f for k, f in faces.items())
    g = sub | dict(nodes={k:v|dict(group="back") if v["group"] not in ("back","public") else v
                          for k,v in sub["nodes"].items()},
                   relations=[e|dict(face=faces[e["id"]]) if e["id"] in faces else e for e in sub["relations"]])
    assert {e["b"][1:] for e in g["relations"] if e["type"]=="interface"} == set(anchors(p))

    other_dm2 = sum(member_floor(t) for k,t in d["sizes"].items() if k not in s)
    bound_dm2 = axis_limit(p) - other_dm2
    active = c | dict(clear_span=[k for k in c["clear_span"] if k in s])
    if "form" in c:
        f = c["form"]
        spec = f["spec"] | dict(depth={k:v for k,v in f["spec"]["depth"].items() if k in s})
        fronts = {k:[u for u in units if set(f["units"][u]) <= s.keys()] for k,units in f["fronts"].items()}
        active = active | dict(form=f | dict(spec=spec, fronts=fronts))
        assert all(e["node"] in s for e in active["exterior_uses"])
    def protect(m, r):
        structural_limits(m, r, active)
        if c.get("frontage"):
            entry_limits(m, r, c)
        span_limits(m, r, ((k, round(10*pitch)+4) for k in r))
        terms = []
        for k,z in r.items():
            paid = m.new_int_var(1, bound_dm2, "axis area")
            m.add_multiplication_equality(paid, [z[2]-z[0], z[3]-z[1]])
            terms.append(paid)
            if g["nodes"][k]["kind"]=="traffic" and k!="arrive":
                from layout_engine.orthogonal import separate
                upper=ceil(s[k]["short"]*10)+10
                separate(m, [z[j+2]-z[j] <= upper for j in (0,1)])
            if g["nodes"][k].get("transit"):
                for j in (0,1):
                    m.add(z[j+2]-z[j] >= ceil(10*s[k]["short"] - 1e-7) + 4)
            if (band := s[k].get("range_m2")):
                net = m.new_int_var(ceil(100*band[0])+13, floor(100*band[1]), "room area")
                m.add_multiplication_equality(net, [z[2]-z[0]-2, z[3]-z[1]-2])
        m.add(sum(terms)<=bound_dm2)
        host = next(e["a"] for e in g["relations"] if e["b"] == "@main")
        z = r[host]
        area = m.new_int_var(ceil(100*p["brief"]["lobby"]), floor(100*s[host]["cap"]), "lobby area")
        m.add_multiplication_equality(area, [z[2]-z[0]-2, z[3]-z[1]-2])

    pos = coordinate(p, g, s, {}, seed=seed, budget=budget, exact=True, report_time=True,
                     gate_anchor_tolerance=pitch, frontage_probe=True, constrain=protect)
    result = rec["trials"][key] = dict(nodes=sorted(nodes), faces=faces, other_dm2=other_dm2,
        bound_dm2=bound_dm2,
        original_relations=sub["relations"], placement=pos, scope="conditional subset, no floor admission")
    if pos.get("boxes"):
        result["actual"] = measure(p, d, sub, pos, rec)
    print(key, pos["status"], round(pos["deterministic"],5), result.get("actual",{}).get("measured"), flush=True)
    return result

def staff_guard(p, g, s, host):
    """Proved necessary aggregate load of one full-graph receiver, independent of face choices."""
    from layout_engine.site import approach_face

    links = [e for e in g["relations"] if host in (e["a"], e["b"]) and e["level"]=="must"
             and e["type"] in OPENINGS]
    cuts = [e for e in links if e["type"] == "door"]
    gate, = [e for e in links if e["type"] == "interface"]
    assert len(cuts)+1 == len(links)
    peers = {e["a"] if e["b"]==host else e["b"] for e in cuts}
    assert len(peers)==len(cuts)==9
    widths = [2*(ceil(e.get("width",1.1)*5)+3) for e in cuts]
    assert set(widths) == {18}
    span = sum(widths)
    gate_margin = 2*(ceil(gate["width"]*5)+6)
    assert approach_face(p, gate["b"][1:])==3
    depth = min(ceil(s[k]["short"]*10-1e-7)+2 for k in peers)

    def fits(rect):
        a,b,x,y = rect
        spans = [y-b,x-a,y-b,x-a-gate_margin]
        return sum(min(2,v//18)+max(0,v-36)//depth for v in spans)

    def guard(model, rects):
        r = rects[host]
        w, h = r[2]-r[0], r[3]-r[1]
        model.add(2*(w+h) >= span+gate_margin)
        loads=[]
        for length in (h,w,h,w-gate_margin):
            # At most two adjacent rectangles may overhang the ends. Charge the
            # full short side for any middle neighbour, whichever way it turns.
            n=model.new_int_var(0,len(cuts),"ports on side")
            model.add(length>=18*n)
            model.add(length>=36+depth*(n-2))
            loads.append(n)
        model.add(sum(loads)>=len(cuts))

    return guard, fits, dict(host=host, doors=cuts, depth_dm=depth, gate=gate, gate_dm=gate_margin,
                             before_gate_dm=span, minimum_perimeter_dm=span+gate_margin)


def triangle(p, d, rec):
    from layout_engine.post_grid import posts
    from layout_engine.packing import Conflict
    from layout_engine.brief_grid import section_option
    from layout_engine.fit_detail import cuts

    g, c, sizes = d["graph"], d["concept"], d["sizes"]
    unit = "_dispense_0"
    keys = {k for k, v in g["nodes"].items() if v["group"] == unit or k in ("BK_LOG", "WRX")}
    sub = subgraph(g, keys)
    s = {k: sizes[k] for k in keys}
    slot, = read(80)[3]["events"][rec["turn"]]["options"][unit]
    offer = inventory(g, sizes, unit, rec["control"])[slot]
    assert slot == 2 and offer["result"]["status"] == "verified"
    pos = coordinate(dict(layout_site=p['layout_site']), sub, s, {unit:[offer]}, budget=.25, seed=rec["seed"], exact=True, report_time=True,
                     constrain=lambda m,r: section_option(m, r, g, sizes, c, rec["turn"]),
                     gate_anchor_tolerance=c["pitch"], compact_occupancy=True)
    assert "boxes" in pos
    plan = dict(boxes=pos["boxes"], doors=cuts(sub,pos))
    widths = {k: s[k]["short"] for k in sorted(keys) if g["nodes"][k].get("transit")}
    probes = {}
    def evaluate(name, strip, skip=None):
        check = probes[name] = dict(strips=strip, omitted_cut=skip)
        q = plan | dict(doors=[a for a in plan["doors"] if a["id"]!=skip], _strip_widths=strip)
        try:
            cols = posts(q, c["pitch"], rec["seed"], None, check)
            check["grid"] = cols
            check["original_clearance_errors"] = passage_errors(plan|cols,sub,s)
        except Conflict as exc:
            check["conflict"] = str(exc)
        print("RX grid", name, check.get("status"), check.get("conflict"), check.get("original_clearance_errors"),flush=True)
    evaluate("original", widths)
    for k in sorted(widths):
        evaluate("without strip "+k, {a:b for a,b in widths.items() if a!=k})

    for dt in plan["doors"]:
        evaluate("without cut "+dt["id"], widths, dt["id"])
    rec["slot2"] = dict(scope="Diagnostic single omissions only, no dropped cuts or widths in accepted plans.",
                        slot=slot, relations=sub["relations"], position=pos, plan=plan, probes=probes)
    def reserve(m, r):
        section_option(m, r, g, sizes, c, rec["turn"])
        for j in (0,1):
            m.add(r["WRX"][j+2]-r["WRX"][j] >= ceil(10*s["WRX"]["short"]) + 4)
    better = coordinate(dict(layout_site=p["layout_site"]), sub, s, {unit:[offer]}, budget=.25,
                        seed=rec["seed"], exact=True, report_time=True, constrain=reserve,
                        gate_anchor_tolerance=c["pitch"], compact_occupancy=True)
    change = rec["slot2"]["reserved"] = dict(position=better)
    if "boxes" in better:
        plan = dict(boxes=better["boxes"], doors=cuts(sub,better))
        evaluate("reserve two posts", widths)
        print("RX new",plan["boxes"])
        grid = probes["reserve two posts"].get("grid")
        if grid:
            q = plan | grid
            site = dict(size=domain(p).bounds[2:], building=True, holes={}, columns=q["columns"])
            audit = review(sub,s,site,q)
            errors = passage_errors(q,sub,s)
            posts_info = check_posts(q,union_all([box(*b) for b in q["boxes"].values()]),errors)
            cut_ids = {cut["id"] for cut in q["doors"]}
            clear = clear_strip(q["boxes"]["WRX"],q["columns"])
            change.update(plan=q, posts=posts_info, audit=audit, errors=errors, clear_WRX=clear,
                          missing=sorted(cut_ids-set(audit["verified"])))
            change["outside_bands"] = [k for k,t in s.items() if (b:=t.get("range_m2")) and
                                       not b[0]<=audit["areas"][k]<=b[1]]
            print("RX",len(cut_ids),clear,errors,audit["errors"],change["missing"])
    print("RX positions",pos["boxes"])


# Explicit directions are experimental design options, never inferred from old coordinates.
faces80={"L1/MAINW":"E","L3/IMH":"N","L5/ARR":"E","L6/LABG":"E","L8/WRX":"S",
    "L11/BK_STAFF":"N","L12/BK_LOG":"S","L13/BK_WASTE":"S","L59/IM01":"N",
    "L65/IM07":"E","clinical/door/IM01/_consult_IM01":"N","clinical/door/IM07/_consult_IM01":"E"}
rx={"L24/_dispense":"E","L25/RX02":"E","L26/RX01":"S","L27/RX01":"N","L28/RX03":"N","L29/RX04":"E"}

faces46 = {"L1/west":"N", "L6/staffN":"N", "L7/logS":"S", "L8/wasteS":"S",
           "L16/B01":"W","L20/B08":"W","clinical/door/B01/_consult_B01":"N","clinical/door/B08/_consult_B01":"W"}
pediatric = {"L4/ped":"N","L26/D01":"E","L31/D08":"E","clinical/door/D01/_consult_D01":"N",
             "clinical/door/D08/_consult_D01":"E"}
surgical = {"L2/east":"N","L21/C01":"E","L59/_staff1_0":"E","clinical/door/C01/_consult_C01":"N",
            "clinical/door/_staff1_0/_consult_C01":"E","L19/B07":"W","L24/C06":"E","L43/J03":"N"}
outer = {"L17/B02":"N","L18/B03":"W","L19/B07":"W","L27/D02":"N","L28/D03":"E","L29/D06":"E","L30/D07":"S"}
east_arm = surgical | {"L2/east":"E","L22/C02":"N","L23/C03":"E","L25/C08":"N"}
service = {"L62/_staff5_0":"W","L50/U01":"N","L51/U03":"N","L54/W04":"N","L57/Y01":"S","L58/Y02":"S"}


def catalogue():
    """Only register already observed offsets. They are not impossibility certificates."""
    result = []
    for variant in range(2):
        p, d, meta, search = read(46,variant)
        _, capacity, rule = staff_guard(p, d["graph"], d["sizes"], "staffN")
        for e in search["events"]:
            m = e["position"]["partition"]["joint_macro"]
            c = m["capacity_refinement"]
            x = c["hint"]["staffN"]
            assert x == c["joint_receivers"]["witness"]["state"]["staffN"]
            faults = c["repair_scope"]["conflicts"]
            perimeter = 2*(x[2]-x[0]+x[3]-x[1])
            result.append(dict(variant=variant, turn=e["turn"], seed=m["seed"], staff_dm=x,
                               perimeter_dm=perimeter, capacity_upper=capacity(x),
                               too_short=perimeter<rule["before_gate_dm"],
                               offsets=[i["id"] for i in faults if i["reason"]=="offset"]))
    counts = Counter(i for row in result for i in row["offsets"])
    common = sorted(k for k,v in counts.items() if v == len(result))
    print("46 consistent offset hints", common, flush=True)
    return dict(rows=result, always=common, rule=rule)


def test_local_evidence():
    """Only actual cut IDs, indoor witnesses and verified posts count."""
    r = json.loads((HERE / "summary.json").read_bytes())
    assert len(r["staff_audit"]["rows"]) == 10
    assert sum(a["too_short"] for a in r["staff_audit"]["rows"]) == 4
    assert len(r["staff_pairs"]) == 4
    for a in r["staff_pairs"]:
        assert a["before_capacity"] < 9 <= a["after_capacity"]
        assert a["after"]["verified_cuts"] == 15
        assert a["after"]["clinic_post"] == {"B08":2}
        assert not a["after"]["errors"]
    rx = r["rx_slot"]
    assert rx["post_status"] == "INFEASIBLE"
    assert rx["clear_WRX"] >= 3 and rx["openings"] == 8
    for n, name, count, clinics in ((80,"IM_RX",27,2), (46,"B_D",24,4), (46,"B_C",25,4)):
        actual = r[str(n)][name]["measured"]
        assert actual["verified_cuts"] == actual["expected"] == count
        assert actual["columns"] > 0 and not actual["outside_bands"]
        assert sum(actual["clinic_post"].values()) == clinics
        assert all(i.startswith("unassigned void") for i in actual["errors"])
        assert actual["void_m2"] > 0 and "enclosure" in actual["assembly_errors"]
    print("Checked independent roles, service widths, original cuts, failed enclosure and remaining scope.")


def save(path, data):
    with (HERE / path).open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)


def collect(s, rec):
    n = rec["n"]
    rows = {}
    for k, v in rec["trials"].items():
        pos = v["placement"]
        rows[k] = dict(status=pos["status"], nodes=len(v["nodes"]), seed=rec["seed"],
                       budget=pos["budget"], measured=v.get("actual",{}).get("measured"))
        if pos.get("boxes"):
            actual = v["actual"]
            assert actual["enclosure"]["axis_m2"] * 100 <= v["bound_dm2"] + .1
            assert all(actual["clinical"].values())
            assert all(not w["exposed"] for w in actual["walks"].values())
    s[str(n)] = rows
    save(f"{n}.json", rec)


def main():
    s = dict(scope="Local subgraphs only. All full floors unverified. No archive coordinates used as targets.",
             selection="Exploratory conditional faces selected after local pilot comparisons, never a general rule. "
                       "Each trial independently uses the same seed and original joint hint budget; no extra global turns. "
                       "Grid checks after enclosure failure use prior supports() for diagnosis only. "
                       "Intervals on the 80-room sample retained on the 22-node comparison. "
                       "All measured shells are partial and must not be counted as commissioned floors.",
             staff_audit=catalogue(), staff_pairs=[])
    for row in s["staff_audit"]["rows"]:
        if not row["too_short"]:
            continue
        p,d,rec = current(46,row["turn"],row["variant"],extra=True)
        before, after = rec["original"],rec["service"]["guarded"]
        sub = subgraph(d["graph"], set(before["nodes"]))
        assert before["nodes"]==after["nodes"]
        rec["measurements"] = {arm:measure(p,d,sub,q["witness"],rec)
                               for arm,q in (("before",before),("after",after))}
        file = f"staff-v{row['variant']}-t{row['turn']}.json"
        save(file,rec)
        s["staff_pairs"].append(dict(file=file, seed=row["seed"], variant=row["variant"],
                                      before_capacity=rec["service"]["before_max"],
                                      after_capacity=rec["service"]["after_max"],
                                      **{k:v["measured"] for k,v in rec["measurements"].items()}))

    p,d,r = current(80)
    triangle(p,d,r)
    a = r["slot2"]
    assert all(d["status"]=="INFEASIBLE" for k,d in a["probes"].items() if k.startswith("without cut"))
    b = a["reserved"]
    assert not b["errors"] and not b["missing"] and not b["audit"]["errors"]
    assert {e["id"] for e in a["plan"]["doors"]} == {e["id"] for e in b["plan"]["doors"]}
    s["rx_slot"] = dict(post_status=a["probes"]["original"]["status"],
        diagnostic_recheck=a["probes"]["without strip WRX"]["original_clearance_errors"],
        clear_WRX=b["clear_WRX"], openings=len(b["plan"]["doors"]), outside_bands=b["outside_bands"],
        scope="Seven-node subproblem, original slot 2, original local 0.25. Single logistics entry only. "
              "Reference post check only; programme targets not guaranteed by rigid slot.")
    im = set(r["original"]["nodes"])
    full = im | {k for k,v in d["graph"]["nodes"].items() if v["group"]=="_dispense_0"}
    assert len(im)==17 and len(full)==22 and "RX02" not in im
    run(p,d,r,"IM",im,faces80)
    run(p,d,r,"IM_RX_free",full,{})
    run(p,d,r,"IM_RX",full,faces80|rx)
    collect(s,r)

    p,d,r = current(46)
    med = set(r["original"]["nodes"])
    ped = med | {"ped","D01","D02","D03","D06","D07","D08","_consult_D01"}
    surgery = med | {"east","C01","C02","C03","C06","C08","J03","_consult_C01","_staff1_0"}
    run(p,d,r,"B_D_free",ped,{})
    run(p,d,r,"B_D",ped,faces46|pediatric)
    run(p,d,r,"B_C_free",surgery,{})
    run(p,d,r,"B_C",surgery,faces46|surgical)
    # Bounded extensions, independent of both preceding placements.
    run(p,d,r,"all_three",ped|surgery,faces46|pediatric|outer|east_arm)
    aux = {"_staff5_0","U01","U03","W04","Y01","Y02"}
    run(p,d,r,"B_D_service",ped|aux,faces46|pediatric|outer|service)
    collect(s,r)
    save("summary.json",s)
    test_local_evidence()


if __name__=="__main__":
    main()

