"""Grow a connected set of work receivers with every assigned work landing in the same CP."""
from allocate import *


def fronts(p,d,groups,start,pressure,audit,budget,order=False):
    net = d["staff_network"]
    hosts = set(net["nodes"])
    tree = nx.Graph(net["connections"])
    fixed = release(start,audit)
    anchor = set(start["graph"]["nodes"]) & hosts
    supply = set(net["skeleton"]) - set(net["public"]) - hosts
    # Include all public and gate hosts. Extend work branches in connected order.
    batches = [sorted(anchor)]
    seen = set(anchor)
    while seen != hosts:
        new = sorted({x for k in seen for x in tree[k]} - seen)
        if not new:
            raise ValueError("Disconnected network")
        batches.extend([[k] for k in new] if order else [new])
        seen.update(new)
    events = []
    latest = start
    for batch in batches:
        if budget < .01:
            break
        extras = terminals(d,batch)
        # Preserve the open end for real branches. Admission is conditional
        # on the retained subproblem only. The global CP receives hints.
        q = project(p,d,groups,fixed,staff=False,public=True,counters=False,
                    extras=extras,fix=True,pressure=pressure,budget=min(.22,budget-.005))
        trial=q["placement"]
        events.append(dict(batch=batch,status=trial["status"],nodes=len(q["graph"]["nodes"]),
                           used=trial["deterministic"],charged=trial["budget"]))
        budget -= trial["deterministic"]
        if "state" not in trial:
            break
        fixed = latest = q
    return latest,events


def run(tag, label):
    p,d,groups=read193(tag)
    folder=WORK/label
    folder.mkdir(exist_ok=False)
    pressure, audit=necessary(d,groups)
    for i,ids in enumerate(ranked(d,groups)[:2]):
        base=pair(p,d,groups,ids,budget=.32,review=False)
        for j in range(2):
            q,events=fronts(p,d,groups,base,pressure,audit,.60,j)
            print(events,flush=True)
            record(folder,2*i+j,q)


if __name__=="__main__":
    run(*sys.argv[1:])
