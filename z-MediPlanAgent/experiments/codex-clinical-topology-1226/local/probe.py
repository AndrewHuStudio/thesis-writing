"""Paired local CP probes on the commissioned indoor routes, never a floor study.

Run from the V2 root. All openings, sizes, entrance anchors and movement permissions
come from cases.inputs. ID lists below select the same subgraphs before both solves.
"""
from collections import Counter
from itertools import pairwise
from math import ceil
from pathlib import Path
import sys

import networkx as nx
from shapely import LineString, Polygon, union_all

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from cases import inputs, replay
from layout_engine.building_review import check_posts
from layout_engine.coordination_graph import coordinate
from layout_engine.floor_check import assemble, entries, passage_errors
from layout_engine.floor_concept import structural_limits
from layout_engine.floor_policy import span_limits
from layout_engine.joint_search import entry_limits
from layout_engine.metric_precision import box
from layout_engine.openings import exterior_errors
from layout_engine.site import domain, anchors
from layout_engine.traffic import OPENINGS, validate_graph
from layout_engine.traffic_review import review
from review_receivers import supports
from routes import _trace
from measure import clear_strip
from layout_engine.clinical_routes import clinical_witness

BASE = {
    46: "arrive west staffN logS wasteS",
    80: "ARR BK_LOG BK_STAFF BK_WASTE HALL LABG MAINW WRX",
    193: "dirty_node east hall local1_staff staff_node supply_node"
}
# Waiting, work room, consultations, branches. Keep all real perimeter doors.
SUBSETS = {
    "46": (46, "B01", "B08", "B02 B03", ""),
    "80": (80, "IM01", "IM07", "IM02 IM03", "IMH"),
    "80-ent": (80, "ENT01", "ENT06", "ENT02", "ENTB"),
    "193": (193, "s6:01", "s16:01", "s7:01 s7:02 s7:03 s7:04 s7:05 s7:06 s7:07 s7:08",
            "local1_public_0 local1_public_1"),
    "193-a": (193, "s6:01", "s16:01", "s7:01 s7:02 s7:03 s7:04", "local1_public_0"),
    "193-b": (193, "s6:01", "s16:01", "s7:05 s7:06 s7:07 s7:08", "local1_public_1"),
}
SEEDS = {46: 11, 80: 20260407, 193: 17}


def project(label, revised):
    n, wait, office, clinics, branches = SUBSETS[label]
    p, d = inputs(n, revised=revised)
    g = d["graph"]
    rooms = [wait, office, *clinics.split()]
    keys = set(BASE[n].split() + branches.split() + rooms)
    for key in ("_consult_" + wait,):
        if key in g["nodes"]:
            keys.add(key)
    assert keys <= g["nodes"].keys() and set(rooms) == keys & p["rooms"].keys()
    nodes = {k: v for k, v in g["nodes"].items() if k in keys}
    links = [e for e in g["relations"] if e["a"] in keys and
             (e["b"] in keys or e["b"].startswith("@"))]
    sub = validate_graph(g | dict(nodes=nodes, relations=links))
    assert {e["b"][1:] for e in links if e["type"] == "interface"} == set(anchors(p))
    sizes = {k: d["sizes"][k] for k in keys}
    common = dict(site=p["layout_site"], gross=p["gross"], rooms={k:p["rooms"][k] for k in rooms},
                  room_specs={k:sizes[k] for k in rooms}, pitch=d["concept"]["pitch"], seed=SEEDS[n])
    frozen, call = replay.source(n)
    record = dict(label=label, revised=revised, scope="partial subgraph only, no floor verdict",
                  source_sha256=replay.digest([frozen, call]), compiled_sha256=replay.digest(g),
                  common_sha256=replay.digest(common), rooms=rooms, task=n, gross=p["gross"],
                  tasks_missing=[t["id"] for t in p["trips"] if set(t["stops"]) - keys - {"@"}],
                  anchors=anchors(p), boundary=list(domain(p).exterior.coords),
                  seed=SEEDS[n], pitch=d["concept"]["pitch"], model=frozen["design_brief"][1]["prediction"]["model"],
                  graph=sub, sizes=sizes)
    return p, d["concept"], record


def fronts(rec):
    """One human-specified contact option, applied to both arms before solving.

    80: north-side care, south-side support, preserve the pre-column area bands.
    193: two parallel branches between waiting and work. Their outer faces
    receive the consultations. No room coordinates, lengths or widths imported.
    """
    if rec["label"] == "193":
        sides = {
            ("hall", "s6:01"): "N", ("staff_node", "local1_staff"): "E",
            ("staff_node", "hall"): "E", ("s6:01", "local1_public_0"): "N",
            ("s6:01", "local1_public_1"): "N", ("local1_staff", "local1_public_0"): "S",
            ("local1_staff", "local1_public_1"): "S",
        }
        for i, key in enumerate(rec["rooms"][2:]):
            sides["local1_public_" + str(i//4), key] = "W" if i < 4 else "E"
        return sides
    if rec["task"] == 80:
        return {
            ("MAINW", "IMH"): "N", ("IMH", "IM01"): "N", ("IM01", "_consult_IM01"): "N",
            ("BK_STAFF", "IM07"): "E", ("IM07", "_consult_IM01"): "E", ("HALL", "MAINW"): "E",
            ("HALL", "BK_STAFF"): "N", ("HALL", "WRX"): "S", ("MAINW", "ARR"): "E",
            ("ARR", "LABG"): "S", ("ARR", "ENTB"): "N", ("ENTB", "ENT01"): "N",
            ("ENT01", "ENT02"): "W", ("ENT06", "ENT02"): "E", ("BK_STAFF", "ENT06"): "E",
        }
    return {}


def placement(p, concept, rec):
    """Each space is continuously movable, as in the single-member CP.

    'back' here only selects free coordinate variables. Validation uses original
    groups/roles. Conditional single-bay and post allowance for this probe only.
    """
    g, sizes, pitch = rec["graph"], rec["sizes"], rec["pitch"]
    work = g | dict(nodes={k: v | dict(group="back") if v["group"] not in ("back", "public")
                           else v for k, v in g["nodes"].items()})

    candidate = rec["conditional"]
    sides = fronts(rec) if candidate else {}
    assert all(e.get("face") in (None, sides[e["a"], e["b"]])
               for e in g["relations"] if (e["a"], e["b"]) in sides)
    work["relations"] = [e | dict(face=sides[e["a"], e["b"]]) if (e["a"], e["b"]) in sides else e
                         for e in g["relations"]]
    rec["candidate_faces"] = {e["id"]:e["face"] for e in work["relations"] if (e["a"], e["b"]) in sides}

    def guard(m, r):
        structural_limits(m, r, dict(pitch=pitch, orientation=concept["orientation"],
                                     min_length=concept["min_length"],
                                     clear_span=[k for k in concept["clear_span"] if k in r]))
        if concept.get("frontage"):
            entry_limits(m, r, concept)
        span_limits(m, r, [(k, round((pitch + .4) * 10)) for k in r if k not in concept["clear_span"]])
        for k, node in g["nodes"].items():
            if k in r and node.get("transit"):
                for j in (0, 1):
                    m.add(r[k][j+2] - r[k][j] >= ceil(sizes[k]["short"] * 10 - 1e-7) + 4)
        if candidate and rec["label"] == "193":
            for k in ("local1_public_0", "local1_public_1"):
                if k in r:
                    rooms = [e["b"] for e in work["relations"] if e["a"] == k and e["b"] in rec["rooms"][2:]]
                    z = r[k]
                    m.add(z[3] - z[1] >= sum(ceil(sizes[u]["short"] * 10) + 2 for u in rooms))
                    m.add(z[3] - z[1] >= z[2] - z[0])
        if candidate and rec["task"] == 80:
            for key in rec["rooms"]:
                a, b = sizes[key]["range_m2"]
                z = r[key]
                # Reserve one 360 mm post footprint in the trial only. Audit real cuts afterward.
                net = m.new_int_var(ceil(100 * a) + rec["reserve_dm2"], round(100 * b), "target")
                m.add_multiplication_equality(net, [z[2] - z[0] - 2, z[3] - z[1] - 2])
        main = next(e["a"] for e in g["relations"] if e["b"] == "@main")
        w, h = (r[main][j+2] - r[main][j] - 2 for j in (0, 1))
        area = m.new_int_var(ceil(100 * p["brief"]["lobby"]), ceil(100 * sizes[main]["cap"]), "lobby")
        m.add_multiplication_equality(area, [w, h])

    budget, hint = 1.1, None
    if rec["label"] == "193":
        # Same principle as receiver_projection.joint_hint. Gate hosts in this
        # commission already form a connected subgraph. Deduct their actual cost.
        roots = {e["a"] for e in work["relations"] if e["type"] == "interface"}
        keys = set(work["nodes"]) - set(rec["rooms"][2:]) if candidate else roots
        core = work | dict(nodes={k:v for k,v in work["nodes"].items() if k in keys},
                           relations=[e for e in work["relations"] if e["a"] in keys and
                                      (e["b"] in keys or e["type"] == "interface")])
        if candidate:
            gates = work | dict(nodes={k:v for k,v in work["nodes"].items() if k in roots},
                                relations=[e for e in work["relations"] if e["a"] in roots and
                                           (e["b"] in roots or e["type"] == "interface")])
            init = rec["root_hint"] = coordinate(p, gates, sizes, {}, budget=.2, seed=rec["seed"],
                                                 constrain=guard, exact=True, frontage_probe=True,
                                                 report_time=True, gate_anchor_tolerance=pitch)
            hint = init.get("state")
            budget -= init.get("deterministic", .2)
        share = .36 if candidate else .3
        entry = rec["entry_hint"] = coordinate(p, core, sizes, {}, budget=share, hint=hint,
                                               seed=rec["seed"], constrain=guard,
                                               exact=True, frontage_probe=True, report_time=True,
                                               gate_anchor_tolerance=pitch)
        hint = entry.get("state", hint)
        budget -= entry.get("deterministic", share)
    return coordinate(p, work, sizes, {}, budget=budget, hint=hint, seed=rec["seed"], constrain=guard, exact=True,
                      frontage_probe=True, report_time=True, gate_anchor_tolerance=pitch)


def walks(rec, plan, check):
    """Walk through verified door centres only. Service windows do not connect rooms."""
    g = rec["graph"]
    counts = Counter(d["id"] for d in plan["doors"])
    roles = {k: nx.Graph() for k in ("patient", "staff", "logistics", "waste")}
    for d in plan["doors"]:
        if counts[d["id"]] != 1 or d["id"] not in check["verified"] or d["kind"] == "window":
            continue
        for role in d["roles"]:
            roles[role].add_edge(d["a"], d["b"], cut=d)
    wait, office, *clinics = rec["rooms"]
    transit = {k for k,v in g["nodes"].items() if v.get("transit")}
    waiting = {k for k,v in g["nodes"].items() if v["kind"] == "waiting"}
    public = transit & (set(roles["patient"]) | {k for k,v in g["nodes"].items() if v["group"] == "public"})
    obstacles = union_all([box(x-.18, y-.18, x+.18, y+.18) for x, y in plan.get("columns", [])])

    def leg(who, start, end, avoid=frozenset()):
        net = roles[who].subgraph((transit - avoid) | {start, end})
        if start not in net or end not in net or not nx.has_path(net, start, end):
            return None
        cells = nx.shortest_path(net, start, end)
        cuts = [net[u][v]["cut"] for u,v in pairwise(cells)]
        out = dict(via=cells, cuts=[d["id"] for d in cuts], centres=[d["point"] for d in cuts])
        if plan.get("columns"):
            try:
                trace = _trace(plan, cells, cuts)
            except (nx.NetworkXNoPath, nx.NodeNotFound) as exc:
                return out | dict(error=str(exc))
            if obstacles.intersects(LineString(trace["polyline"])):
                return out | dict(error="column conflict")
            out.update(trace)
        return out

    arrivals = dict(patient=leg("patient", "@main", wait), staff=leg("staff", "@staff", office),
                    independent=leg("staff", "@staff", office, public))
    paths = {k: dict(patient=leg("patient", wait, k), staff=leg("staff", office, k),
                     no_wait=leg("staff", office, k, waiting), independent=leg("staff", office, k, public))
             for k in clinics}
    gate_segments = {}
    for e in g["relations"]:
        if e["type"] == "interface":
            who = e.get("entrance_role", {"@main": "patient"}.get(e["b"], e["b"][1:]))
            gate_segments[e["b"]] = dict(role=who, own_receiver=leg(who, e["b"], e["a"]),
                                         local_rooms={k: leg(who, e["b"], k) for k in rec["rooms"]})
    restricted = {k for k,v in g["nodes"].items() if v["group"] == "back"} | {office}
    exposed = [k for k in sorted(restricted) if leg("patient", "@main", k)]
    counts = {}
    for name in ("patient", "staff", "no_wait", "independent"):
        first = arrivals["staff" if name == "no_wait" else name]
        pairs = [(first, steps[name]) for steps in paths.values()]
        counts[name] = sum(all(pair) for pair in pairs)
        counts[name+"_post"] = sum(all(s and "polyline" in s for s in pair) for pair in pairs)
    return dict(arrivals=arrivals, clinics=paths, counts=counts, gates=gate_segments, exposed=exposed)


def solve(label, revised, conditional=False, post_reserve=False):
    p, c, rec = project(label, revised)
    rec["conditional"] = conditional
    rec["reserve_dm2"] = ceil(100 * .36**2) if post_reserve and rec["task"] == 80 else 0
    g, sizes, pitch, seed = (rec[k] for k in ("graph", "sizes", "pitch", "seed"))
    position = rec["placement"] = placement(p, c, rec)
    summary = rec["summary"] = dict(status=position["status"], clinical_walk_pass=False, floor_pass=False)
    if "boxes" not in position:
        return rec
    assert position["boxes"].keys() == g["nodes"].keys()
    q = position | dict(gate_anchor_tolerance=pitch)
    row = rec["assembled"] = assemble(p, g, sizes, q, pitch, seed)
    if "plan" not in row:
        summary.update(errors=row["errors"])
        return rec
    plan = row["plan"]
    if not plan.get("columns"):
        rec["post_trials"] = supports(plan, g, sizes, pitch, seed)
    errors = []
    shape = union_all([box(*r) for r in plan["boxes"].values()])
    if shape.geom_type != "Polygon" or not domain(p).covers(shape.buffer(.16, join_style="mitre")):
        errors.append("footprint or setback")
    if plan.get("columns"):
        rec["posts"] = check_posts(plan, shape, errors)
        rec["strip_errors"] = passage_errors(plan, g, sizes)
        errors.extend(rec["strip_errors"])
        widths = rec["clear_strip_m"] = {k:clear_strip(plan["boxes"][k], plan["columns"])
                                         for k,v in g["nodes"].items() if v.get("transit")}
        summary["minimum_strip_m"] = min(widths.values())
        if any(not domain(p).covers(box(x-.18, y-.18, x+.18, y+.18)) for x,y in plan["columns"]):
            errors.append("post setback")
    else:
        errors.append("no verified grid")
    gates = entries(plan)
    errors.extend(exterior_errors(p, plan | dict(doors=gates, columns=plan.get("columns", []))))
    offsets = {d["b"]:abs(d["point"][1-d["axis"]] - anchors(p)[d["b"][1:]][1-d["axis"]]) for d in gates}
    assert max(offsets.values()) <= pitch + 1e-6
    holes = {f"yard{i}":Polygon(y["outline"]).bounds for i,y in enumerate(plan["courts"])}
    site = dict(size=domain(p).bounds[2:], building=True, holes=holes, columns=plan.get("columns", []))
    check = rec["review"] = review(g, sizes, site, plan)
    rec["room_areas"] = {
        k: dict(net_m2=check["areas"][k], range_m2=sizes[k].get("range_m2"),
                in_band=(sizes[k]["range_m2"][0] <= check["areas"][k] <= sizes[k]["range_m2"][1]
                         if "range_m2" in sizes[k] else None))
        for k in rec["rooms"]
    }
    rec["clinical_witness"] = {e["b"]:clinical_witness(g,e,set(check["verified"]))
                               for e in g["relations"] if "clinical_route" in e and e["level"] == "must"}
    errors.extend(v for v in check["errors"] if not v.startswith("unassigned void"))
    cuts = {d["id"] for d in plan["doors"]}
    required = {e["id"] for e in g["relations"] if e["level"] == "must" and e["type"] in OPENINGS}
    if cuts != required or cuts - set(check["verified"]):
        errors.append("opening identity or coverage")
    routes = rec["walks"] = walks(rec, plan, check)
    hits = routes["counts"]
    total = len(rec["rooms"]) - 2
    if revised:
        assert set(rec["clinical_witness"]) == set(rec["rooms"][2:])
        for k, witness in rec["clinical_witness"].items():
            if witness and routes["clinics"][k]["no_wait"]:
                assert witness["staff"] == routes["clinics"][k]["no_wait"]["via"]
                assert witness["patient"] == routes["clinics"][k]["patient"]["via"]
    success = not errors and not routes["exposed"] and hits["patient_post"] == hits["no_wait_post"] == total
    summary.update(rooms=len(rec["rooms"]), clinics=total, openings=len(cuts), errors=errors,
                   gate_offsets_m=offsets, verified=len(cuts & set(check["verified"])),
                   unassigned_m2=row["enclosure"]["unassigned_m2"], assembly_errors=row["errors"],
                   columns=len(plan.get("columns", [])), courts=len(plan["courts"]), post_routes=hits,
                   clinical_walk_pass=success)
    return rec


def main(folder, label, conditional, post_reserve):
    dest = HERE / folder
    dest.mkdir(exist_ok=True)
    path = dest / f"{label}.json"
    if path.exists():
        raise FileExistsError(path)
    rows = {}
    for arm in ("old", "new"):
        rec = rows[arm] = solve(label, arm == "new", conditional, post_reserve)
        print(label, arm, rec["summary"], flush=True)
    old, new = rows.values()
    assert old["common_sha256"] == new["common_sha256"] and old["source_sha256"] == new["source_sha256"]
    if all("boxes" in v["placement"] for v in rows.values()):
        a,b = [v["placement"]["boxes"] for v in rows.values()]
        rows["changed_axes_m"] = {k: [round(y-x, 4) for x,y in zip(a[k], b[k])] for k in sorted(a.keys() & b.keys())}
    replay.save(path, rows)


if __name__ == "__main__":
    args = [v for v in sys.argv[2:] if v not in ("--conditional", "--post-reserve")]
    for target in args or ("46", "80", "80-ent", "193"):
        main(sys.argv[1], target, "--conditional" in sys.argv or "--post-reserve" in sys.argv,
             "--post-reserve" in sys.argv)
