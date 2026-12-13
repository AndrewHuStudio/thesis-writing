"""02E. Offline orthogonal circulation with exact budgets on complete spaces."""
from collections import defaultdict
from math import ceil, floor

from ortools.sat.python import cp_model
from shapely import box, union_all

from experiments.layout02d_partition import Cut, interfaces
from tools.layout_embedding import (approach, assemble_layout, bounding_perimeter,
                                    create_room, mask_cells, room_sizes)


def merge_parts(parts):
    """Millimetres. Every elbow has at least 2 m across the joint."""
    joined = union_all(parts)
    if joined.geom_type != "Polygon" or joined.interiors or joined.area != sum(p.area for p in parts):
        raise ValueError("Invalid circulation union")
    if len(parts) == 2 and (parts[0].boundary & parts[1].boundary).length < 2000:
        raise ValueError("Narrow elbow")
    return joined.simplify(0)


def budget_limits(target, degree):
    nominal = target if target is not None else max(12, 4.5*degree)
    return ceil(.66*nominal*4)/4, floor(1.75*nominal*4)/4


class Network(Cut):
    """Use inherited order/contact constraints but allow multiple rectangles per distributor."""
    def __init__(self, inp, config, bend, variant, usage, price):
        self.inp, self.config, self.variant = inp, config, variant
        self.bend, self.usage, self.price = bend, usage, price
        self.adaptive = True
        self.graph, self.info, self.types, self.rear, self.front, self.packs = interfaces(inp)
        self.small = len(self.packs) == 1
        self.amount = {v["id"]: v["unit_net_m2"]["value"] for v in inp["design_brief"]["rooms"]}
        self.origin, self.w, self.h, blocked, _ = mask_cells(inp["site"], 500)
        if blocked or config.grid_mm != 500 or config.area_tolerance is not None:
            raise ValueError("02E uses the archived rectangular site and default domain")
        self.model = m = cp_model.CpModel()
        self.r, self.domain, self.zones, self.reasons, self.fixed = {}, {}, [], [], set()
        self.entries, self.cost, self.cells, self.loss, self.parts = {}, [], {}, {}, defaultdict(list)
        self.extra = {self.rear} if bend else set()
        if not self.small:
            self.public, = [k for k in self.packs if self.types[k] == "corridor"]
            self.diag, = set(self.packs) - {self.public, self.front}
            if bend:
                self.extra.add(self.public)
        xi, yi = [], []
        for k, info in sorted(self.info.items()):
            target, kind = self.amount.get(info["room_id"]), self.types[k]
            degree = self.graph.degree[k]
            sizes = room_sizes(target, kind, degree, 500, self.w, self.h)
            self.domain[k] = sizes
            if k in self.extra:
                low, high = budget_limits(target, degree)
                # Both arms have positive 2 m or wider cross sections. Joint area counted once.
                sizes = [(x, y, 0) for x in range(4, self.w+1) for y in range(4, self.h+1)
                         if x*y <= 4*high-16 and max(x,y) <= 18*min(x,y)]
            amounts = []
            for label in ([k, k+"#turn"] if k in self.extra else [k]):
                room = self.r[label] = create_room(m, label, sizes, self.w, self.h)
                self.parts[k].append(label)
                xi.append(m.new_interval_var(room.x, room.width, room.right, label+"_x"))
                yi.append(m.new_interval_var(room.y, room.height, room.top, label+"_y"))
                cells = m.new_int_var(1, self.w*self.h, "cells")
                m.add_allowed_assignments([room.width, room.height, cells], [(x,y,x*y) for x,y,_ in sizes])
                amounts.append(cells)
            self.cells[k] = sum(amounts)
            if k in self.extra:
                m.add_linear_constraint(self.cells[k], round(low*4), round(high*4))
            if target is not None:
                loss = self.loss[k] = m.new_int_var(0, 500, "absolute_error")
                m.add_abs_equality(loss, self.cells[k]-round(target*4))
                self.cost.append(loss*(16 if price else 2))
            if kind == "corridor":
                self.cost.append(self.cells[k]*(1 if price else 0))
            if usage and kind == "consultation":
                m.add(room.width >= 6)
                m.add(room.height >= 11)
            if kind in {"consultation", "examination", "treatment"}:
                self.excess(5*room.width - 9*room.height, 2)
                self.excess(5*room.height - 9*room.width, 2)
        m.add_no_overlap_2d(xi, yi)
        for anchor in inp["site"]["entrance_anchors"]:
            k = anchor["id"]
            side, distance, apron = approach(m, self.r[k], anchor["point"], inp["site"], self.origin,
                                              self.w, self.h, config, k)
            self.entries[k] = side
            self.cost.append(2*distance)
            if apron:
                m.add_no_overlap_2d([*xi, apron[0]], [*yi, apron[1]])
            # Limit travel into the plot without changing the exterior anchors.
            self.cost.append(3*(self.r[k].x if side == 0 else self.w-self.r[k].right))

    def one(self, kind):
        key, = [k for k in self.info if self.types[k] == kind]
        return key

    def clinical(self):
        f, b, m, r = self.front, self.rear, self.model, self.r
        keys = sorted(self.packs[f], key=lambda k: (self.types[k], k))
        if self.variant % 2:
            keys.insert(0, keys.pop())
        self.divide(f, keys)
        if self.usage:
            for k in keys:
                if self.types[k] != "consultation":
                    continue
                low = m.new_bool_var("same_end")
                for side in (f, b):
                    m.add(r[side].x <= r[k].x).only_enforce_if(low)
                    m.add(r[side].right >= r[k].right).only_enforce_if(low.Not())
        return keys

    def clinic17(self):
        m, r, b, f = self.model, self.r, self.rear, self.front
        row = self.clinical()
        bridge, = (set(self.graph[f]) & set(self.graph[b])) - set(row)
        entry, desk = self.one("entrance"), self.one("registration")
        nurse, clean = self.one("nurse_station"), self.one("storage")
        wc = self.one("toilet")
        lobby, = [k for k in self.graph[bridge] if self.types[k] == "hall"]
        diag, = [k for k in self.graph[f] if self.types[k] == "hall" and k != lobby]
        t1, t2 = sorted(set(self.graph[diag]) - {f})
        self.join(entry, desk, 2)
        for k in (entry, desk):
            self.join(k, bridge)
        for hub in (f,b):
            self.join(bridge, hub)
        m.add(r[entry].x == r[desk].x)
        m.add(r[bridge].top == r[b].top)
        m.add(r[bridge].y == r[f].y)
        m.add(r[bridge].right == r[row[0]].x)
        m.add(r[entry].y == r[bridge].y)
        self.align(r[desk].top, r[bridge].top, 8)
        self.join(lobby, bridge, 2)
        self.ribbon([lobby,wc,diag], "waiting", equal=False)
        for k in (lobby,wc,diag):
            self.join(k, f, 2)
        for k in (wc,diag):
            self.align(r[k].y, r[lobby].y)
        self.align(r[lobby].x, r[entry].x)
        if not self.variant % 2:
            self.join(t1, t2, 2)
            for k in (t1,t2):
                self.join(diag, k)
            m.add(r[t1].right == r[t2].right)
            m.add(r[t2].top == r[diag].top)
            self.align(r[t1].y, r[diag].y, 6)
            self.align(r[t1].right, r[f].right, 12)
        else:
            self.ribbon([t1,t2],"tests")
            for k in (t1,t2):
                self.join(k,diag,2)
            m.add(r[t1].x == r[diag].x)
            m.add(r[t2].right == r[diag].right)
            self.align(r[diag].right, r[f].right, 10)
        if self.bend:
            leg = b+"#turn"
            self.join(leg, b, 2, 4)
            self.join(row[-1], leg)
            m.add(r[leg].width == 4)
            m.add(r[b].right == r[leg].right)
            m.add(r[leg].y == r[row[-1]].y)
            self.join(clean, nurse, 2)
            for k in (nurse, clean):
                self.join(leg,k)
            m.add(r[nurse].right == r[clean].right)
            self.align(r[nurse].top,r[b].top,8)
            self.align(r[clean].y,r[f].y,8)
            self.align(r[f].right,r[leg].right,8)
        else:
            self.ribbon([nurse,clean],"support")
            for k in (nurse,clean):
                self.join(b,k,2)
            m.add(r[nurse].x == r[b].x)
            self.align(r[b].right, r[row[-1]].right, 10)
            self.align(r[f].right, r[row[-1]].right, 10)
        self.align(r[f].height, 4, 6)
        self.align(r[b].height, 4, 6)

    def hospital21(self):
        r, m, b, f, p, d = self.r, self.model, self.rear, self.front, self.public, self.diag
        entry = next(k for k in self.entries if p in self.graph[k])
        staff = next(k for k in self.entries if b in self.graph[k])
        out, = set(self.entries)-{staff,entry}
        buffer, clean, nurse = self.one("waste_handling"), self.one("storage"), self.one("nurse_station")
        wc = self.one("toilet")
        waste, = self.graph[out]
        row = self.clinical()
        counters = sorted(self.packs[p], key=lambda k: self.types[k])
        diagnostic = sorted(self.packs[d], key=lambda k: self.types[k])
        self.divide(p, counters)
        self.join(counters[-1], row[0])
        self.join(p, f)
        flush_front = m.new_bool_var("even_clinical_front")
        m.add(r[p].right == r[row[0]].x).only_enforce_if(flush_front)
        m.add(r[counters[-1]].y == r[row[0]].y).only_enforce_if(flush_front.Not())
        self.align(r[p].y, r[f].y, 5)
        self.align(r[f].right, r[row[-1]].right, 5)
        self.join(wc, p, 2)
        if self.bend:
            work, public = b+"#turn", p+"#turn"
            self.join(b, work, 2, 4)
            m.add(r[work].width == 4)
            m.add(r[work].x == r[b].x)
            self.join(p,public,2,4)
            m.add(r[p].x == r[public].x)
            self.join(public,counters[0])
            m.add(r[public].top == r[b].y)
            lab, image = diagnostic
            self.join(image, lab, 2)
            self.join(image,b)
            self.join(lab,work)
            m.add(r[image].y == r[b].y)
            m.add(r[lab].top == r[work].top)
            # Lower diagnostic room must also meet the vertical work face.
            self.join(image,work)
            for k in (image, lab):
                self.join(d,k)
            m.add(r[d].top == r[lab].top)
            self.join(d,public)
            self.join(entry, d, 2)
            self.join(entry, public)
            self.align(r[entry].x, r[d].x, 6)
            self.align(r[wc].x, r[public].x, 6)
            self.join(work,staff,2)
            self.align(r[staff].right,r[work].right,5)
            self.join(work,clean)
        else:
            self.divide(d, diagnostic)
            self.join(d,p)
            self.join(diagnostic[-1], counters[0])
            m.add(r[d].x == 0)
            m.add(r[diagnostic[0]].x == 0)
            flush = m.new_bool_var("even_front")
            m.add(r[d].right == r[counters[0]].x).only_enforce_if(flush)
            m.add(r[diagnostic[-1]].y == r[counters[0]].y).only_enforce_if(flush.Not())
            self.join(entry,d,2)
            self.join(entry,p)
            self.align(r[entry].y,r[p].y,6)
            self.align(r[wc].right,r[p].right,5)
            self.join(b,staff,2)
        self.ribbon([clean,nurse],"support",equal=False)
        for k in (clean,nurse):
            self.join(b,k,2)
        self.align(r[clean].top,r[nurse].top,4)
        if not self.bend:
            self.join(staff,clean)
        self.ribbon([b,buffer,waste,out],"service",equal=False)
        for k in (buffer,waste,out):
            m.add(r[k].y == r[b].y)
            self.align(r[k].top, r[b].top, 5)
        m.add(r[waste].width >= r[waste].height)
        self.align(r[b].right, r[row[-1]].right, 2)

    def build(self):
        if self.small:
            self.clinic17()
        else:
            self.hospital21()
        contacts = {frozenset(k.split("#")[0] for k in pair) for pair in self.fixed}
        missing = [edge for edge in self.graph.edges if frozenset(edge) not in contacts]
        if missing:
            raise ValueError(missing)
        self.cost.append(3*bounding_perimeter(self.model, list(self.r.values()), self.w, self.h, "whole"))
        self.model.minimize(sum(self.cost))

    def run(self, seconds):
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = seconds
        solver.parameters.num_search_workers = self.config.workers
        solver.parameters.random_seed = self.config.seed
        status = solver.solve(self.model)
        info = dict(status=solver.status_name(status).lower(), seconds=solver.wall_time, limit=seconds,
                    bound=solver.best_objective_bound, variant=self.variant, bend=self.bend,
                    usage=self.usage, price=self.price)
        if status not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            return None, info
        x, y = self.origin
        raw = {k: box(x+500*solver.value(v.x), y+500*solver.value(v.y),
                      x+500*solver.value(v.right), y+500*solver.value(v.top)) for k,v in self.r.items()}
        shapes = {k: merge_parts([raw[name] for name in labels]) for k,labels in self.parts.items()}
        assert all(abs(g.area - 250000*solver.value(self.cells[k])) < 1 for k,g in shapes.items())
        layout, missing = assemble_layout(self.inp,self.info,self.graph,shapes,self.entries,1200)
        info.update(unplaced=missing, objective=solver.objective_value,
                    holes=len(union_all(list(shapes.values())).interiors),
                    parts_mm={k:[raw[n].bounds for n in self.parts[k]] for k in self.extra},
                    absolute_error=sum(solver.value(e) for e in self.loss.values())/4)
        return layout, info
