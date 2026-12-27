"""Metric joint section model. Every interval belongs to an actual graph vertex."""
from collections import defaultdict
from math import ceil
import networkx as nx
from ortools.sat.python import cp_model as cp

from layout_engine.orthogonal import dimensions, contact, FACES
from layout_engine.coordination_graph import shared_wall
from layout_engine.floor_policy import axis_area, axis_limit
from layout_engine.floor_concept import compile_mass
from layout_engine.site import domain, anchors, approach_face
from layout_engine.traffic import OPENINGS
from layout_engine.partitioned_floor import region_contract
from network import expand
from joint import motif
from prior import penalty
from layout_engine.validation import fingerprint


def separation(g):
    """Test the cyclic-order hypothesis, independent of metric restrictions."""
    order = ["@main", "@side", "@out", "@in", "@staff"]
    graph = nx.Graph((e["a"], e["b"]) for e in g["relations"]
                     if e["level"] == "must" and e["type"] in OPENINGS | {"wall"})
    a = nx.shortest_path(nx.restricted_view(graph, ["staff_node"], []), "@main", "@in")
    b = nx.shortest_path(graph, "@staff", "@out")
    assert set(a).isdisjoint(b)
    base = nx.Graph()
    for chain in (a, b):
        nx.add_path(base, chain)
    nx.add_star(base, ["outside"] + order)
    nx.add_cycle(base, order)
    return dict(chains=[a, b], cyclic=order, planar=nx.check_planarity(base)[0])


class Domain:
    def __init__(self, d):
        self.m = cp.CpModel()
        self.source = d
        self.p, self.g = d["problem"], d["graph"]
        self.r, self.receivers, self.links = {}, {}, []
        self.gates = {}
        self.trunk = defaultdict(list)
        _, _, units = compile_mass(self.g, d["sizes"], d["concept"])
        self.contract = region_contract(self.g, units, merge_shared_receivers=False)
        self.groups = defaultdict(list)
        for reg in self.contract["regions"]:
            if len(reg["receivers"]) == 2:
                h = motif(self.g, d["sizes"], reg)
                if h:
                    self.groups[h["patient"]].append(h)
        assert sum(map(len, self.groups.values())) == 10

    def var(self, name, a, b):
        return self.m.new_int_var(a, b, name)

    def box(self, k, l, b, u, v):
        if k in self.r:
            raise ValueError(k)
        self.r[k] = [l, b, u, v]

    def rail(self, key, *bounds, to=None):
        self.box(key, *bounds)
        self.trunk[key]
        if to:
            self.links.append([key, to])

    def compile(self):
        for e in self.g['relations']:
            if e['a'] == 'staff_node' and e['type'] == 'door':
                self.trunk[self.receivers[e['b']]].append(e['id'])
        net = dict(root="staff_node", source=fingerprint(self.g), nodes=dict(self.trunk),
                   connections=self.links, schema="staff-network/1")
        assert nx.is_tree(nx.Graph(self.links))
        new = expand(self.source, net)
        assert self.r.keys() == new["graph"]["nodes"].keys(), self.r.keys() ^ new["graph"]["nodes"].keys()
        return new

    def constraints(self, new, *, wall):
        m, g, sizes = self.m, new["graph"], new["sizes"]
        xmin, ymin, xmax, ymax = [round(t*10) for t in domain(self.p).bounds]
        intervals = [[], []]
        total = []
        for k, rect in self.r.items():
            dims = []
            # Bind coordinates before products and variable-size intervals.
            ends = [self.var(k, lo+3, hi-3) for lo, hi in [(xmin,xmax),(ymin,ymax)]*2]
            if wall and k in self.hub:
                l,b,u,v = self.frame
                m.add(ends[0] >= l)
                m.add(ends[1] >= b)
                m.add(ends[2] <= u)
                m.add(ends[3] <= v)
            else:
                for q, v in zip(ends, rect):
                    m.add(q == v)
            # In the hard solve re-tile the entire service hub, including the
            # staff return. The explanatory section alone uses its sample seams.
            self.r[k] = ends
            spec = sizes[k]
            for i in range(2):
                length = self.var(k+"/length", 1, max(xmax, ymax))
                intervals[i].append(m.new_interval_var(ends[i], length, ends[i+2], k))
                dims.append(length)
            slack = dimensions(m, k, spec, *dims)
            margin = 100 if g["nodes"][k]["group"] in {"public","back"} else 8
            m.add(slack >= margin)
            total.append(axis_area(spec, slack, *dims))
        m.add_no_overlap_2d(*intervals)
        self.total = sum(total)
        m.add(self.total <= axis_limit(self.p))
        for e in g["relations"]:
            a, b, typ = e['a'], e['b'], e['type']
            if typ == "wall":
                if wall:
                    shared_wall(m, e, self.r)
            elif typ == "interface":
                i = approach_face(self.p, b[1:])
                j = 1-i%2
                assert FACES[i] == e["face"]
                margin = ceil(5*e["width"]) + (11 if e.get('primary') else 6)
                anchor = anchors(self.p)[b[1:]][j]*10
                delta = new["concept"]["pitch"]*10
                centre = self.var(b, ceil(anchor-delta), int(anchor+delta))
                self.gates[e["id"]] = (centre, i)
                m.add(centre >= self.r[a][j]+margin)
                m.add(centre <= self.r[a][j+2]-margin)
                intervals[j].append(m.new_fixed_size_interval_var(centre-margin, 2*margin, b))
                # The open approach is an obstacle for every occupied cell.
                front = self.r[a][i]
                lo, hi = (0, front) if i < 2 else (front, [xmax,ymax][i%2])
                intervals[i%2].append(m.new_interval_var(lo, hi-lo, hi, b))
            elif typ in OPENINGS:
                contact(m, e, self.r, {}, [xmax, ymax], {}, [], 1)
        # Keep each approach clear of the building, but do not disallow
        # outdoor approach crossings that the production contract permits.
        for j in range(5):
            m.add_no_overlap_2d(*[a[:-5]+[a[-5+j]] for a in intervals])
        # Training proxy only resolves comparisons of similar occupied areas.
        m.minimize(self.total + self.cost)

    def clinic(self, h, x, y, side, flip, left, right, rail, deep=False, transition=False):
        # Front penetrates the neighbour's projection. Branch lengths, rear
        # support depths and the two waiting limits share actual wall lines.
        w, a, f, rear, strip, leaf, corridor = self.section
        def add(k, l, b, r, t):
            if flip:
                l, r = w-r, w-l
            if side < 0:
                b, t = -t, -b
            self.box(k, x+l, y+b, x+r, y+t)
        if flip:
            left, right = w-right, w-left
        f = 82 if deep else 69
        q, cut = (101,55) if deep else (126,63)
        add(h['wait'], left+q, 0, right, f)
        add(h['aux'], left+37, 0, left+q, 34)
        k,j,triage = self.aux_rooms(h)
        add(k, left, 34, left+cut, 82 if transition else f)
        add(j, left+cut, 34, left+q, f)
        add(triage, left, 0, left+37, 34)
        for i, key in enumerate(h['branches']):
            low = a + i*strip
            add(key, low, f, low+strip, f+corridor)
            l, r = (0, a) if i == 0 else (w-a, w)
            for j, k in enumerate(h['leaves'][key]):
                add(k, l, f+j*leaf, r, f+(j+1)*leaf)
        work = h['work']
        wc, office, rest = sorted(h['leaves'][work], key=lambda k:self.source['sizes'][k]['area'])
        z = f+4*leaf
        add(work, a, f+corridor, w-a, z+rear)
        add(wc, 0, z, a, z+24)
        add(office, 0, z+24, a, z+rear)
        add(rest, w-a, z, w, z+rear)
        self.receivers[work] = rail

    def aux_rooms(self, h):
        return sorted(h['leaves'][h['aux']], key=lambda k:-self.source['sizes'][k]['area'])

    def compose(self):
        m, var = self.m, self.var
        x, y = var("west return", 80, 125), var("north face", 500, 581)
        a, strip = var("clinic depth", 53, 54), 34
        w = 2*(a+strip)
        f, rear = 82, 52
        self.section = (w, a, f, rear, strip, 32, 128)
        z, low = y+f+128+rear, y-43-f-128-rear
        centre = x+3*w+105
        spine = var("interchange width",30,38)
        other = centre+spine
        start = other+156
        west_end = x+var("west frontage",255,269)
        east_start = start+var("east overlap",84,125)
        east_end = east_start+var("east length",230,262)
        self.box("hall", west_end,y-43,east_start,y)
        notch = var("west head",50,85)
        self.frame = centre-105,y,centre,y+303
        self.hub = {"bridge","riser","s112:01","local0_public_0","local0_windowwork_0",
                    *(f"s{i}:01" for i in range(1,6))}
        self.scores = [round(1000*penalty([0],[k/10],[4.3],[1])) for k in range(50,86)]
        self.cost = var("training preference",min(self.scores),max(self.scores))
        m.add_element(notch-50,self.scores,self.cost)
        self.box("west", x+notch,y-43,west_end,y)
        self.rail("head",x,y-43,x+notch,y,to="turn_s")
        self.box("east", east_start,y-36,east_end,y)
        # Work path runs round the end of both patient branches. Links
        # meet on actual strips; only the graph's work doors are reassigned.
        south_joint, north_joint, east_joint = [var(k,45,65) for k in ("south seam","north seam","east seam")]
        self.rail("south", x-30,low-17,x+3*w-south_joint,low+13, to="turn_s")
        self.rail("south_mid",x+3*w-south_joint,low-30,x+3*w,low+13,to="south")
        self.rail("south_tail",x+3*w,low-30,x+3*w+a+18,low,to="south_mid")
        self.rail("turn_s", x-30,low+13,x,y, to="turn_n")
        self.rail("turn_n", x-30,y,x,z-13, to="north")
        self.rail("north", x-30,z-13,x+2*w-north_joint,z+17, to="step_n")
        self.rail("step_n",x+2*w-north_joint,z-13,x+2*w,z+30,to="north_tip")
        self.rail("north_tip", x+2*w,z,centre-75,y+303, to="riser")
        self.rail("riser", centre-105,y+194,centre-75,z, to="bridge")
        self.rail("bridge",centre-105,y+164,centre,y+194,to="central")
        self.rail("central", centre,y,other,y+257, to="elbow")
        self.rail("elbow",other,y+168,start,y+198,to="return_e")
        self.rail("return_e",start-30,y+198,start,z,to="north_e")
        self.rail("north_e",start-30,z,start+w,z+30,to="east_mid")
        self.rail("east_mid",start+w,z-13,start+w+east_joint,z+30,to="east_tip")
        self.rail("east_tip",start+w+east_joint,z-13,start+2*w+a+18,z+17)
        self.rail("staff_node",x-30,z+17,x,z+var("staff access",91,195),to="north")

        self.receivers.update(hall="central", dirty_node="north_e", supply_node="central")
        self.receivers["s112:01"] = "riser"
        self.box("s112:01",centre-75,y+239,centre-30,y+303)
        self.box("s12:01",x+4*w+92,y-43-64,x+4*w+92+66,y-43)
        W, H, E = (self.groups[k] for k in ("west","hall","east"))
        for side, row, rails in [
                (-1, W[:2]+H[:2], ["south"]*3+["south_tail"]),
                (1, W[2:]+H[2:], ["north","north","north_tip"])]:
            prev = 0
            for i, (h, rail) in enumerate(zip(row, rails)):
                shift = 38 if i==len(row)-1 else 63
                self.clinic(h,x+i*w,y if side>0 else y-43,side,True,prev,w+shift,rail,i==len(row)-1,i==len(row)-2)
                prev = shift
        prev = -38
        for i, h in enumerate(E):
            shift = [-63,var("inner overlap",-24,0),63][i]
            self.clinic(h,start+i*w,y,1,i==2,prev,w+shift,["north_e","east_tip","east_tip"][i],i==0,i==1)
            prev = shift
        self.services(centre, other, y, z)

    def services(self, c, r, y, z):
        # The returns of the waiting areas share wall lines with the counters.
        for key, (l,b,u,v) in zip(["local0_public_0","s1:01","s5:01","local0_windowwork_0",
                                   "s2:01","s4:01","s3:01"], [
                (33,0,67,108),(0,0,33,58),(0,58,33,132),(0,132,33,164),
                (33,108,67,164),(67,82,105,164),(0,194,75,239)]):
            self.box(key,c-u,y+b,c-l,y+v)
        self.receivers['local0_windowwork_0'] = 'central'
        for i, section in enumerate([
                [(0,0,34,57),(0,57,34,110),(34,0,84,39),(34,39,84,88),(0,110,34,141)],
                [(84,0,118,106),(84,106,118,168),(118,82,156,168),(34,88,84,141),(0,141,84,168)]]):
            names = [f"local{12+i}_public_0", *[f"zone{i+1}_{t}:01" for t in
                     ["pharmacy_counter","registration","vertical_core"]],f"local{12+i}_windowwork_0"]
            for k,(l,b,u,v) in zip(names,section):
                self.box(k,r+l,y+b,r+u,y+v)
            self.receivers[names[-1]] = "central"
        step = self.var("stores", 52, 56)
        self.box("supply_node",c-30,y+239,c,y+303+5*step)
        source = self.source["sizes"]
        stores = sorted(k for k in source if k.endswith("_logistics"))
        for i, k in enumerate(stores):
            b = (y+303 if i<5 else y+257)+(i%5)*step
            keys = [e['b'] for e in self.g['relations'] if e['a']==k]
            for q, l, u, low, high in [(k,0,28,0,step),(keys[0],28,76,0,27),(keys[1],28,76,27,step)]:
                if i < 5:
                    self.box(q,c-30-u,b+low,c-30-l,b+high)
                else:
                    self.box(q,c+l,b+low,c+u,b+high)
        # Branches of clean storage turn on reaching their two destinations.
        self.box("dirty_node",r+126,z+30,r+126+240,z+58)
        for i,k in enumerate(e["b"] for e in self.g["relations"] if e["a"]=="dirty_node" and e["type"]=="door"):
            l = r+126+i*24
            self.box(k,l,z+58,l+24,z+106)

    def solve(self, seed, budget, *, wall=True):
        self.compose()
        d = self.compile()
        self.constraints(d, wall=wall)
        s = cp.CpSolver()
        s.parameters.random_seed = seed
        s.parameters.num_search_workers = 1
        s.parameters.max_deterministic_time = budget
        status = s.solve(self.m)
        if status == cp.MODEL_INVALID:
            raise ValueError(self.m.validate())
        result = dict(status=s.status_name(status), budget=budget, seed=seed,
                      deterministic=s.response_proto.deterministic_time, wall=wall, area=True)
        if status in (cp.OPTIMAL,cp.FEASIBLE):
            result.update(boxes={k:[s.value(v)/10 for v in q] for k,q in self.r.items()},
                          gates={k:[s.value(v)/10,i] for k,(v,i) in self.gates.items()},
                          training_score=s.value(self.cost)/1000, axis=s.value(self.total)/100, gate_anchor_tolerance=d["concept"]["pitch"])
        return d, result
