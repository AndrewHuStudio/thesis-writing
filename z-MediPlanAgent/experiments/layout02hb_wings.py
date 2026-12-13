"""Fixed courtyard sections for the archived paired-spine programmes."""
from functools import lru_cache
from math import sqrt

from shapely import box, union_all
from shapely.affinity import affine_transform
from tools.layout_embedding import assemble_layout
from experiments.layout02f import Program, mismatch, split
from experiments.layout02f_use import adjust, PROBES
from experiments.layout02h_banks import joined


@lru_cache(maxsize=256)
def divide(profile, wait, depth, aisle):
    # Solve frontage and waiting depth together. Bundles must stay on one bank.
    areas = [sum(a for _, a in group) for group in profile]
    total = sum(areas)
    coeff = total+wait-aisle*depth
    run = round(2*depth*total/(sqrt(coeff**2+4*aisle*depth*total)+coeff))
    best = None
    for mask in range(1,1 << (len(profile)-1)):
        idx = tuple(i for i in range(len(profile)) if mask >> i & 1)
        left = sum(areas[i] for i in idx)
        widths = round(left/run), round((total-left)/run)
        costs=[]
        for i,group in enumerate(profile):
            w=widths[int(i not in idx)]
            for kind,area in group:
                length=area/w
                err,aspect=mismatch(kind,w,length)
                if kind in PROBES:
                    small,large=PROBES[kind][:2]
                    err=max(err,small*1000-min(w,length),large*1000-max(w,length))
                costs.append((max(err,1350-length),aspect))
        score = sum(a for a,_ in costs),sum(b for _,b in costs)+abs(widths[0]-widths[1])/2500
        choice = score, idx, widths, run
        if best is None or choice < best:
            best=choice
    return best


def unit(p, g, depth, aisle):
    score, idx, (w1,w2), run = divide(p.profiles[g.branch],p.a[g.gate],depth,aisle)
    width = w1+w2+aisle
    apron = depth-run
    cells = {g.gate:box(0,0,width,apron),g.branch:box(w1,apron,width-w2,depth)}
    priority={'nurse_station':-2,'consultation':-1,'sterile_supply':1,'waste_handling':2}
    for left, x1, x2 in ((True,0,w1),(False,width-w2,width)):
        bundles = [b for i,b in enumerate(g.bundles) if (i in idx)==left]
        bundles.sort(key=lambda b:min(priority.get(p.kind[k],0) for k in b))
        keys = [k for bundle in bundles for k in bundle]
        total,acc,y = sum(p.a[k] for k in keys),0,apron
        for k in keys:
            acc += p.a[k]
            next_y = apron+round(acc*run/total)
            cells[k]=box(x1,y,x2,next_y)
            y=next_y
    return cells, width, score


def insert(plan, cells, matrix):
    for k, room in cells.items():
        if k in plan:
            raise ValueError(k)
        plan[k]=affine_transform(room,matrix)


def strip(plan, keys, p, x, y, width):
    for key in keys:
        n=y+round(p.a[key]/width)
        plan[key]=box(x,y,x+width,n)
        y=n
    return y


def double_court(p,m,d,aisle,med,top):
    """A mirrored return at each garden. Offsets are from the traced H4 facade."""
    if p.n!=10:
        raise ValueError('requires eight clinics, imaging and technical groups')
    scale=m['mm_per_px']
    def y(j):
        return round((j-238)*scale)
    W=round(790*scale)
    work,main=1350,1650
    front,rear=(split(keys,[p.a[k] for k in keys]) for keys in [p.front,p.rear])
    main_gate,=p.entries[p.main]
    bridge=y(562)+2550
    bottom=y(709)
    plan={main_gate:box(W//2-2100,y(562),W//2+2100,bridge)}
    entries={k:2 for k in p.anchors}
    mains,works,details=[],[],[]
    for side in range(2):
        def x(j):
            return W-round((j-112)*scale) if side else round((j-112)*scale)
        u=x(873 if side else 140)
        v=x(577 if side else 432)
        a=x(811 if side else 202)
        inner=x(666 if side else 347)
        # Upper transverse clinic and radial technical bank.
        rooms={}
        g=p.groups[side*4]
        cap,thick,_=unit(p,g,top,1600)
        head=u+work+top
        insert(rooms,cap,(0,-1,1,0,head,0))
        tech=p.groups[8+side]
        radial,wide,_=unit(p,tech,med,1400)
        if wide+work>a:
            return 'radial_court'
        junction=thick+work+med
        if junction<y(472):
            return 'radial_depth'
        insert(rooms,radial,(1,0,0,-1,work,junction))
        # Three clinic units line the long arm, gates facing the central public rail.
        advance=junction+main
        face=work+d
        for g in p.groups[side*4+1:side*4+4]:
            cells,breadth,score=unit(p,g,d,aisle)
            insert(rooms,cells,(0,-1,1,0,face,advance))
            advance+=breadth
        if advance>bottom-work:
            return 'south_return'
        end=face+main
        # Allocate front and back services against the two rails without
        # routing the public through a service room.
        upper_end=strip(rooms,front[side],p,head+main,y(315),v-head-main)
        if upper_end>junction:
            return 'public_bank'
        back_end=strip(rooms,rear[side],p,end,bridge+main,v-work-end)
        if back_end>bottom-work:
            return 'work_bank'
        exterior=p.entries[p.work][side]
        rooms[exterior]=box(work,y(287),u,thick)
        mainside=joined(box(head,0,head+main,junction),box(work,junction,max(end,head+main),junction+main),
                        box(face,junction, end,advance),box(end,bridge,W//2+1,bridge+main))
        workside=joined(box(0,y(287),work,bottom),box(u,0,u+work,thick+work),
                        box(work,thick,work+wide,thick+work),box(0,bottom-work,v,bottom),
                        box(v-work,bridge+main,v,bottom),box(v-work,bridge+main,W//2+1,bridge+main+work))
        mirror=(-1,0,0,1,W,0) if side else (1,0,0,1,0,0)
        insert(plan,rooms,mirror)
        mains.append(affine_transform(mainside,mirror))
        works.append(affine_transform(workside,mirror))
        details.append(dict(junction=junction,face=face,head=head,return_y=advance,
                            upper_end=upper_end,back_end=back_end,clinical=score))
    plan[p.main]=joined(*mains)
    plan[p.work]=joined(*works)
    return plan,entries,details


def assemble(p,m,proposal):
    plan,entries,details=proposal
    if set(plan)!=set(p.info):
        raise AssertionError('instance set mismatch')
    if any(r.geom_type!='Polygon' or not r.is_valid or r.interiors or not r.area for r in plan.values()):
        return 'disconnected'
    from shapely.geometry import shape
    floor=shape(m['floor'])
    if any(not floor.covers(g) for g in plan.values()):
        return 'mask'
    if sum(g.area for g in plan.values())>union_all(list(plan.values())).area+.001:
        return 'overlap'
    if any(abs(plan[k].area/a-1)>.01 for k,a in p.a.items()):
        return 'area'
    matrix=m['to_site_mm']
    rooms={k:affine_transform(v,matrix) for k,v in plan.items()}
    if any(not p.land.covers(g) for g in rooms.values()):
        return 'site'
    layout,missing=assemble_layout(p.inp,p.info,p.graph,rooms,entries,1200)
    if missing:
        return 'contact'
    info={k:dict(type=p.kind[k],name=r['name']) for k,r in p.info.items()}
    layout,changes=adjust(layout,info)
    return layout,dict(sections=details,adjusted=changes)


def central_entries(p,m,proposal,rail_y):
    """Take both work entrances from the central protrusion below the cores."""
    plan,entries,details=proposal
    left=round((499-112)*m['mm_per_px'])
    right=round((540-112)*m['mm_per_px'])
    y=round((729-238)*m['mm_per_px'])
    keys=p.entries[p.work]
    depth=round((right-left)/len(keys))
    for i,key in enumerate(keys):
        entries[key]=3
        plan[key]=box(left+i*depth,y-2700,min(right,left+(i+1)*depth),y)
    mid=(left+right)//2
    plan[p.work]=joined(plan[p.work],box(mid-900,rail_y,mid+900,y-3950),
                        box(left,y-4100,right,y-2700))
    return proposal


def folded(p,m,d,aisle,bank):
    """Two lower clinic pairs and a single-loaded return around the first court."""
    if p.n!=5:
        raise ValueError('requires four clinics and imaging')
    s=m['mm_per_px']
    def y(j):
        return round((j-238)*s)
    W=round(790*s)
    outer,main=1320,1320
    face=d+outer
    gate,=p.entries[p.main]
    bridge=y(562)+2100
    bottom=y(709)
    plan={gate:box(W//2-2000,y(562),W//2+2000,bridge)}
    entries={gate:2}
    f,r=p.front,p.rear
    fronts=[[f[2],f[4]],[f[1],f[0],f[3]]]
    details,mains,works=[],[],[]
    for side in range(2):
        inner=W-round((666-112)*s) if side else round((347-112)*s)
        head=W-round((811-112)*s) if side else round((202-112)*s)
        v=W-round((577-112)*s) if side else round((432-112)*s)
        junc=y(472)
        cells={}
        pos=junc
        for g in p.groups[side*2:side*2+2]:
            parts,breadth,_=unit(p,g,d,aisle)
            insert(cells,parts,(0,-1,1,0,face,pos))
            pos+=breadth
        if pos>bottom-outer or face+main>v-outer:
            return 'paired_depth'
        height=sum(round(p.a[k]/bank) for k in fronts[side])
        start=junc-height
        strip(cells,fronts[side],p,inner,start,bank)
        arm=inner+bank
        if arm+main>round(325*s) or start<y(314):
            return 'public_core'
        legs=[box(arm,start,arm+main,junc+main),box(face,junc,arm+main,junc+main),
              box(face,junc,face+main,pos),box(face,bridge,W//2+1,bridge+main)]
        back=[box(0,junc,outer,bottom),box(0,bottom-outer,v,bottom),
              box(v-outer,bridge+main,v,bottom),box(v-outer,bridge+main,W//2+1,bridge+main+outer)]
        wall=head-(1300 if side else 1450)
        if side==0:
            g=p.groups[-1]
            change,duo,image,us1,us2=g.bundles
            stop=strip(cells,image+us1,p,0,y(287),wall)
            support=strip(cells,[r[0]],p,0,stop,wall)
            if support>junc-outer:
                return 'support'
            x=wall
            for k in duo+us2+change:
                n=x+round(p.a[k]/wall)
                cells[k]=box(x,0,n,wall)
                x=n
            end=round((397-112)*s)
            h=y(328)
            tail=h+round((p.a[g.gate]-(end-x)*h)/(end-inner))
            if tail>start or tail<h or start-tail>2000:
                return 'gate'
            cells[g.gate]=joined(box(x,0,end,h),box(inner,h,end,tail))
            cells[g.branch]=joined(box(wall,wall,head,stop),box(head,wall,x,h))
            back.extend([box(wall,stop,head,junc),box(0,junc-outer,head,junc)])
            legs.append(box(end,tail-1400,arm+main,start))
        else:
            stop=strip(cells,r[1:],p,0,y(287),wall)
            if stop>junc-1250:
                return 'services'
            back.extend([box(wall,y(287),head,junc),box(0,junc-1250,head,junc)])
        flip=(-1,0,0,1,W,0) if side else (1,0,0,1,0,0)
        insert(plan,cells,flip)
        mains.append(affine_transform(joined(*legs),flip))
        works.append(affine_transform(joined(*back),flip))
        details.append(dict(face=face,bank=bank,public_start=start,south=pos))
    plan[p.main]=joined(*mains)
    plan[p.work]=joined(*works)
    return central_entries(p,m,(plan,entries,details),bridge+main)



def small(p,m,d,aisle):
    """Reallocate the waiting apron around a garden corner in the 23-space task."""
    s=m['mm_per_px']
    def y(j):
        return round((j-238)*s)
    W=round(790*s)
    rail=1250
    bridge=y(562)+1240
    # Public entry at the garden, work entry on the south projection.
    gate,=p.entries[p.main]
    plan={gate:box(W//2-1200,y(562),W//2+1200,bridge)}
    entries={gate:2}
    mains,works,details=[],[],[]
    for side,g in enumerate(p.groups):
        inner=W-round((666-112)*s) if side else round((347-112)*s)
        core=W-round((616-112)*s) if side else round((397-112)*s)
        v=W-round((577-112)*s) if side else round((432-112)*s)
        a=W-round((811-112)*s) if side else round((202-112)*s)
        top=y(472)+680
        end=y(709)
        arm=v-rail
        cells={}
        parts,breadth,_=unit(p,g,d,aisle)
        apron=parts.pop(g.gate).bounds[3]
        face=1320+d
        front=face-apron
        if top+breadth>end-rail or arm-front<1350:
            return 'clinic_corner'
        insert(cells,parts,(0,-1,1,0,face,top))
        stop=top-round((p.a[g.gate]-(arm-front)*breadth)/(arm-inner))
        if stop<y(314)+rail:
            return 'gate'
        cells[g.gate]=joined(box(front,top,arm,top+breadth),box(inner,stop,arm,top))
        upper=p.front[side]
        line=y(328)-rail
        cells[upper]=box(core-round(p.a[upper]/line),0,core,line)
        low=y(328)
        if not side:
            wc=p.front[2]
            low=strip(cells,[wc],p,0,low,a)
        rear=p.rear[1-side]
        start=top-round(p.a[rear]/a)
        if low>start:
            return 'support'
        cells[rear]=box(0,start,a,top)
        link=joined(box(2100,line,core,y(328)),box(inner,line,core,stop),
            box(inner,stop-rail,v,stop),box(arm,stop,v,bridge+rail),
            box(arm,bridge,W//2+1,bridge+rail))
        back=joined(box(0,top,1320,end),box(0,end-rail,v,end),
                    box(arm,bridge+rail,v,end),box(arm,bridge+rail,W//2+1,bridge+rail*2))
        flip=(-1,0,0,1,W,0) if side else (1,0,0,1,0,0)
        insert(plan,cells,flip)
        mains.append(affine_transform(link,flip))
        works.append(affine_transform(back,flip))
        details.append(dict(face=front,waiting_end=stop,depth=d,breadth=breadth))
    plan[p.main]=joined(*mains)
    plan[p.work]=joined(*works)
    return central_entries(p,m,(plan,entries,details),bridge+rail)
