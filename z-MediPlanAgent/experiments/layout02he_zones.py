"""Geometry-derived cross sections of paired courts. No building name or drawing pixel indices."""
from collections import Counter
from itertools import combinations, pairwise

from shapely import box, get_parts
from shapely.geometry import shape

from experiments.layout02hb_wings import unit
from experiments.layout02hd_banks import spans


def sections(m):
    shell = shape(m['shell'])
    courts = sorted(get_parts(shape(m['court'])),key=lambda g:g.centroid.x)
    cores = list(map(shape,m['cores']))
    x,y,w,h = map(round,shell.bounds)
    if x or y or len(courts)!=2 or not all(g.equals(g.envelope) for g in courts):
        raise ValueError('requires a local origin and two rectangular court envelopes')
    if not (courts[0].bounds[2]<w/2<courts[1].bounds[0]):
        raise ValueError('courts do not flank a common spine')
    edges = [sorted((a[0],b[0]))+[a[1]] for a,b in pairwise(shell.exterior.coords) if a[1]==b[1]]
    lines = [(round(l),round(r),round(t)) for l,r,t in edges if l<w/2<r]
    if len(lines)!=2:
        raise ValueError('no opposing bridge and landing')
    opening,landing = sorted(lines,key=lambda a:a[2])
    wings = []
    for i,court in enumerate(courts):
        def orient(bounds):
            a,b,u,v = map(round,bounds)
            return (w-u,b,w-a,v) if i else (a,b,u,v)
        a,b,u,v = orient(court.bounds)
        side = [orient(c.bounds) for c in cores if (c.centroid.x>w/2)==bool(i)]
        upper = min(side,key=lambda c:c[1])
        lower = max(side,key=lambda c:c[1])
        foot = max(t for l,r,t in edges if (r==w if i else l==0))
        start = min(t for l,r,t in edges if (r==w if i else l==0))
        slots = spans(shell,cores,v,foot)
        usable = next(r-l for l,r in slots if (r==w if i else l==0))
        if usable!=lower[0]:
            raise ValueError('lower section interrupted outside the pier')
        wings.append(dict(head=a,cap=b,inner=u,toe=v,outer_start=round(start),foot=round(foot),
                          upper=upper,lower=lower,limit=usable,
                          throat=w-opening[1] if i else opening[0]))
    return dict(width=w,height=h,opening=opening,landing=landing,wings=wings,
                gap=[wings[0]['lower'][2],w-wings[1]['lower'][2]])


def boundaries(m,site,half):
    """Candidate dividing lines at projections of the two cores, landing and approach."""
    l,r,h = site['opening']
    w = site['width']
    events = set([l+half+100,r-half-100,*site['gap'],*site['landing'][:2]])
    floor = shape(m['floor'])
    cuts = []
    for x in sorted(events):
        if l+half<=x<=r-half:
            zones = [floor & box(a,0,b,site['height']) for a,b in [(0,x),(x,w)]]
            cuts.append(dict(x=x,area=[z.area/1e6 for z in zones],
                             continuous=[max(p.area for p in get_parts(z))/1e6 for z in zones]))
    return cuts


def parts(p,g):
    return [g.gate,g.branch,*sum(g.bundles,[])]


def types(p,g):
    return Counter(p.kind[k] for k in parts(p,g))


def thickness(p,g,wing,aisle,work,main,extra=0):
    """Choose a feasible 50 mm section from the net span and the existing 02H-B equipment solver."""
    ceiling = wing['limit']-2*work-main-extra
    for d in range(ceiling//50*50,wing['inner']//50*50,-50):
        rooms,breadth,cost = unit(p,g,d,aisle)
        if not cost[0]:
            return dict(depth=d,width=breadth,branch=rooms[g.branch].area/1e6,
                        gate=rooms[g.gate].area/1e6,area=sum(v.area for v in rooms.values())/1e6)
    return None


def folded_profile(p,g,wing,clearance):
    """Find an L return by preserving whole bundles, sorted by size and connectivity."""
    if not types(p,g)['imaging']:
        return None
    singles = [a[0] for a in g.bundles if len(a)==1]
    linked = [a for a in g.bundles if len(a)>1]
    if len(singles)<3:
        return None
    singles.sort(key=lambda k:(-p.a[k],k))
    col = singles[:2]
    row = sum(linked,[])+singles[2:]
    a,b,u = wing['head'],wing['cap'],wing['inner']
    end = wing['upper'][0]
    width = min(a,b)-clearance
    if width<=0 or end<=u:
        return None
    reach = width+sum(round(p.a[k]/width) for k in row)
    stop = wing['outer_start']+sum(round(p.a[k]/width) for k in col)
    tail = b+round((p.a[g.gate]-(end-reach)*b)/(end-u))
    if not (a+1300<reach<u and end-reach>=1300 and b<=tail<=wing['toe'] and stop<=wing['toe']):
        return None
    branch = ((a-width)*(stop-width)+(reach-a)*(b-width))/1e6
    return dict(width=width,end=end,tail=tail,stop=stop,row=row,col=col,reach=reach,
                area=sum(p.a.get(k,0) for k in parts(p,g))/1e6+branch,branch=branch)


def subsets(values):
    for n in range(len(values)+1):
        for left in combinations(values,n):
            yield list(left),[k for k in values if k not in left]


def front_bank(p,site,folds,main,preferred):
    """Fit the common functions as whole rooms in the inner strips beside the courts."""
    options = []
    for keys in subsets(p.front):
        records = []
        for i,wing in enumerate(site['wings']):
            if not keys[i]:
                break
            width = min(preferred,wing['throat']-wing['inner']-main)
            if width<3000:
                break
            start = wing['toe']-sum(round(p.a[k]/width) for k in keys[i])
            fold = folds[i]
            if start<wing['upper'][3] or (fold and not 0<=start-fold['tail']<=2000):
                break
            records.append(dict(keys=sorted(keys[i],key=lambda k:(-p.a[k],k)),start=start,width=width))
        if len(records)==2:
            options.append((abs(records[0]['start']-records[1]['start']),records))
    return min(options,key=lambda x:x[0])[1] if options else None


def rear_bank(p,site,folds,transfer,work):
    """Reserve a terminal service at the central landing or fit it on a shoulder."""
    reserve = next((k for k in p.rear if p.kind[k]==transfer),None)
    if transfer and not reserve:
        return None
    options = []
    for keys in subsets([k for k in p.rear if k!=reserve]):
        records = []
        for i,wing in enumerate(site['wings']):
            fold = folds[i]
            width = fold['width'] if fold else wing['head']-1250
            end = wing['toe']-(work if fold else 1250)
            height = sum(round(p.a[k]/width) for k in keys[i])
            start = fold['stop'] if fold else end-height
            if start+height>end or start<wing['outer_start'] or not keys[i]:
                break
            order = sorted(keys[i],key=lambda k:(p.kind[k]=='waste_handling',p.a[k],k))
            records.append(dict(keys=order,width=width,start=start,end=start+height))
        if len(records)==2:
            options.append((sum((v['end']-v['start']) for v in records),records))
    if not options:
        return None
    return min(options,key=lambda q:q[0])[1],reserve


def schedules():
    # Symmetric experiment menus. Each setting is spent once even if construction fails.
    return [dict(aisle=a,work=1320,main=1320,bank=b,clearance=c,reserve=r,
                 policy=mode,reverse=flip) for a,b,c,r,mode,flip in [
        (1400,6400,1450,'waste_handling','balanced',False),
        (1400,6400,1450,None,'load',False),
        (1350,6400,1500,'waste_handling','approach',True),
        (1400,6450,1450,'waste_handling','approach',False),
        (1350,6400,1450,'staff_support','balanced',True),
        (1400,6400,1500,'waste_handling','load',True)]]


def allocate(p,m,analysis,job,fixed=None):
    """Enumerate whole group partitions only. Do not instantiate candidate floor plans here."""
    site = sections(m)
    wings = site['wings']
    main,work = job['main'],job['work']
    cuts = boundaries(m,site,2000)
    profiles = {}
    for g in p.groups:
        profiles[g.branch] = [dict(row=thickness(p,g,w,job['aisle'],work,main),
                                   fold=folded_profile(p,g,w,job['clearance'])) for w in wings]
    groups = {g.branch:g for g in p.groups}
    log,options = [],[]
    for assignment in subsets(sorted(groups)):
        ids = {k:i for i,side in enumerate(assignment) for k in side}
        if fixed is not None and ids!=fixed:
            continue
        record = dict(assignment=ids)
        log.append(record)
        folds,arms,loads,visits = [],[],[],[]
        for i,keys in enumerate(assignment):
            fit = profiles
            possible = [k for k in keys if fit[k][i]['fold']]
            if len(possible)>1:
                break
            fold = dict(fit[possible[0]][i]['fold'],key=possible[0]) if possible else None
            bank = [k for k in keys if k not in possible]
            if not bank or not all(fit[k][i]['row'] for k in bank):
                break
            def volume(k):
                return analysis['interfaces'][k]['visits'].get('patient',0)
            bank.sort(key=lambda k:(-volume(k),k),reverse=job['reverse'])
            need = sum(fit[k][i]['row']['width'] for k in bank)
            if need>wings[i]['foot']-work-wings[i]['toe']:
                break
            loads.append(sum(fit[k][i]['row']['area'] for k in bank)+(fold['area'] if fold else 0))
            visits.append(sum(volume(k) for k in keys))
            folds.append(fold)
            arms.append(bank)
        if len(arms)!=2:
            record['stop']='section or end clearance'
            continue
        front = front_bank(p,site,folds,main,job['bank'])
        back = rear_bank(p,site,folds,job['reserve'],work)
        if not front or not back:
            record['stop']='public strip' if not front else 'service strip'
            continue
        rear,reserve = back
        subtotal = [loads[i]+sum(p.a[k] for k in front[i]['keys']+rear[i]['keys'])/1e6 for i in (0,1)]
        record.update(sections_m2=loads,subtotal_m2=subtotal,alternatives=[])
        for cut in cuts:
            x = cut['x']
            widths = [x,site['width']-x]
            # Mandatory strip lengths are a lower bound. Full unique occupancy follows assembly.
            mandatory = [(work*(w['foot']-w['toe']+w['limit'])+
                         main*(w['foot']-w['toe']+widths[i]-w['limit']))/1e6
                         for i,w in enumerate(wings)]
            bound = [a+b for a,b in zip(subtotal,mandatory)]
            if any(a>b for a,b in zip(bound,cut['continuous'])):
                continue
            ratio = [a/b for a,b in zip(bound,cut['continuous'])]
            travel = sum(visits[i]*(widths[i]-w['limit']) for i,w in enumerate(wings))
            gate = p.entries[p.main][0]
            outside = abs(p.anchors[gate][0]-m['to_site_mm'][4]-x)
            score = dict(balanced=(max(ratio),travel),load=(travel,max(ratio)),
                         approach=(outside,travel,max(ratio)))[job['policy']]
            record['alternatives'].append(dict(x=x,minimum_budget_m2=bound,rank=score))
            options.append((score,dict(assignment=ids,cut=cut,arms=arms,folds=folds,
                                  front=front,rear=rear,reserve=reserve,visits=visits)))
        if not record['alternatives']:
            record['stop']='component capacity'
    selected = min(options,key=lambda q:q[0])[1] if options else None
    return dict(site=site,cuts=cuts,profiles=profiles,partitions=log,selected=selected)
