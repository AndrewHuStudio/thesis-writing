"""Independent necessary bound. Count real contacting material, not box widths."""
from math import ceil
from axis import load, save, rotations
from baseline import inputs


def connected_run(cells, contact, face):
    """Maximal continuous occupied interval, at least 1 dm deep, along this wall."""
    j = 1-face%2
    room = cells[contact]
    lo,hi = room[j],room[j+2]
    others = [r for r in cells.values() if r[face]==room[face]]
    changed = True
    while changed:
        past = lo,hi
        for r in others:
            if r[j] <= hi and r[j+2] >= lo:
                lo = min(lo,r[j])
                hi = max(hi,r[j+2])
        changed = (lo,hi) != past
    # When a single end overhangs, the opposite tail is still occupied.
    return hi-lo,min(room[j]-lo,hi-room[j+2])


def proof(d, part):
    root = "staff_node"
    sizes = d["sizes"][root]
    cap = round(sizes["cap"]*100)
    minimum = ceil(10*sizes["short"]-1e-7)
    ratio = round(100*sizes["aspect"])
    shapes = [(x+2,y+2) for x in range(minimum,cap//minimum+1)
              for y in range(x,min(cap//x,ratio*x//100)+1)]
    maximum = max(2*(x+y) for x,y in shapes)
    links = [e for e in d["graph"]["relations"] if root in (e["a"],e["b"])
             and e["level"]=="must" and e["type"]=="door"]
    assert len(links) == len({e["b"] for e in links}) and all(e["a"]==root for e in links)
    edges = {e["b"]:e for e in links}
    demand = {k:2*(ceil(ceil(e.get("width",1.1)*10)/2)+3) for k,e in edges.items()}
    # Up to one continuing strip per corner. Two groups overhanging the same
    # corner from perpendicular faces overlap in the adjacent 1 dm square.
    # Overhang from the same face shares the last dm of that face. Thus at
    # most four strips can pay just the mandatory contact length.
    result = {}
    compat = part["port_compatibility"]
    for area in part["local"]:
        w = area["witness"]
        if w.get("mode") != "joint" or not area["offer"]:
            continue
        h,code = w["topology"],area["region"]
        room = h["work"]
        # Do not charge a second relation already contained within this strip.
        assert edges.keys() & area["offer"]["result"]["plan"]["boxes"].keys() == {room}
        ports = compat["joint_slots"][code]
        good = [r for r in w["candidates"] if r["result"]["accepted"]]
        assert len(ports)==len(good) and h["staff"]==root
        lengths, tails = {}, {}
        for idx, q in enumerate(good):
            members = area["offer"]["result"]["plan"]["boxes"].keys()
            boxes = {k:q["cp"]["boxes"][k] for k in members}
            product = dict(ports=ports[idx],result=dict(plan=dict(boxes=boxes)))
            for j,(cells,faces) in enumerate(rotations(product)):
                pose = 8*idx+j
                if pose in compat["domains"][code]:
                    lengths[pose], tails[pose] = connected_run(cells,room,faces[edges[room]["id"]])
        assert lengths and len(lengths)==len(compat["domains"][code])
        result[room] = dict(region=code,edge=edges[room]["id"],lengths_dm=lengths,tail_min_dm=min(tails.values()),
                            minimum=min(lengths.values()),overhang_credit=min(lengths.values())-demand[room])
    charges = sorted((v["overhang_credit"] for v in result.values()),reverse=True)
    assert min(charges)>=0
    lower = sum(demand.values()) + sum(charges[4:])
    # A strip wholly inside the host side pays its entire span; one overhang
    # still pays through the shorter tail. Two overhangs consume two corners.
    best = {0:sum(demand[k] for k in demand if k not in result)}
    for k,v in result.items():
        options = [v["minimum"],demand[k]+v["tail_min_dm"],demand[k]]
        costs = {}
        for count,used in best.items():
            for ends,charge in enumerate(options):
                if count+ends<=4:
                    costs[count+ends] = min(costs.get(count+ends,10**9),used+charge)
        best = costs
    assert min(best.values()) >= lower
    return dict(host=root, details=result, other_contacts_dm={k:v for k,v in demand.items() if k not in result},
                receiver_spec=sizes, check="Integer dimensions, no short-side reserve, no exterior entry charged.",
                all_17_minimum_dm=demand, max_perimeter_dm=maximum,
                extreme_axes_dm=[z for z in shapes if 2*sum(z)==maximum],
                lower_bound_dm=lower,deficit_dm=max(0,lower-maximum),
                with_tails_dm=min(best.values()),corner_costs=best,tail_deficit_dm=max(0,min(best.values())-maximum),
                scope="These poses only. A zero deficit proves nothing about geometric feasibility.")


if __name__=="__main__":
    import sys
    d = inputs(193)[1]
    rows = {}
    for label in sys.argv[2:]:
        info = rows[label] = proof(d,load(label))
        print(label,info["lower_bound_dm"],info["max_perimeter_dm"],info["extreme_axes_dm"],
              info["deficit_dm"], flush=True)
    save("checkpoints/"+sys.argv[1]+".json",rows)
