"""Sufficient, limited room witnesses. Coordinates in m. Never a code review."""
from collections import Counter
from copy import deepcopy
from itertools import combinations
from math import dist

from shapely import LineString, box, union_all

from experiments.layout02d_use import waiting_test
from experiments.layout02e_use import fit_rooms
from experiments.layout_evidence import shape

# Reference footprint (short/long), minimum test opening, activity or equipment block.
PROBES = {
    "nurse_station": (3,3.5,.92,2.4,1.6), "sample": (2.8,3.3,1.2,2.1,1.9),
    "ultrasound": (2.8,5.05,1.4,2.7,2.5), "laboratory": (3.65,6.9,1.2,3.5,1.95),
    "pharmacy_counter": (2.15,4.2,.92,3.4,1.8), "toilet": (1.8,3.0,1.2,1.8,1.5),
    "sterile_supply": (2.8,3,.92,2.1,1.6), "waste_handling": (2.4,4.2,.92,2.1,1.6),
    "building_services": (2.1,2.85,.92,1.8,1.4), "medication_preparation": (2.8,3,.92,2,1.5),
    "storage": (2.8,3,.92,2.1,1.6),
}


def category(row):
    if row["type"]=="examination" and "采样" in row["name"]:
        return "sample"
    if row["type"]=="imaging" and "超声" in row["name"]:
        return "ultrasound"
    return row["type"]


def frame(poly, door, flip):
    """Map a local horizontal entry edge onto one of four actual room faces."""
    x,y,a,b = poly.bounds
    (u,v),(s,t) = door["segment"]
    if u==s:
        w,d = b-y,a-x
        def xy(i,j):
            return [round(x+j if u==x else a-j,3), round(b-i if flip else y+i,3)]
    else:
        w,d = a-x,b-y
        def xy(i,j):
            return [round(a-i if flip else x+i,3), round(y+j if v==y else b-j,3)]
    return round(w,3),round(d,3),xy


def clinical(poly, doors, kind, move):
    treatment = kind=="treatment"
    if not poly.equals(poly.envelope) or len(doors)!=(2 if treatment else 1):
        return None
    for flip in (False,True):
        w,d,xy = frame(poly,doors[0],flip)
        if treatment:
            if w<6.15 or d<3.5:
                continue
            # 1.4 m clear internal link between adjacent doors, worktop and operator on far side.
            zones = dict(link=(0,0,1.6,d), bed_zone=(1.6,.1,4.7,2.7),
                         counter=(5.55,.1,6.15,2.7), activity=(4.7,.1,5.55,2.7))
            items = dict(couch=(2.8,1.05,4.7,1.75))
            segments = [[xy(.2,0),xy(1.6,0)], [xy(0,.2),xy(0,1.6)]]
        else:
            if w<3.35 or d<4.2:
                continue
            zones = dict(lane=(1.6,0,2.8,d-1.85), bed_zone=(0,d-2.8,1.6,d),
                         desk_zone=(1.6,d-1.85,3.25,d), basin=(0,.15,.5,.75),
                         washing=(.5,.05,1.6,.9))
            items = dict(couch=(0,d-1.9,.7,d), desk=(1.6,d-1.25,2.85,d-.65),
                         patient=(1.9,d-1.80,2.4,d-1.30), doctor=(2,d-.6,2.5,d-.1))
            segments = [[xy(1.6,0),xy(2.8,0)]]
        if not all(poly.boundary.buffer(1e-6).covers(LineString(seg)) for seg in segments):
            continue
        if treatment:
            edge = LineString([xy(0,0),xy(0,d)])
            if not edge.covers(LineString(doors[1]["segment"])):
                continue
        if not move and any(not LineString(r["segment"]).equals(LineString(s))
                            for r,s in zip(doors,segments)):
            continue
        def placed(data):
            return {k:box(*xy(i,j),*xy(u,v)).bounds for k,(i,j,u,v) in data.items()}
        result = dict(zones=placed(zones), items=placed(items),
                      openings={r["id"]:seg for r,seg in zip(doors,segments)})
        pieces = [box(*rect) for rect in result["zones"].values()]
        assert all(poly.buffer(1e-7).covers(a) for a in pieces)
        assert not any((a & b).area>1e-7 for a,b in combinations(pieces,2))
        return result
    return None


def connections(layout, k, types):
    def order(door):
        return not any(types.get(x)=="corridor" for x in [door["from_id"],door["to_id"]])
    return sorted([r for r in layout["openings"] if k in (r["from_id"],r["to_id"])], key=order)


def adjust(layout, info):
    """Candidate operation only. Re-read the new openings independently during scoring."""
    new = deepcopy(layout)
    types = {i:category(v) for i,v in info.items()}
    rooms = {r["id"]:shape(r) for r in new["spaces"]}
    changes = {}
    for k,kind in types.items():
        if kind not in ("treatment","consultation","ultrasound"):
            continue
        doors = connections(new,k,types)
        trial = clinical(rooms[k],doors,kind,True) if kind!="ultrasound" else None
        for door in doors:
            if kind=="ultrasound":
                if len(doors)!=1:
                    continue
                w,_,xy = frame(rooms[k],door,False)
                start = (round(w*1000)-1400)//2/1000
                segment = [xy(start,0),xy(start+1.4,0)]
            elif trial:
                segment = trial["openings"][door["id"]]
            else:
                continue
            other = next(v for v in [door["from_id"],door["to_id"]] if v!=k)
            if not rooms[other].boundary.covers(LineString(segment)):
                raise ValueError("proposed door leaves the shared face")
            if not LineString(door["segment"]).equals(LineString(segment)):
                changes[door["id"]] = [door["segment"],segment]
                door["segment"] = segment
    return new, changes


def probe(poly, doors, kind):
    """Lower-depth check. No claim of a full clinical layout."""
    if not doors or not poly.equals(poly.envelope):
        return None
    small,large,opening,w,h = PROBES[kind]
    x,y,u,v = poly.bounds
    if (min(u-x,v-y)<small-1e-6 or max(u-x,v-y)<large-1e-6 or
            min(dist(*r["segment"]) for r in doors)<opening-1e-6):
        return None
    keep = union_all([LineString(r["segment"]).buffer(1.2,cap_style="flat") & poly for r in doors])
    for a,b in ((w,h),(h,w)):
        for i,j in ((x,y),(x,v-b),(u-a,y),(u-a,v-b)):
            test = box(i,j,i+a,j+b)
            if not poly.buffer(1e-7).covers(test) or (keep & test).area>1e-7:
                continue
            rec = dict(block=test.bounds, approach_m2=keep.area)
            if kind=="toilet":
                available = (poly-test).buffer(-.75+1e-6)
                if available.is_empty:
                    continue
                rec["turn_center"] = list(available.representative_point().coords[0])
            return rec
    return None


def evaluate(layout,audit):
    info = {r["id"]:r for r in audit["spaces"]}
    kinds = {k:category(r) for k,r in info.items()}
    result, counts, passed, seats = {}, Counter(), Counter(), 0
    for r in layout["spaces"]:
        k,poly = r["id"],shape(r)
        kind = kinds[k]
        doors = connections(layout,k,kinds)
        witness = None
        if kind=="hall":
            level = "seat"
            test = waiting_test(k,poly,audit)
            if test["seats"]:
                seats += len(test["seats"])
                witness = test
        elif kind=="consultation" and len(doors)==2:
            level = "02E"
            _, fits = fit_rooms(layout,{k:kind},False)
            witness = fits[k]
        elif kind in ("consultation","treatment"):
            level = "joint"
            witness = clinical(poly,doors,kind,False)
        elif kind in PROBES:
            level = "block"
            witness = probe(poly,doors,kind)
        else:
            level = "unverified"
        result[k] = dict(kind=kind, level=level, witness=witness,
                         doors=[r["id"] for r in doors], dims=poly.bounds)
        if level!="unverified":
            counts[kind] += 1
            passed[kind] += int(bool(witness))
    return dict(rooms=result, tested=dict(counts), passed=dict(passed), seats=seats,
                failures=[i for i,v in result.items() if v["level"]!="unverified" and not v["witness"]],
                unknown=[i for i,v in result.items() if v["level"]=="unverified"])
