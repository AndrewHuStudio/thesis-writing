"""Current-run skeleton witness and local interface hints; never fixed design positions."""
from math import ceil,sqrt
from .coordination_graph import rotations
from .floor_concept import owner
from .site import domain
from shapely.geometry import box

def overlap(a,b):
    return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]

def connected_seeds(p,g,pool,state,*,singletons=None,sizes=None,max_groups=128):
    """Infer tentative CP hints from current skeleton and actual verified local poses.
    All original constraints, including unseeded groups, remain in global CP."""
    land=domain(p)
    known={k:list(v[:4]) for k,v in state.items() if k in g["nodes"]}
    hint={k:list(v[:4])for k,v in known.items()}
    singletons=singletons or {}
    sizes=sizes or {}
    pending=set(pool)|set(singletons)
    incident={}
    for u in pending:
        incident[u]=[e for e in g["relations"]if not e["b"].startswith("@")and
                     e["level"]=="must" and e["type"]in {"door","open","window","seam","wall"} and
                     ((owner(g,e["a"])==u)!=(owner(g,e["b"])==u))]
    def side(u,e):
        return (e["a"],e["b"])if owner(g,e["a"])==u else(e["b"],e["a"])
    def poses(u):
        if u in singletons:
            key=singletons[u];spec=sizes[key]
            min_area=spec["area"]+1;upper=spec["cap"]
            target=max(min_area,min(spec.get("programme_target",min_area),upper))
            short=ceil(10*spec["short"]-1e-7)
            seen=set()
            for a in (target,min_area):
                for ratio in (1,1.35,1/1.35):
                    w=max(short,ceil(10*sqrt(a*ratio)));h=max(short,ceil(a*100/w))
                    if w*h > upper*100 or w*h < min_area*100 or max(w,h)>min(w,h)*spec.get("aspect",2.35)+1e-7:
                        continue
                    dims=w+2,h+2
                    if dims not in seen:
                        seen.add(dims);yield 0,{key:[0,0,*dims]},{}
            return
        i=0
        for row in pool[u]:
            if row["result"]["status"]!="verified":continue
            for cells,faces in rotations(row):
                yield i,cells,faces
                i+=1
    progress=[]
    blocked=set()
    while pending and len(progress)<max_groups:
        units=sorted(pending-blocked,key=lambda u:(-sum(side(u,e)[1]in known for e in incident[u]),u))
        if not units:break
        if not any(side(units[0],e)[1]in known for e in incident[units[0]]):break
        placed=False
        for u in units:
            links=[e for e in incident[u]if side(u,e)[1]in known]
            if not links:continue
            best=None
            for pose,cells,faces in poses(u):
                shifts=set()
                for e in links:
                    a,b=side(u,e);t=known[b];r=cells[a]
                    directions=[faces[e["id"]]]if e["id"]in faces else list(range(4))if u in singletons or e["type"]=="wall"else []
                    for i in directions:
                        j=1-i%2
                        delta=t[(i+2)%4]-r[i]
                        for shift in ((t[j]+t[j+2]-r[j]-r[j+2])//2,
                                      t[j]-r[j],t[j+2]-r[j+2]):
                            xy=[0,0];xy[i%2]=delta;xy[j]=shift;shifts.add(tuple(xy))
                for x,y in sorted(shifts):
                    moved={k:[a+(x,y)[j%2]for j,a in enumerate(r)]for k,r in cells.items()}
                    if any(overlap(a,b)for a in moved.values()for b in known.values()):continue
                    if any(not land.covers(box(*(v/10 for v in r)))for r in moved.values()):continue
                    compatible=0
                    for e in links:
                        a,b=side(u,e);r=moved[a];t=known[b]
                        directions=[faces[e["id"]]]if e["id"]in faces else list(range(4))if u in singletons or e["type"]=="wall"else []
                        for i in directions:
                            j=1-i%2;span=min(r[j+2],t[j+2])-max(r[j],t[j])
                            margin=0 if e["type"]=="wall"else 6
                            if r[i]==t[(i+2)%4] and span>=round(10*e.get("width",1.1))+margin:
                                compatible+=1;break
                    if not compatible:continue
                    score=(compatible,-pose,-abs(x)-abs(y))
                    if best is None or score>best[0]:best=score,x,y,pose,moved
            if best:
                score,x,y,pose,moved=best
                if u in singletons:
                    hint[singletons[u]]=moved[singletons[u]]
                else:
                    hint[u]=[x,y,pose]
                known.update(moved);pending.remove(u)
                progress.append(dict(unit=u,contacts=score[0],pose=pose,continuous_single=(u in singletons)))
                placed=True
                break
            # All anchors known and immobile within this call. Additional
            # occupants can only remove shifts. A new projection resets this.
            if len(links)==len(incident[u]):
                blocked.add(u)
        if not placed:break
    return hint,dict(seed_skeleton_nodes=len(state),placed=progress,remaining=sorted(pending),
                     semantics="Only search hints from same-run non-overlapping partial placement; not admitted geometry")
