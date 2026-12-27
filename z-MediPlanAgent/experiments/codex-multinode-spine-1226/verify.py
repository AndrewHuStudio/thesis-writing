"""Read back metric room axes, openings, posts and indoor paths. No plan generation."""
from collections import Counter, defaultdict
from importlib import import_module
from itertools import pairwise
from math import ceil
from hashlib import sha256
import json
from pathlib import Path
import sys

import networkx as nx
from shapely import LineString, Polygon, union_all

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from layout_engine.boundaries import cavities
from layout_engine.building_review import audit, check_posts
from layout_engine.clinical_access import role
from layout_engine.clinical_routes import clinical_witness
from layout_engine.coordination_graph import rotations
from layout_engine.fit_detail import cuts
from layout_engine.floor_check import assemble, entries, envelope, passage_errors, support_plan
from layout_engine.metric_precision import box
from layout_engine.openings import common, exterior_errors
from layout_engine.packing import Conflict
from layout_engine.post_grid import posts
from layout_engine.site import anchors, approach_face, domain
from layout_engine.traffic import OPENINGS, validate_graph
from layout_engine.traffic_review import review

_trace = import_module("experiments.codex-cleanup-1226.routes")._trace
_metric = import_module("experiments.codex-layout-independent-1226.measure")


def _free(a, b, occupied):
    """Uninterrupted segments after clipping a union of blocked intervals."""
    out = []
    for lo, hi in sorted(occupied):
        if lo > a and a < b:
            out.append([round(a, 5), round(min(b, lo), 5)])
        a = max(a, hi)
    if a < b:
        out.append([round(a, 5), round(b, 5)])
    return [[x, y] for x, y in out if x < y]


def _longest(runs):
    return round(max((b - a for a, b in runs), default=0), 5)


def measure_faces(plan, keys, sizes, verified):
    """Wall contact, jamb clearance, post shadows and actual corner overhangs.

    Interior room faces are occupied, even if a door uses only part of one.
    'exposed' means no neighbour exists here. Residual runs do not imply
    that another group, landing or turning movement can fit in the site.
    """
    out = {}
    cells, columns = plan["boxes"], plan.get("columns", [])
    for key in sorted(set(keys) & cells.keys()):
        r = cells[key]
        strip = _metric.clear_strip(r, columns)
        sides = {}
        corners = {name: dict(past=[], touch=[]) for name in ("SW", "NW", "SE", "NE")}
        for side, name in enumerate("WSEN"):
            axis, c = side % 2, r[side]
            j = 1 - axis
            a, b = r[j], r[j + 2]
            ends = ("SW", "NW"), ("SW", "SE"), ("SE", "NE"), ("NW", "NE")
            shadow = [(q[j] - .26, q[j] + .26) for q in columns if abs(q[axis] - c) < .65]
            contacts, taken, openings = [], [], []
            for k, cell in sorted(cells.items()):
                wall = common(r, cell)
                if not wall or wall[0] != axis or abs(wall[1] - c) > 1e-6:
                    continue
                lo, hi = wall[2:]
                taken.append((lo, hi))
                for end, touches, extends in [(0, lo == a, cell[j] < a), (1, hi == b, cell[j + 2] > b)]:
                    if touches:
                        record = corners[ends[side][end]]
                        record["touch"].append(k)
                        if extends:
                            record["past"].append(k)
                spans = _free(lo + .23, hi - .23, shadow)
                contacts.append(dict(node=k, extent=[lo, hi], length_m=round(hi - lo, 5),
                                     segments=spans, clear_m=_longest(spans)))
            for d in plan["doors"]:
                if key not in (d["a"], d["b"]) or d["axis"] != axis or abs(d["point"][axis] - c) > 1e-6:
                    continue
                u, w = d["point"][j], d["width"]
                k = d["b"] if d["a"] == key else d["a"]
                openings.append(dict(id=d["id"], other=k, at=u, width_m=w, kind=d["kind"],
                                     verified=d["id"] in verified))
                if d["kind"] == "interface":
                    taken.append((u - w / 2, u + w / 2))
            # End allowances per continuous contact and the actual column
            # exclusion in traffic_review.valid_cut, not one global reserve.
            clear = _free(a + .23, b - .23, shadow)
            spare = []
            for lo, hi in _free(a, b, taken):
                spare.extend(_free(lo + .23, hi - .23, shadow))
            sides[name] = dict(axis_m=round(b - a, 5), fixed_m=c, extent=[a, b], clear=clear,
                               adjacent=contacts, cuts=openings, exposed=spare, longest_exposed_m=_longest(spare))
        rows = list(sides.values())
        out[key] = dict(axis_m=round(sum(s["axis_m"] for s in rows), 4),
                        adjacent_m=round(sum(c["length_m"] for s in rows for c in s["adjacent"]), 4),
                        clear_m=round(sum(b - a for s in rows for a, b in s["clear"]), 4),
                        exposed_m=round(sum(b - a for s in rows for a, b in s["exposed"]), 4),
                        cut_m=round(sum(d["width_m"] for s in rows for d in s["cuts"]), 4),
                        strip_m=strip, required_strip_m=sizes[key]["short"], after_posts=bool(columns),
                        sides=sides, corners=corners)
    return out


def walks(p, g, plan, verified):
    """Follow only verified cuts. An ordered route must meet its office or waiting point."""
    columns, cells = plan.get("columns", []), plan["boxes"]
    obstacles = union_all([box(x - .18, y - .18, x + .18, y + .18) for x, y in columns])
    transit = {k for k, v in g["nodes"].items() if v.get("transit")}
    waits = {k for k, v in g["nodes"].items() if v["kind"] == "waiting"}
    networks, gates, windows = defaultdict(nx.Graph), defaultdict(list), defaultdict(set)
    errors = []

    def trace(via, doors):
        record = dict(via=via, cuts=[d["id"] for d in doors])
        if not columns:
            return record
        try:
            path = _trace(plan, via, doors)
        except (nx.NetworkXNoPath, nx.NodeNotFound) as exc:
            errors.append(f"indoor {via} {exc}")
            return record
        points = path["polyline"]
        line = LineString(points) if len(points) > 1 else None
        zone = union_all([box(*cells[k]) for k in via if k in cells]).buffer(1e-7)
        if (line is None or line.intersects(obstacles) or not zone.covers(line)
                or not all(d["point"] in points for d in doors)):
            errors.append(f"post or cut {via}")
            return record
        return record | path

    crossings = {}
    for d in plan["doors"]:
        if d["id"] not in verified:
            continue
        a, b = d["a"], d["b"]
        if d["kind"] == "interface":
            gates[role(b[1:])].append(b)
        for who in d["roles"]:
            if d["kind"] == "window":
                windows[who].add(b)
                networks[who].add_edge(a, "$" + b, cut=d)
            else:
                networks[who].add_edge(a, b, cut=d)
        if d["kind"] == "window":
            via = [a, "$" + b]
        else:
            via = [b, a] if d["kind"] == "interface" else [a, b]
        crossings[d["id"]] = trace(via, [d])

    def leg(who, via):
        doors = [networks[who][a][b]["cut"] for a, b in pairwise(via)]
        return trace(via, doors)

    def find(who, starts, target):
        for start in starts:
            subgraph = networks[who].subgraph(transit | {start, target})
            if start in subgraph and target in subgraph and nx.has_path(subgraph, start, target):
                return leg(who, nx.shortest_path(subgraph, start, target))

    contract = p.get("source_contract", {})
    if contract.get("entrances"):
        gates = defaultdict(list)
        for key, gate in contract["entrances"].items():
            gates[gate["role"]].append("@" + key)
    roles, counter, exposures = {}, {}, []
    for k, dest in contract.get("destination_obligations", {}).items():
        if k not in cells:
            continue
        roles[k] = {who: find(who, ["@" + a for a in dest["anchor_ids"][who]], k) for who in dest["roles"]}
        if "patient" not in dest["roles"] and find("patient", gates["patient"], k):
            exposures.append(k)
        if dest["patient_service_window"]:
            counter[k] = find("patient", gates["patient"], "$" + k)
    trips = {}
    for trip in p["trips"]:
        who = role(trip["role"])
        stops = ["@" + trip["gate"] if k == "@" else "$" + k if k in windows[who] else k for k in trip["stops"]]
        trips[trip["id"]] = [find(who, [x], y) for x, y in pairwise(stops)]
    clinical = {}
    for e in g["relations"]:
        if "clinical_route" not in e or e["level"] != "must":
            continue
        witness = clinical_witness(g, e, verified)
        record = clinical[e["b"]] = dict(mode=e["clinical_route"]["mode"], witness=witness)
        if not witness:
            errors.append("clinical " + e["id"])
            continue
        for who, first in (("patient", "patient_arrival"), ("staff", "arrival")):
            approach = leg(who, witness[first])
            onward = leg(who, witness[who])
            combined = witness[first] + witness[who][1:]
            no_wait = not set(combined) & waits
            if who == "staff" and not no_wait:
                errors.append("wait exposure " + e["id"])
            item = record[who] = dict(arrival=approach, onward=onward, no_wait=no_wait)
            if "polyline" in approach and "polyline" in onward:
                if approach["polyline"][-1] != onward["polyline"][0]:
                    errors.append("discontinuous clinical walk " + e["id"])
                else:
                    item["indoor_m"] = round(approach["indoor_m"] + onward["indoor_m"], 3)
    totals = dict(clinics=len(clinical), staff_no_wait=sum(
        "indoor_m" in v.get("staff", {}) and v["staff"]["no_wait"] for v in clinical.values()),
        patient_ordered=sum("indoor_m" in v.get("patient", {}) for v in clinical.values()),
        post_crossings=sum("polyline" in x for x in crossings.values()),
        obligations=sum(map(len, roles.values())), role_walks=dict(Counter(
            who for dest in roles.values() for who, leg_record in dest.items() if leg_record and "polyline" in leg_record)),
        windows=sum(bool(v and "polyline" in v) for v in counter.values()),
        trips=sum(all(v and "polyline" in v for v in legs) for legs in trips.values()))
    return dict(roles=roles, windows=counter, trips=trips, clinical=clinical, cuts=crossings,
                total=totals, patient_exposure=exposures, errors=errors)


def hard_edges(original, g, verified, staff_nodes, parent_of=None):
    """Contract only the new staff junctions. Never reinterpret a window or gate."""
    if not original:
        return None
    staff = set(staff_nodes)
    root = next((e["a"] for e in original["relations"] if e["type"] == "interface" and
                 (e.get("entrance_role") == "staff" or e["b"] == "@staff")), None)
    mapping = {k: root for k in staff if k not in original["nodes"]} | (parent_of or {})
    before = {e["id"]: e for e in original["relations"] if e["level"] == "must"}
    after = {e["id"]: e for e in g["relations"]}
    outside, omitted, changed, moved, extra = [], [], [], [], []
    ok = 0
    for key, e in before.items():
        if key not in after:
            present = e["a"] in g["nodes"] and (e["b"] in g["nodes"] or e["b"].startswith("@"))
            (omitted if present else outside).append(key)
            continue
        actual = after[key]
        if actual != e:
            restored = actual | {k: mapping.get(actual[k], actual[k]) for k in ("a", "b")}
            if restored != e or e["type"] != "door" or e["roles"] != ["staff"]:
                changed.append(key)
                continue
            moved.append(key)
        ok += key in verified
    for key, e in after.items():
        if key in before or e["level"] != "must":
            continue
        if not ({e["a"], e["b"]} <= staff and e["type"] == "open" and e["roles"] == ["staff"]):
            extra.append(key)
    return dict(total=len(before), verified=ok, moved=moved, outside=outside, omitted=omitted,
                changed=changed, unexplained=extra)


def _extra_grid(plan, g, sizes, placement, seed):
    """Use the normal four trials if admission stopped before support search."""
    trials = []
    pitch = plan["reference_pitch"]
    protected = support_plan(plan, placement, g, sizes)
    for i, extra in enumerate([None, 0, 1, 2]):
        rec = dict(seed=seed + i, extra=extra, budget=1, workers=1)
        trials.append(rec)
        try:
            grid = posts(protected, pitch, seed + i, extra, rec, budget=1)
        except Conflict as exc:
            rec["errors"] = [str(exc)]
            continue
        return plan | grid, trials
    return plan, trials


def evaluate(p, g, sizes, placement, pitch, seed, staff_nodes, assembled=None, *, original=None, parent_of=None):
    """Preserve the production outcome and record secondary checks separately."""
    summary = dict(status=placement.get("status"), floor_pass=False, task=len(p["rooms"]))
    result = dict(summary=summary, seed=seed, placement=placement)
    if not placement.get("boxes"):
        summary["unverified"] = "no position"
        return result
    validate_graph(g)
    cells = placement["boxes"]
    assert cells.keys() == g["nodes"].keys()
    staff = sorted(set(staff_nodes) & cells.keys())
    sizes = {k: sizes[k] for k in cells}
    pos = placement | dict(gate_anchor_tolerance=pitch)
    row = result["assembled"] = assembled if assembled is not None else assemble(p, g, sizes, pos, pitch, seed)
    summary.update(assembly_errors=row["errors"], staff_nodes=staff, rooms=len(p["rooms"].keys() & cells.keys()))
    if "plan" not in row:
        summary["unverified"] = row.get("pending", "no assembled cutting plan")
        return result
    plan = row["plan"]
    assert plan["boxes"] == cells and envelope(plan) == row["enclosure"]
    assert cuts(g, pos) == [{k: v for k, v in d.items() if k != "path"} for d in plan["doors"]]
    if not plan.get("columns") and not row.get("grids"):
        plan, result["diagnostic_grids"] = _extra_grid(plan, g, sizes, pos, seed)
    result["plan"] = plan
    columns = plan.get("columns", [])
    grid = bool(columns)
    env = row["enclosure"]
    errors = []
    shape = union_all([box(*b) for b in cells.values()])
    courts = plan.get("courts", [])
    holes = {f"yard{i}": Polygon(y["outline"]).bounds for i, y in enumerate(courts)}
    site = dict(size=domain(p).bounds[2:], building=True, holes=holes, columns=columns)
    test = result["review"] = review(g, sizes, site, plan)
    errors.extend(test["errors"])
    verified = set(test["verified"])
    required = {e["id"] for e in g["relations"] if e["level"] == "must" and e["type"] in OPENINGS}
    if required - verified:
        errors.append("unverified openings")
    before = result["source"] = hard_edges(original, g, verified, staff_nodes, parent_of)
    if before and any(before[k] for k in ("omitted", "changed", "unexplained")):
        errors.append("changed or missing source relation")
    net = nx.Graph()
    net.add_nodes_from(staff)
    for d in plan["doors"]:
        if (d["id"] in verified and d["kind"] in ("open", "door") and d["roles"] == ["staff"]
                and d["a"] in staff and d["b"] in staff):
            net.add_edge(d["a"], d["b"])
    connected = bool(staff) and nx.is_connected(net)
    if not connected:
        errors.append("staff network")
    if grid:
        result["posts"] = check_posts(plan, shape, errors)
        errors.extend(passage_errors(plan, g, sizes))
        if any(not domain(p).covers(box(x - .18, y - .18, x + .18, y + .18)) for x, y in columns):
            errors.append("post setback")
        result["building"] = audit(p, g, sizes, plan)
        assert env == result["building"]["enclosure"]
    else:
        errors.append("no post grid")
    gates = entries(plan)
    errors.extend(exterior_errors(p, plan | dict(doors=gates, columns=columns)))
    fixed = anchors(p)
    if sorted(d["b"][1:] for d in gates) != sorted(fixed):
        errors.append("entry set")
    offsets = {}
    for d in gates:
        k = d["b"][1:]
        j = 1 - d["axis"]
        offsets[k] = round(abs(fixed[k][j] - d["point"][j]), 5)
        face = approach_face(p, k)
        if (d["path"][0] != fixed[k] or d["path"][-1] != d["point"] or offsets[k] > pitch + 1e-6
                or d["axis"] != face % 2 or d["point"][d["axis"]] != cells[d["a"]][face]):
            errors.append("entry alignment " + k)
    primary = "@" + p.get("source_contract", {}).get("primary", "main")
    lobby = next((d["a"] for d in gates if d["b"] == primary), None)
    if test["areas"].get(lobby, 0) < p["brief"]["lobby"]:
        errors.append("lobby")
    geometry = result["geometry"] = _metric._geometry(p, dict(graph=g, sizes=sizes), plan, test, supports=grid)
    geometry.update(bounds=list(shape.bounds), components=len(getattr(shape, "geoms", [shape])),
                    facade_m=env["facade_m"], axis_fill_ratio=round(shape.area / shape.envelope.area, 4),
                    enclosed_holes_m2=[round(h.area, 4) for h in cavities(shape)],
                    court_areas_m2=[round(Polygon(y["outline"]).area, 4) for y in courts])
    if shape.geom_type != "Polygon" or not geometry["setbacks_cover_shell"]:
        errors.append("footprint or setback")
    if env["axis_holes"] or env["wall_cavities_m2"] or env["unassigned_m2"]:
        errors.append("enclosure")
    result["anchors"] = fixed
    result["faces"] = measure_faces(plan, staff, sizes, verified)
    names, out_of_band, records = [], [], {}
    for key in sorted(p["rooms"].keys() & cells.keys()):
        spec = p["rooms"][key]
        if not spec.get("name") or spec["name"] != g["nodes"][key]["name"] or sizes[key]["name"] != spec["name"]:
            names.append(key)
        area = test["areas"][key]
        band = spec.get("range_m2")
        if band and not band[0] - .001 <= area <= band[1] + .001:
            out_of_band.append(key)
        records[key] = dict(name=spec["name"], service=spec["service"], kind=spec["kind"], net_m2=area,
                            limits=[spec["area"], spec["cap"]], target=spec.get("programme_target"), band=band)
        if not spec["area"] - .001 <= area <= spec["cap"] + .001:
            errors.append("original net area " + key)
    result["rooms"] = records
    if names:
        errors.append("room name mismatch")
    paths = result["paths"] = walks(p, g, plan, verified)
    errors.extend(paths["errors"])
    if paths["patient_exposure"]:
        errors.append("patient exposure")
    counts = paths["total"]
    if grid and (sum(counts["role_walks"].values()) < counts["obligations"]
                 or counts["windows"] < len(paths["windows"])):
        errors.append("local roles or windows")
    if grid and counts["post_crossings"] != len(required):
        errors.append("untraced opening")
    summary.update(rooms=len(records), missing=len(geometry["missing_rooms"]), named=len(records) - len(names),
                   wrong_names=names, off_target_band=out_of_band, shell_m2=env["shell_m2"],
                   gross_range=p["gross"], unassigned_m2=env["unassigned_m2"], axis_holes=env["axis_holes"],
                   courts=len(courts), openings=len(required), verified=len(required & verified),
                   entries=len(gates), offsets_m=offsets, gates_expected=len(fixed), columns=len(columns),
                   min_strip_m=geometry["min_strip_m"] if grid else None, staff_connected=connected,
                   diagnostic_grid="diagnostic_grids" in result, paths=counts, errors=errors)
    summary["floor_pass"] = bool(
        before and not before["outside"] and not errors and not geometry["missing_rooms"]
        and not row["errors"] and grid and not result["building"]["errors"]
        and counts["trips"] == len(p["trips"]))
    return result


def _landings(cells, face, e, fixed):
    """All integral translations preserving the CP opening overlap on this edge."""
    k, u = (e["a"], e["b"]) if e["a"] in cells else (e["b"], e["a"])
    local, host = cells[k], fixed[u]
    side_a = face if k == e["a"] else (face+2) % 4
    if e.get("face") and e["face"] != "WSEN"[side_a]:
        return set()
    width = e.get("width", 1.8 if e["type"] == "open" else 1.1)
    span = 2 * (ceil(ceil(width * 10) / 2) + 3)
    j = 1 - face % 2
    if min(local[j+2] - local[j], host[j+2] - host[j]) < span:
        return set()
    near = host[(face+2) % 4] - local[face]
    low, high = host[j] + span - local[j+2], host[j+2] - span - local[j]
    return {(near, i) if j else (i, near) for i in range(low, high+1)}


def _rigid(fixed, group, eid, edges):
    """Exhaustive necessary test. Both ends and every irregular occupied cell count.

    Existing rooms and staff/public receivers are frozen. Ignore posts, prior cuts,
    approach corridors, setbacks and all not-yet-placed groups, making this weaker
    than the real solve. Infeasibility here is conditional on these rigid offers.
    """
    def obstruction(cells, dx, dy):
        for k, (x, y, u, v) in cells.items():
            for q, (l, b, r, t) in fixed.items():
                if x+dx < r and y+dy < t and u+dx > l and v+dy > b:
                    return k, q

    stats = []
    for slot, option in enumerate(group["rows"]):
        for pose, (cells, faces) in enumerate(rotations(option)):
            assert eid in faces and not (cells.keys() & fixed.keys())
            starts = _landings(cells, faces[eid], edges[eid], fixed)
            joint, unknown = starts.copy(), []
            for key, side in faces.items():
                if key == eid:
                    continue
                e = edges[key]
                if e["a"] not in fixed and e["b"] not in fixed:
                    unknown.append(key)
                else:
                    joint.intersection_update(_landings(cells, side, e, fixed))
            collisions = Counter()
            remain = clear = 0
            for origin in sorted(starts):
                hit = obstruction(cells, *origin)
                if not hit:
                    clear += 1
                    remain += origin in joint
                elif origin in joint:
                    collisions[" / ".join(hit)] += 1
            stats.append(dict(slot=slot, pose=pose, work=len(starts), work_no_overlap=clear,
                              joint=len(joint), joint_no_overlap=remain, unknown_hosts=unknown,
                              first_collisions=dict(collisions)))
    if not stats:
        return None
    counts = {key: sum(row[key] for row in stats)
              for key in ("work", "work_no_overlap", "joint", "joint_no_overlap")}
    return dict(service=group["h"]["feedback"]["service"], poses=stats, **counts,
                fixed_ports_only=any(q["unknown_hosts"] for q in stats),
                conditional_block=counts["joint_no_overlap"] == 0)


def pending_faces(result, expanded_graph, groups=None):
    """Unoccupied intervals for each pending work contact, under the frozen positions.

    Raw runs reserve existing neighbours and the actual exterior opening. The stricter
    exposed lengths also deduct jambs and post shadows. A free run never proves fit.
    """
    cells = result["plan"]["boxes"]
    fixed = {k: tuple(round(x*10) for x in r) for k, r in cells.items()}
    assert all(abs(x/10-y) < 1e-6 for k, r in fixed.items() for x, y in zip(r, cells[k]))
    edges = {e["id"]: e for e in expanded_graph["relations"]}
    by_port = {key: group for group in (groups or {}).values() if group["rows"]
               for key in group["rows"][0]["ports"]}
    nodes = {}
    for k, face in result["faces"].items():
        raw, remaining = {}, {}
        for direction, side in face["sides"].items():
            taken = [q["extent"] for q in side["adjacent"]]
            taken.extend([q["at"]-q["width_m"]/2, q["at"]+q["width_m"]/2]
                         for q in side["cuts"] if q["kind"] == "interface")
            raw[direction] = _free(*side["extent"], taken)
        nodes[k] = dict(raw=raw, remaining=remaining)
        for eid, e in edges.items():
            if e["level"] != "must" or e["type"] not in ("open", "door", "window"):
                continue
            if k not in (e["a"], e["b"]):
                continue
            other = e["a"] if e["b"] == k else e["b"]
            if other in fixed:
                continue
            width = e.get("width", 1.8 if e["type"] == "open" else 1.1)
            faces = e.get("face") or "WSEN"
            if k == e["b"]:
                faces = faces.translate(str.maketrans("WSEN", "ENWS"))
            span = max(_longest(raw[q]) for q in faces)
            clear = max(face["sides"][q]["longest_exposed_m"] for q in faces)
            item = remaining[eid] = dict(other=other, width_m=width, longest_axis_m=span,
                                          max_clear_m=clear, blocked_before_posts=span+1e-6 < width,
                                          blocked_by_clearance=clear+1e-6 < width)
            if eid in by_port:
                item["rigid"] = _rigid(fixed, by_port[eid], eid, edges)
    return nodes


def _readback(result, d, groups):
    """Recover each actually placed department, then test the remaining ones."""
    cells = result["plan"]["boxes"]
    staff = set(result["faces"])
    combined = union_all([box(*cells[k]) for k in sorted(staff)])
    verified = result["review"]["verified"]
    known, projections = {}, {}
    state = result["placement"].get("partial_state", result["placement"]["state"])
    released = {member for key, group in groups.items() if key not in state
                for member in group["region"]["members"] if member in cells}
    edges = {e["id"]: e for e in d["graph"]["relations"]}
    for key, group in groups.items():
        motif = group["h"]
        if motif["work"] not in cells:
            continue
        host = motif["staff"]
        if key not in state:
            # A work stub is not a fixed department. Give back all missing
            # departments' stubs at once, then retest each complete rigid offer.
            free = {k: [round(v*10) for v in r] for k, r in cells.items() if k not in released}
            port, = [eid for eid in group["rows"][0]["ports"] if host in (edges[eid]["a"], edges[eid]["b"])]
            projections[key] = _rigid(free, group, port, edges)
            continue
        x, y, _, _, index = state[key]
        slot, pose = divmod(index, 8)
        local, ports = list(rotations(group["rows"][slot]))[pose]
        assert all([x+r[0], y+r[1], x+r[2], y+r[3]] == [round(v*10) for v in cells[k]]
                   for k, r in local.items())
        fixed = {k: [round(v*10) for v in r] for k, r in cells.items() if k not in local}
        for eid, face in ports.items():
            assert (x, y) in _landings(local, face, edges[eid], fixed)
        work, = [eid for eid in ports if host in (edges[eid]["a"], edges[eid]["b"])]
        actual = _rigid(fixed, group, work, edges)
        assert actual["poses"][index]["joint_no_overlap"]
        known[key] = dict(service=actual["service"], pose=index, origin_dm=[x, y],
                          both_possible=actual["joint_no_overlap"], recovered=True)
    remaining = pending_faces(result, d["graph"], groups)
    projection = dict(released_together=sorted(released), rigid_after_release=projections) if projections else {}
    return dict(known=known, pending=remaining, verified_relations=len(verified), **projection,
                axis_sum_m=round(sum(v["axis_m"] for v in result["faces"].values()), 4),
                union_perimeter_m=round(combined.length, 4),
                network_links=[dict(id=q["id"], point=q["point"], width=q["width"], verified=q["id"] in verified)
                               for q in result["plan"]["doors"] if {q["a"], q["b"]} <= staff])


def main(tag, name, *sources):
    from landing import WORK, HERE, read193
    from inspect_floor import review as inspect
    assert name.replace("-", "").isalnum() and sources
    _, d, groups = read193(tag)
    report = dict(
        scope="Fixed axes only. Counts use every verified offer and all eight orientations. "
              "Work counts individual 0.1 m translations, joint also aligns all other present hosts. "
              "No_overlap rejects any room intersection. No credit from site, gate approaches or posts in "
              "the rigid test. Positive counts do not establish fit. This does not decide a movable floor.",
        study=tag, study_sha256=sha256((WORK/tag/"study.json").read_bytes()).hexdigest(),
        reproduce=f".venv/Scripts/python.exe -B -X utf8 experiments/{HERE.name}/verify.py " + " ".join(sys.argv[1:]),
        cases={})
    for source in sources:
        path = WORK/(source+".json")
        result = inspect(path, 193)
        record = _readback(result, d, groups)
        report["cases"][source] = dict(source_sha256=sha256(path.read_bytes()).hexdigest(), **record)
        print(source, record["known"], record["union_perimeter_m"])
    target = HERE/"checkpoints"/(name+".json")
    if target.exists():
        assert json.loads(target.read_bytes()) == report, "different receipt, use another name"
    else:
        with target.open("x", encoding="utf8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(target.name, sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    main(*sys.argv[1:])
