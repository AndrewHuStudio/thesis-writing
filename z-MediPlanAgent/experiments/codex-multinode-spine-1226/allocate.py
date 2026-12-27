"""Reserve measured landing demand before the exact all-room coordination."""
from contacts import *
from ledger import span, strip, allocation
from layout_engine.floor_policy import occupied
from layout_engine.regional_portfolio import dm
from collections import defaultdict


def necessary(d, groups, pool=None):
    net, g, s = d["staff_network"],d["graph"],d["sizes"]
    backbone = set(net["skeleton"]) | set(net["nodes"])
    visible = {k:j for j,v in groups.items() for k in v["region"]["members"]}
    terms = {k:{} for k in sorted(backbone)}
    for e in g["relations"]:
        if e["type"] not in OPENINGS|{"wall"} or e["level"] != "must":
            continue
        for a,b in ((e["a"],e["b"]),(e["b"],e["a"])):
            if a not in backbone:
                continue
            cost = span(e)
            if b in visible:
                rows = groups[visible[b]]["rows"]
                shapes = [next(rotations(row)) for row in rows]
                profiles = [strip(cells,b,faces[e["id"]]) for cells,faces in shapes]
                charges = [min(z["size_dm"] for z in profiles),
                           cost+min(min(z["tails_dm"]) for z in profiles),cost]
            elif b in s:
                charges = [max(cost,ceil(10*s[b]["short"]-1e-7)+2),cost]
            else:
                charges = [cost]
            if b not in terms[a] or charges[-1] > terms[a][b]["charges_dm"][-1]:
                terms[a][b] = dict(id=e["id"],charges_dm=charges)
    bounds = {k:allocation(items)["lower_dm"] for k,items in terms.items()}
    minimum = sum(min(occupied(next(rotations(row))[0]) for row in v["rows"]) for v in groups.values())
    minimum += sum(member_floor(z) for k,z in s.items() if k not in backbone and k not in visible)
    # The macro pool may also contain independent, rigid ancillary units.
    # The same members must not be budgeted twice.
    extra = 0
    for key,rows in (pool or {}).items():
        if key in groups:
            continue
        forms = [r for r in rows if r["result"]["status"]=="verified"]
        if not forms:
            continue
        ids = set(forms[0]["result"]["plan"]["boxes"])
        if ids & (backbone | set(visible)):
            raise ValueError("duplicated macro members")
        amount = min(occupied(next(rotations(row))[0]) for row in forms)
        extra += max(0,amount - sum(member_floor(s[k]) for k in ids))
    allowance = axis_limit(d["problem"])-minimum-extra

    return guard_for(bounds,allowance), dict(bounds_dm=bounds,terms=terms,already_rigid_dm2=extra,available_axis_dm2=allowance)


def guard_for(bounds,allowance):
    def apply(m,r):
        # A necessary screen only. All real CP corner, wall and entry
        # conflicts are still enforced at actual occupied-cell level.
        axes = []
        for k,limit in bounds.items():
            if k not in r:
                continue
            x,y,u,v = r[k]
            m.add(2*(u-x+v-y)>=limit)
            axis = m.new_int_var(0,allowance,"occupied/"+k)
            m.add_multiplication_equality(axis,[u-x,v-y])
            axes.append(axis)
        m.add(sum(axes)<=allowance)
    return apply


def ranked(d, groups):
    net = d["staff_network"]
    def rank(ids):
        sides = []
        for i in ids:
            h = groups[i]["h"]
            cells = groups[i]["rows"][0]["result"]["plan"]["boxes"]
            sides.append((cells[h["wait"]][1],cells[h["wait"]][3],cells[h["work"]][1]))
        return (d["concept"]["hierarchy"][groups[ids[0]]["h"]["patient"]],
                sum(abs(x-y) for x,y in zip(*sides)), sum(r[-1] for r in sides),ids)
    return sorted(choose_pairs(d,groups),key=rank)


def release(start,audit):
    state = start["placement"]["state"]
    keep = {k:r for k,r in state.items() if 2*(r[2]+r[3]-r[0]-r[1]) >= audit["bounds_dm"].get(k,0)}
    return start | dict(placement=dict(state=keep))


def trials(tag, label):
    p,d,groups = read193(tag)
    folder = WORK/label
    folder.mkdir(exist_ok=False)
    pressure, audit = necessary(d,groups)
    replay.save(folder/"bounds.json",audit)
    print("bounds",audit["bounds_dm"],"axis",audit["available_axis_dm2"],flush=True)
    net = d["staff_network"]
    for j,ids in enumerate(ranked(d,groups)[:3]):
        start = pair(p,d,groups,ids,budget=.32,review=False)
        if not start:
            continue
        record(folder,j*10,start)
        if "state" not in start["placement"]:
            continue
        for step,hosts in enumerate(([net["root"]],net["nodes"],[],net["skeleton"]),1):
            target = terminals(d,hosts)
            anchor = release(start,audit)
            result = project(p,d,groups,anchor,extras=target,fix=True,budget=.35,pressure=pressure)
            record(folder,j*10+step,result)


if __name__ == "__main__":
    trials(*sys.argv[1:])
