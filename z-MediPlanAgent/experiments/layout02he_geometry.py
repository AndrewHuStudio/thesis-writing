"""Materialise a partition in integer millimetres. Actual space unions close the area ledger."""
from collections import defaultdict

from shapely import Polygon, box, get_parts, union_all
from shapely.affinity import affine_transform
from shapely.geometry import shape
from experiments.layout02hb_wings import unit, insert, strip, joined, assemble
from experiments.layout02hd_generate import align_transfer
from experiments.layout02he_zones import parts


def turn(cells,p,w,fold,g):
    x = fold['width']
    stop = strip(cells,fold['col'],p,0,w['outer_start'],x)
    assert stop==fold['stop']
    pos = x
    for k in fold['row']:
        n = pos+round(p.a[k]/x)
        cells[k] = box(pos,0,n,x)
        pos = n
    assert pos==fold['reach']
    h,end = w['cap'],fold['end']
    cells[g.gate] = joined(box(pos,0,end,h),box(w['inner'],h,end,fold['tail']))
    cells[g.branch] = joined(box(x,x,w['head'],stop),box(w['head'],x,pos,h))


def landing(p,site,rooms,entries,reserve,work):
    """Keep service and staff exterior openings on the surveyed projecting edge."""
    l,r,y = site['landing']
    a,b = site['gap']
    upper = y-2700
    level = min(w['lower'][1] for w in site['wings'])-50
    keys = p.entries[p.work]
    stop = min(b,r)
    width = (stop-l)//len(keys)
    for j,k in enumerate(keys):
        rooms[k] = box(l+j*width,upper,l+(j+1)*width,y)
        entries[k] = 3
    if reserve:
        wall = b-max(1500,work)
        if wall-a<1300:
            raise ValueError('central bay too narrow')
        depth = round(p.a[reserve]/(wall-a))
        level = min(level,upper-work-depth-50)
        rooms[reserve] = box(a,level,wall,level+depth)
        return level, [box(wall,level,b,upper),box(l,upper-work,b,upper)]
    return level,[box(l,level,stop,upper)]


def construct(p,m,allocation,job):
    s = allocation['selected']
    if not s:
        return None,{},'no eligible partition'
    geo = allocation['site']
    width = geo['width']
    groups = {g.branch:g for g in p.groups}
    work,main = job['work'],job['main']
    gate, = p.entries[p.main]
    seam = s['cut']['x']
    top = geo['opening'][2]
    bridge = top+1700
    plan = {gate:box(seam-2000,top,seam+2000,bridge)}
    entries = {gate:2}
    level,works = landing(p,geo,plan,entries,s['reserve'],work)
    if level-work<bridge+main:
        return plan,entries,'bridge clashes with incoming services'
    mains = []
    for i,w in enumerate(geo['wings']):
        inner = w['inner']
        limit = w['limit']
        junc,bottom = w['toe'],w['foot']
        local_cut = width-seam if i else seam
        cells = {}
        pos = junc
        arms = []
        for key in s['arms'][i]:
            profile = allocation['profiles'][key][i]['row']
            depth = profile['depth']
            rooms,breadth,cost = unit(p,groups[key],depth,job['aisle'])
            assert not cost[0] and breadth==profile['width']
            face = depth+work
            insert(cells,rooms,(0,-1,1,0,face,pos))
            arms.append(box(face,pos,face+main,pos+breadth))
            pos += breadth
        front,rear = s['front'][i],s['rear'][i]
        start = front['start']
        assert strip(cells,front['keys'],p,inner,start,front['width'])==junc
        arm = inner+front['width']
        legs = [*arms,box(arm,start,arm+main,junc+main),
                box(arms[0].bounds[0],junc,arm+main,junc+main),
                box(face,bridge,local_cut,bridge+main)]
        back = [box(0,junc,work,bottom),box(0,bottom-work,limit,bottom),
                box(limit-work,level-work,limit,bottom),
                box(limit-work,level-work,local_cut,level)]
        wall = rear['width']
        assert strip(cells,rear['keys'],p,0,rear['start'],wall)==rear['end']
        fold = s['folds'][i]
        if fold:
            turn(cells,p,w,fold,groups[fold['key']])
            contact = max(fold['tail']-1400,w['upper'][3]+5)
            legs.append(box(fold['end'],contact,arm+main,start))
            back.extend([box(wall,fold['stop'],w['head'],junc),box(0,junc-work,w['head'],junc)])
        else:
            back.extend([box(wall,rear['start'],w['head'],junc),box(0,rear['end'],w['head'],junc)])
        matrix = (-1,0,0,1,width,0) if i else (1,0,0,1,0,0)
        insert(plan,cells,matrix)
        mains.append(affine_transform(joined(*legs),matrix))
        works.append(affine_transform(joined(*back),matrix))
    plan[p.main] = joined(*mains)
    plan[p.work] = joined(*works)
    return plan,entries,None


def classify(p,s):
    names = {k:'public_service' for k in p.front}
    names.update({k:'staff_service' for k in p.rear})
    names.update({k:'entry' for k in p.anchors})
    names[p.main],names[p.work] = 'main','work'
    owners = {}
    for g in p.groups:
        for key in parts(p,g):
            owners[key] = s['assignment'][g.branch]
            names[key] = 'branch' if key==g.branch else 'waiting' if key==g.gate else 'room'
    for i in (0,1):
        for family in ('front','rear'):
            for k in s[family][i]['keys']:
                owners[k] = i
    return names,owners


def budget(p,m,s,cells):
    """Seat areas are part of each hall. Split shared polygons exactly once by the actual seam."""
    x = s['cut']['x']
    floor = shape(m['floor'])
    names,owners = classify(p,s)
    used = union_all(list(cells.values()))
    if set(cells)!=set(p.info):
        raise ValueError('instance set mismatch')
    ledger = []
    errors = []
    for i,(lo,hi) in enumerate([(0,x),(x,floor.bounds[2])]):
        clip = box(lo,0,hi,floor.bounds[3])
        region = floor & clip
        largest = max(get_parts(region),key=lambda g:g.area)
        area = defaultdict(int)
        for k,g in cells.items():
            occupied = (g & clip).area
            assert occupied.is_integer()
            area[names[k]] += int(occupied)
            if owners.get(k)==i and not largest.covers(g):
                errors.append(k)
        unique = (used & clip).area/1e6
        if sum(area.values())!=(used & clip).area:
            errors.append('overlap')
        free = region-used
        ledger.append(dict(components_m2={k:v/1e6 for k,v in area.items()},assigned=[k for k,v in owners.items() if v==i],
                           occupied_m2=unique,capacity_m2=largest.area/1e6,remaining_m2=free.area/1e6,
                           largest_free_m2=max((g.area/1e6 for g in get_parts(free)),default=0)))
    if not floor.covers(used):
        errors.append('mask')
    return dict(cut=x,zones=ledger,errors=errors,shared=sorted(set(cells)-set(owners)))


def recover(layout,m):
    a,b,c,d,x,y = m['to_site_mm']
    assert [a,b,c,d]==[1,0,0,1]
    return {q['id']:Polygon([(round(1000*u)-x,round(1000*v)-y) for u,v in q['polygon']['exterior']])
            for q in layout['spaces']}


def finish(p,m,alloc,cells,entries):
    s = alloc['selected']
    outcome = assemble(p,m,(cells,entries,dict(assignment=s['assignment'],cut=s['cut']['x'])))
    if isinstance(outcome,str):
        return outcome
    layout,meta = outcome
    meta['moved'] = align_transfer(layout,p.inp['spatial_topology'],[*p.front,*p.entries[p.main]])
    return layout,meta
