"""Bounded pose-neighborhood expansion from actual CP infeasibility evidence."""
from collections import Counter,defaultdict
from .floor_concept import owner

def focus_units(g, core, available, limit=6):
    available=set(available);weights=Counter();neighbors=defaultdict(set)
    for e in g["relations"]:
        if e["b"].startswith("@"):continue
        a,b=owner(g,e["a"]),owner(g,e["b"])
        if a!=b:
            neighbors[a].add(b);neighbors[b].add(a)
    for e in core:
        for end in (e["a"],e["b"]):
            if end.startswith("@"):continue
            u=owner(g,end)
            if u in available:weights[u]+=4
            for v in neighbors[u]&available:weights[v]+=1
    return [k for k,_ in sorted(weights.items(),key=lambda x:(-x[1],x[0]))[:limit]]

def expand_portfolio(options, old, valid, limit=4):
    def sig(i):
        r=options[i];boxes=r["result"]["plan"]["boxes"]
        dims=tuple(round(max(v[j]for v in boxes.values())-min(v[j-2]for v in boxes.values()),3)for j in (2,3))
        ports=tuple(sorted(r["ports"].items()))
        return dims,ports
    selected=[i for i in old if i in valid][:limit]
    seen={sig(i)for i in selected}
    for i in valid:
        if len(selected)>=limit:break
        if sig(i) not in seen:
            selected.append(i);seen.add(sig(i))
    for i in valid:
        if len(selected)>=limit:break
        if i not in selected:selected.append(i)
    return selected
