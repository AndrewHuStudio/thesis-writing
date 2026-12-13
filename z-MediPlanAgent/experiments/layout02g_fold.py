"""Exploratory hall return for a hub pair with three or more common rooms."""
from math import sqrt
import sys

import networkx as nx
from shapely import box, union_all, get_parts
from shapely.affinity import translate
from experiments.layout02g_cases import ACCEPTANCE, read, save, analyze


def folded(d,prior):
    g=nx.Graph(d['edges'])
    h=d['hub']
    c=max(g[h],key=lambda k:len(set(g[k])&set(g[h])))
    common=sorted(set(g[c])&set(g[h]))
    front=sorted(set(g[h])-{c,*common})
    if len(common)<3 or set(g[c])!={h,*common} or any(g.degree(k)>1 for k in front):
        return None
    area=d['areas']
    limit=int(2.6*sqrt(sum(area.values())))
    def fits(k,w,t):
        return w>=3 and t>=3 and max(w/t,t/w)<=3 and abs(w*t/area[k]-1)<=.06
    best=None
    # Same-depth service rooms straddle corridor and hall. A transverse
    # return at the open end provides the independent corridor-to-hall door.
    for depth in range(3,limit):
        ww=[round(area[k]/depth) for k in common]
        if not all(fits(k,w,depth) for k,w in zip(common,ww)):
            continue
        length=sum(ww)
        for elbow in range(3,10):
            width=length+elbow
            ch=round(area[c]/width)
            height=round((area[h]-elbow*depth)/width)
            if height<3 or ch<3 or max(width/height,height/width)>6 or max(width/ch,ch/width)>24:
                continue
            if abs(width*ch/area[c]-1)>.06 or abs((width*height+elbow*depth)/area[h]-1)>.06:
                continue
            for bank in range(3,limit):
                sizes=[round(area[k]/bank) for k in front]
                if not all(fits(k,w,bank) for k,w in zip(front,sizes)):
                    continue
                if sum(sizes)>width or max(width,bank+height+depth+ch)>limit:
                    continue
                loss=sum(abs(max(w/t,t/w)-prior[d['types'][k]]['aspect'][1])
                         for keys,widths,t in [(front,sizes,bank),(common,ww,depth)] for k,w in zip(keys,widths))
                score=loss+(width-sum(sizes))*.3
                if best and score>=best[0]:
                    continue
                plan={h:box(0,0,width,height).union(box(length,height,width,height+depth)).simplify(0),
                      c:box(0,height+depth,width,height+depth+ch)}
                for keys,widths,b,t in [(front,sizes,-bank,0),(common,ww,height,height+depth)]:
                    x=0
                    for k,w in zip(keys,widths):
                        plan[k]=box(x,b,x+w,t)
                        x+=w
                best=score,{k:translate(v,yoff=bank) for k,v in plan.items()}
    if not best:
        return None
    score,plan=best
    outer=union_all(list(plan.values())).envelope
    doors=[]
    for a,b in d['edges']+[[v,None] for _,v in d['entries']]:
        wall=plan[a].boundary & (plan[b] if b else outer).boundary
        line=max(get_parts(wall),key=lambda t:t.length)
        if line.length<3:
            return None
        doors.append(dict(a=a,b=b,segment=[list(line.interpolate(line.length/2+i).coords[0]) for i in (-1,1)]))
    for e,door in zip(d['entries'],doors[len(d['edges']):]):
        door['id']=e[0]
    return dict(polygons={k:list(p.exterior.coords) for k,p in plan.items()},side=limit,
                metrics=analyze(plan,d['types'],g)|dict(doors=doors),status='constructed',score=score)


if __name__=='__main__':
    root=ACCEPTANCE/sys.argv[1]
    dest=root/sys.argv[2]/'local'
    result=folded(read(dest/'program.json'),read(root/'stats.json')['train']['types'])
    print(result and result['status'])
    save(dest/'fold.json',result or dict(status='no_fold'))
