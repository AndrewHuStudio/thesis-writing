"""Extend a real witnessed set on the same site, including every original gate."""
from landing import *
from math import ceil
from layout_engine.floor_policy import member_floor, axis_limit
from layout_engine.floor_concept import owner
from layout_engine.orthogonal import separate


def project(p, d, groups, previous, *, staff=True, public=True, counters=True, add=(),
            budget=1.1, fix=False, shield=False, seed=17, extras=(), allow_poses=None, pressure=None):
    net,g,s = d["staff_network"],d["graph"],d["sizes"]
    pitch = net["pitch"]
    active = set(previous.get("graph",{}).get("nodes",[]))
    active |= {e["a"] for e in g["relations"] if e["type"]=="interface"}
    for opt, items in ((staff,net["nodes"]), (public,net["public"]), (counters,net["skeleton"])):
        if opt:
            active.update(items)
    active.update(extras)
    prior = previous.get("placement",{})
    parts = list(previous.get("selected",[]))+list(add)
    assignment = {k:i for i in parts for k in groups[i]["region"]["members"]}
    active.update(assignment)
    actual = validate_graph(subgraph(g,active,gates=True))
    variable = actual | dict(nodes={k:v | dict(group=assignment.get(k,"back"))
                                  if v["group"] not in ("public","back") else v
                                  for k,v in actual["nodes"].items()})
    options = {k:groups[k]["rows"] for k in parts}
    specs = {k:s[k] for k in active}
    def limits(m,r):
        structural_limits(m,r,d["concept"])
        cells = {k:v for k,v in r.items() if k not in parts}
        site_guard(m,cells,g,s,pitch)
        if pressure:
            pressure(m,r)
        if shield:
            # Access beyond the current cells needs whole receiving intervals.
            # Keep a pitch for new work, including the continuous strip.
            for k in set(cells)&set(net["nodes"]):
                a,b,c,f = r[k]
                for j in (0,1):
                    m.add(r[k][j+2]-r[k][j]>=ceil(10*s[k]["short"])+6)
                if k not in prior.get("state",{}):
                    separate(m,[c-a>=round(10*pitch),f-b>=round(10*pitch)])
    retained = prior.get("state") if fix else None
    q = coordinate(p,variable,specs,options,exact=True,gate_anchor_tolerance=pitch,
                   pose_domains=allow_poses,report_time=True,seed=seed,constrain=limits,
                   compact_occupancy=True,budget=budget,frontage_probe=True,
                   retain=retained,hint=None if fix else prior.get("state"))
    return dict(graph=actual,sizes=specs,placement=q,staff_nodes=list(net["nodes"]),
                seed=seed,pitch=pitch,selected=parts,budget=budget,fix=fix,shield=shield,
                outstanding_m2=round(sum(member_floor(v) for k,v in s.items() if k not in active)/100,2))


def record(directory,index,outcome):
    q=outcome["placement"]
    print(index, outcome["selected"],len(outcome["graph"]["nodes"]),
          q["status"],round(q["deterministic"],4),
          {k:v for k,v in q.get("state",{}).items() if k not in outcome["selected"]},flush=True)
    replay.save(directory/f"{index}.json",outcome)


def probe(tag,source,label,idx):
    folder = WORK / label
    folder.mkdir(exist_ok=False)
    p,d,groups = read193(tag)
    prev = json.loads((WORK/source/f"{idx}.json").read_bytes())
    for j,kw in enumerate((dict(fix=True),dict(fix=True,counters=False),dict(fix=True,counters=False,public=False),
                            dict(fix=True,counters=False,shield=True),dict(fix=False))):
        out = project(p,d,groups,prev,**kw)
        record(folder,j,out)


if __name__ == "__main__":
    probe(*sys.argv[1:])
