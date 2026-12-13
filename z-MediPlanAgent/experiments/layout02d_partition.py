"""Offline strip dissection for dual-access units. Positions are solved, not supplied."""
from collections import defaultdict
from math import sqrt
from time import perf_counter

from ortools.sat.python import cp_model
from shapely import box, union_all

from tools.layout_embedding import (SITE_SIDES, approach, assemble_layout, bounding_perimeter,
                                    contact_options, create_room, formal_graph, mask_cells, room_sizes)


def interfaces(inp):
    """Find sibling packs from the actual pair of distributors, not room numbering."""
    topo = inp["spatial_topology"]
    info = {s["id"]: s for s in topo["instances"]}
    graph = formal_graph(topo)
    types = {k: v["semantics"]["type"] for k, v in info.items()}
    packs = defaultdict(list)
    for k in graph:
        if types[k] in ("corridor", "hall", "entrance"):
            continue
        if graph.degree[k] == 2 and all(types[n] in ("corridor", "hall") for n in graph[k]):
            packs[tuple(sorted(graph[k]))].append(k)
    pair = max(packs, key=lambda p: len(packs[p]))
    # The controlled side carries the clean store and nurse contact.
    rear, front = sorted(pair, key=lambda k: -sum(types[n] == "storage" for n in graph[k]))
    return graph, info, types, rear, front, {next(k for k in p if k != rear): v
                                            for p, v in packs.items() if rear in p and len(v) >= 2}


class Cut:
    def __init__(self, inp, config, adaptive, variant, fold=False):
        self.model = m = cp_model.CpModel()
        self.graph, self.info, self.types, self.rear, self.front, self.packs = interfaces(inp)
        self.inp, self.config, self.adaptive, self.variant = inp, config, adaptive, variant
        self.fold = fold
        self.amount = {s["id"]: s["unit_net_m2"]["value"] for s in inp["design_brief"]["rooms"]}
        site = inp["site"]
        self.origin, self.w, self.h, obstacles, _ = mask_cells(site, 500)
        if obstacles or config.grid_mm != 500:
            raise ValueError("This pilot requires a rectangular 500 mm grid")
        self.domain, self.r, self.entries, self.cost, self.zones = {}, {}, {}, [], []
        xi, yi = [], []
        for k, v in sorted(self.info.items()):
            sizes = room_sizes(self.amount.get(v["room_id"]), self.types[k], self.graph.degree[k],
                               500, self.w, self.h, config.area_tolerance)
            self.domain[k] = sizes
            p = self.r[k] = create_room(m, k, sizes, self.w, self.h)
            xi.append(m.new_interval_var(p.x, p.width, p.right, k + "_x"))
            yi.append(m.new_interval_var(p.y, p.height, p.top, k + "_y"))
            self.cost.append(p.penalty * (1 if v["room_id"] is None else 3))
            if self.types[k] in ("treatment", "consultation", "examination"):
                # Pay for proportions beyond the observed upper quartile and for narrow frontage.
                self.excess(5*p.width - 9*p.height, 3)
                self.excess(5*p.height - 9*p.width, 3)
                self.excess(6-p.width, 80)
                self.excess(6-p.height, 80)
        m.add_no_overlap_2d(xi, yi)
        for anchor in site["entrance_anchors"]:
            k = anchor["id"]
            side, distance, apron = approach(m, self.r[k], anchor["point"], site, self.origin,
                                              self.w, self.h, config, k)
            if apron:
                m.add_no_overlap_2d([*xi, apron[0]], [*yi, apron[1]])
            self.entries[k] = side
            self.cost.append(2*distance)
        self.fixed = set()
        self.reasons = []

    def one(self, kind):
        k, = [k for k in self.r if self.types[k] == kind]
        return k

    def excess(self, expr, weight):
        v = self.model.new_int_var(0, 1000, "excess")
        self.model.add_max_equality(v, [0, expr])
        self.cost.append(weight*v)

    def align(self, a, b, weight=4):
        delta = self.model.new_int_var(0, 200, "step")
        self.model.add_abs_equality(delta, a-b)
        self.cost.append(delta * weight)

    def join(self, a, b, side=0, span=3):
        """a is west of b (0), or south of b (2), in grid coordinates."""
        p, q = self.r[a], self.r[b]
        if side == 0:
            end, start, u, v = p.right, q.x, (p.y, q.y), (p.top, q.top)
        else:
            end, start, u, v = p.top, q.y, (p.x, q.x), (p.right, q.right)
        self.model.add(end == start)
        for low in u:
            for high in v:
                self.model.add(low + span <= high)
        self.fixed.add(frozenset((a, b)))

    def ribbon(self, keys, name, equal=True):
        for a, b in zip(keys, keys[1:]):
            self.join(a, b)
            if equal:
                self.model.add(self.r[a].y == self.r[b].y)
                self.model.add(self.r[a].top == self.r[b].top)
        self.zones.append((name, keys))

    def divide(self, front, keys, vertical=False):
        """Top-down freezes a parent rectangle. Coupled search projects feasible child cuts back."""
        m, r = self.model, self.r
        name = "between " + front + " and " + self.rear
        if vertical:
            self.zones.append((name, keys))
            for a, b in zip(keys, keys[1:]):
                self.join(a, b, 2)
        else:
            self.ribbon(keys, name)
        for k in keys:
            self.join(front, k, 0 if vertical else 2)
            self.join(k, self.rear, 0 if vertical else 2)
        total = sum(self.amount[self.info[k]["room_id"]] for k in keys)
        # Propose a common depth from unit area and the pilot aspect prior.
        depth = round(2*sqrt(total / len(keys) * 1.8))
        if self.variant // 2:
            dominant = self.packs[self.front]
            budget = sum(self.amount[self.info[k]["room_id"]] for k in dominant)
            depth = round(2*sqrt(budget / len(dominant) * 1.8))
        extent = round(4*total/depth)
        reach = max(s[int(vertical)] for s in self.domain[front])
        # Save the projection of each possible common depth and row length.
        projected = []
        for h in sorted(set.intersection(*[{y for _, y, _ in self.domain[k]} for k in keys])):
            spans = {(0, 0)}
            for pos, k in enumerate(keys):
                spans = {(s+w, j+(3 if pos in (0, len(keys)-1) else w))
                         for s, j in spans for w, d, _ in self.domain[k] if d == h}
            projected.extend((h, s, j) for s, j in sorted(spans) if j <= reach)
        if vertical:
            parent = r[keys[-1]].top - r[keys[0]].y
            cut_depth, available = r[keys[0]].width, r[front].height
        else:
            parent = r[keys[-1]].right - r[keys[0]].x
            cut_depth, available = r[keys[0]].height, r[front].width
        length = m.new_int_var(1, max(self.w, self.h), "zone_width")
        m.add(length == parent)
        if self.adaptive:
            m.add_allowed_assignments([cut_depth, length, available],
                                      sorted({(h, s, w) for h, s, j in projected
                                              for w in range(j, reach+1)}))
        else:
            m.add(cut_depth == depth)
            m.add(length == extent)
        self.reasons.append(dict(keys=keys, nominal=[extent, depth], parent_limit=reach,
                                 feasible_width_depth_min_contact=projected,
                                 nominal_allowed=any((d, s) == (depth, extent) for d, s, _ in projected)))

    def single_arrival(self):
        """Two through distributors with a shared transverse arrival and outpatient annex."""
        m, r, f, b = self.model, self.r, self.front, self.rear
        bridge, = set(self.graph[f]) & set(self.graph[b]) - set(self.packs[f])
        entry = self.one("entrance")
        desk, nurse, clean = self.one("registration"), self.one("nurse_station"), self.one("storage")
        toilet = self.one("toilet")
        lobby, = [k for k in self.graph[bridge] if self.types[k] == "hall"]
        diag, = [k for k in self.graph[f] if self.types[k] == "hall" and k != lobby]
        tests = sorted(set(self.graph[diag]) - {f})
        row = sorted(self.packs[f], key=lambda k: (self.types[k], k))
        rear_pod = self.variant % 2
        if not rear_pod:
            row.reverse()
        self.divide(f, row)
        self.join(bridge, f)
        self.join(bridge, b)
        m.add(r[row[0]].x == r[f].x)
        m.add(r[bridge].y == r[f].y)
        m.add(r[bridge].top == r[b].top)
        self.zones.append(("distribution", [bridge, f, b]))
        for k in (entry, desk):
            self.join(k, bridge)
        self.join(entry, desk, 2)
        m.add(r[desk].x == r[entry].x)
        m.add(r[entry].y == r[bridge].y)
        self.align(r[desk].top, r[bridge].top)
        self.zones.append(("arrival", [entry, desk]))
        if rear_pod:
            self.ribbon([nurse, clean], "staff")
            for k in (nurse, clean):
                self.join(b, k, 2)
            m.add(r[nurse].x == r[b].x)
            m.add(r[row[-1]].right == r[b].right)
        else:
            self.ribbon([nurse, clean], "staff")
            self.join(row[-1], nurse)
            for k in (nurse, clean):
                self.join(k, b, 2)
                m.add(r[k].y == r[row[-1]].y)
            m.add(r[b].right == r[clean].right)
        # The patient-facing annex is either transverse to the hall or cut in depth.
        self.join(lobby, bridge, 2)
        for k in (lobby, toilet, diag):
            self.join(k, f, 2)
        self.ribbon([lobby, toilet, diag], "public", equal=False)
        self.align(r[lobby].x, r[entry].x)
        self.align(r[toilet].y, r[lobby].y)
        self.align(r[toilet].y, r[diag].y)
        m.add(r[lobby].x <= r[bridge].x)
        m.add(r[f].right >= r[row[-1]].right)
        self.align(r[f].right, r[b].right)
        if self.variant // 2:
            self.ribbon(tests, "testing")
            for k in tests:
                self.join(k, diag, 2)
            m.add(r[tests[0]].x == r[diag].x)
            m.add(r[tests[-1]].right == r[diag].right)
            m.add(r[f].right == r[diag].right)
        else:
            self.join(tests[0], tests[1], 2)
            for k in tests:
                self.join(diag, k)
            m.add(r[tests[0]].right == r[tests[1]].right)
            m.add(r[tests[1]].top == r[diag].top)
            m.add(r[tests[0]].y == r[diag].y)
            self.align(r[tests[1]].right, r[f].right)
            self.zones.append(("testing", tests))

    def separate_entries(self):
        """Allocate ordered public fronts opposite a continuous controlled distributor."""
        r, m, b, f = self.r, self.model, self.rear, self.front
        public, = [k for k in self.packs if self.types[k] == "corridor"]
        other, = set(self.packs) - {public, f}
        entry = next(k for k in self.entries if public in self.graph[k])
        staff = next(k for k in self.entries if b in self.graph[k])
        out, = set(self.entries) - {entry, staff}
        waste, = self.graph[out]
        buffer = self.one("waste_handling")
        clean, nurse, toilet = self.one("storage"), self.one("nurse_station"), self.one("toilet")
        self.ribbon([other, public, f], "fronts", equal=False)
        previous = None
        for hub in (other, public, f):
            keys = sorted(self.packs[hub], key=lambda k: (self.types[k], k))
            if hub == f and self.variant % 2:
                keys.insert(0, keys.pop())
            self.divide(hub, keys)
            if previous:
                self.join(previous, keys[0])
                # No crack at a stepped seam: the front cut must then line up with it.
                flush = m.new_bool_var("flush")
                m.add(r[previous].y == r[keys[0]].y).only_enforce_if(flush)
                m.add(r[hub].x == r[keys[0]].x).only_enforce_if(flush.Not())
            else:
                m.add(r[keys[0]].x == 0)
                m.add(r[hub].x == 0)
            previous = keys[-1]
        self.align(r[f].right, r[previous].right)
        self.align(r[public].y, r[f].y)
        if self.variant // 2:
            self.join(entry, public, 2)
            self.join(toilet, public, 2)
            self.join(entry, toilet)
            m.add(r[entry].top == r[other].y)
            m.add(r[toilet].y == r[entry].y)
        else:
            self.join(entry, public)
            self.join(entry, other, 2)
            m.add(r[entry].right == r[other].right)
            self.align(r[entry].y, r[public].y)
            self.join(toilet, public, 2)
            m.add(r[toilet].right == r[public].right)
        self.zones.append(("arrival", [entry, toilet]))
        if self.fold:
            self.ribbon([b, buffer], "rear distributor")
            self.ribbon([staff, clean, nurse, waste, out], "return", equal=False)
            for k in (staff, clean, nurse):
                self.join(b, k, 2)
            self.join(buffer, waste, 2)
            for k in (clean, nurse, waste, out):
                m.add(r[k].y == r[staff].y)
                self.align(r[k].top, r[staff].top)
            self.align(r[buffer].right, r[previous].right)
            self.align(r[out].right, r[buffer].right)
            return
        # Service spine between fixed opposite parcel faces, with free segment lengths.
        self.ribbon([b, buffer, waste, out], "transfer", equal=False)
        for k in (buffer, waste, out):
            m.add(r[k].y == r[b].y)
            self.align(r[k].top, r[b].top)
        self.join(b, staff, 2)
        if self.variant // 2:
            self.ribbon([staff, clean, nurse], "staff")
        else:
            self.ribbon([clean, nurse], "staff")
            m.add(r[nurse].right == r[b].right)
        for k in (clean, nurse):
            self.join(b, k, 2)
        self.align(r[nurse].right, r[previous].right, 2)

    def end_hall(self):
        """A transverse entry hall, with the two distributors departing at right angles."""
        m, r, f, b = self.model, self.r, self.front, self.rear
        bridge, = (set(self.graph[f]) & set(self.graph[b])) - set(self.packs[f])
        entry, desk = self.one("entrance"), self.one("registration")
        nurse, clean, wc = self.one("nurse_station"), self.one("storage"), self.one("toilet")
        lobby, = [k for k in self.graph[bridge] if self.types[k] == "hall"]
        diag, = [k for k in self.graph[f] if self.types[k] == "hall" and k != lobby]
        tests = sorted(set(self.graph[diag]) - {f})
        row = sorted(self.packs[f], key=lambda k: (self.types[k], k), reverse=True)
        self.divide(f, row, vertical=True)
        for k in (f, row[-1], b, lobby):
            self.join(k, bridge, 2, 3 if k != row[-1] else 1)
        for k in (f, b):
            m.add(r[k].y == r[row[0]].y)
        self.join(entry, bridge)
        self.join(bridge, desk, 2)
        m.add(r[entry].y == r[bridge].y)
        m.add(r[entry].top == r[desk].top)
        m.add(r[entry].right == r[desk].x)
        m.add(r[bridge].right == r[b].right)
        self.align(r[desk].right, r[bridge].right)
        self.zones.extend([("arrival", [entry, bridge, desk]), ("distribution", [f, b])])
        for k in (lobby, wc, diag):
            self.join(k, f)
        self.join(diag, wc, 2)
        self.join(wc, lobby, 2)
        m.add(r[lobby].x == 0)
        self.align(r[wc].x, r[lobby].x)
        self.align(r[wc].x, r[diag].x)
        m.add(r[diag].y == r[f].y)
        self.zones.append(("public", [diag, wc, lobby]))
        if self.variant % 2:
            self.join(tests[0], tests[1], 2)
            for k in tests:
                self.join(k, diag)
            m.add(r[tests[0]].y == r[diag].y)
            m.add(r[tests[1]].top == r[diag].top)
            m.add(r[tests[0]].x == r[tests[1]].x)
        else:
            self.join(tests[0], tests[1])
            for k in tests:
                self.join(k, diag, 2)
            m.add(r[tests[0]].x == r[diag].x)
            m.add(r[tests[1]].right == r[diag].right)
        self.zones.append(("testing", tests))
        for k in (nurse, clean):
            self.join(b, k)
        self.join(clean, nurse, 2)
        m.add(r[nurse].right == r[clean].right)
        m.add(r[nurse].top == r[b].top)
        self.zones.append(("staff", [clean, nurse]))

    def build(self):
        if len(self.packs) == 1:
            if self.variant < 4:
                self.single_arrival()
            else:
                self.end_hall()
        else:
            self.separate_entries()
        for a, b in self.graph.edges:
            if frozenset((a, b)) not in self.fixed:
                self.model.add_exactly_one(contact_options(self.model, self.r[a], self.r[b], 3, a+b))
        self.cost.append(3*bounding_perimeter(self.model, list(self.r.values()), self.w, self.h, "all"))
        self.model.minimize(sum(self.cost))

    def solve(self, seconds):
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = seconds
        solver.parameters.random_seed = self.config.seed
        solver.parameters.num_search_workers = self.config.workers
        status = solver.solve(self.model)
        details = dict(variant=self.variant, status=solver.status_name(status).lower(),
                       wall_s=solver.wall_time, limit_s=seconds, bound=solver.best_objective_bound,
                       projection=self.reasons, branches=solver.num_branches)
        if status not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            return None, details
        x, y = self.origin
        shapes = {k: box(x + 500*solver.value(p.x), y + 500*solver.value(p.y),
                         x + 500*solver.value(p.right), y + 500*solver.value(p.top))
                  for k, p in self.r.items()}
        layout, missing = assemble_layout(self.inp, self.info, self.graph, shapes, self.entries, 1200)
        union = union_all(list(shapes.values()))
        details.update(objective=solver.objective_value, unplaced_openings=missing,
                       entries={k: SITE_SIDES[v] for k, v in self.entries.items()},
                       interior_rings=len(union.interiors),
                       zones=[dict(name=n, members=keys, bounds_mm=union_all([shapes[k] for k in keys]).bounds)
                              for n, keys in self.zones])
        return layout, details


def partition(inp, method, config, fold=False, refine=None):
    deadline = perf_counter() + config.seconds
    attempts, layouts = [], []
    count = 6 if len(interfaces(inp)[-1]) == 1 else 4
    for variant in range(count):
        problem = Cut(inp, config, method == "C", variant, fold)
        problem.build()
        if refine is not None:
            refine(problem)
        left = deadline - perf_counter()
        if left < .05:
            break
        layout, trace = problem.solve(min(left, config.seconds/count))
        if layout:
            trace["layout"] = layout
            if not (trace["unplaced_openings"] or trace["interior_rings"]):
                layouts.append((trace["objective"], variant, layout))
        attempts.append(trace)
    if not layouts:
        status = "restricted_infeasible" if len(attempts) == count and all(
            t["status"] == "infeasible" for t in attempts) else "no_candidate"
        return None, dict(status=status, attempts=attempts)
    _, chosen, layout = min(layouts)
    return layout, dict(status="feasible", selected=chosen, attempts=attempts)
