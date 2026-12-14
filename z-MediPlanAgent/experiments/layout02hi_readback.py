"""Local archival regression and conditional vacancy diagnostics. Never writes a prior run."""
from collections import Counter
import sys
from shapely import LineString,union_all,get_parts
from shapely.geometry import shape,mapping
from experiments.layout02hf_audit import ACCEPTANCE,digest,read,table,save,fingerprint
from experiments.layout02hf_portals import metres,straight,approach,segment
from experiments.layout02hg_review import vacancy,read_csv
from experiments.layout02hh_review import program


def regression(root):
    receipts=[]
    for case,baseline in read(root/'freeze.json')['prior'].items():
        src=ACCEPTANCE/case
        receipt=root/'prior'/(case+'.txt')
        assert digest(src/'SHA256SUMS.txt')==digest(receipt)==baseline
        lines=receipt.read_text('utf-8-sig').splitlines()
        errors=[]
        for item in lines:
            h,path=item.split('  ',1)
            if not (src/path).is_file() or digest(src/path)!=h:
                errors.append(path)
        archive=read(src/'evaluation.json')
        counts={}
        for tag,m in archive.items():
            folder=src/tag
            if not folder.is_dir():
                folder=src/'zero'/tag
            if not (folder/'floor.json').exists():
                counts[tag]=dict(geometry=None,hard=m.get('hard'))
                continue
            plan=read(folder/'floor.json')
            counts[tag]=dict(geometry=fingerprint(plan['rooms_px']),rooms=len(plan['rooms_px']),
                doors=len(plan['doors']),relations=len(plan['relations']),hard=m.get('hard'),
                usage=digest(folder/'usage.json') if (folder/'usage.json').exists() else None)
        receipts.append(dict(source=case,manifest=baseline,files=len(lines),mismatches=errors,records=counts))
    save(root/'regression.json',receipts)
    assert not any(t['mismatches'] for t in receipts)
    return sum(t['files'] for t in receipts)


def connect(part,public,width):
    # Test a shared clear frontage on the openable component itself. Do not install an opening.
    out=[]
    for k,g in public.items():
        if not g.intersects(part):
            continue
        for edge in straight(g.boundary&part.boundary):
            if edge.length<width:
                continue
            span=segment(edge,edge.length/2,width)
            if approach(part,span,width/2) and approach(g,span,.60):
                out.append(k)
                break
    return sorted(set(out))


def residual(root,p,tag):
    folder=root/tag
    plan=read(folder/'floor.json')
    u=p.mm/1000
    rooms={k:metres(shape(g),u) for k,g in plan['rooms_px'].items()}
    rows,metrics=vacancy(p,rooms)
    zone=metres(p.shell,u)-union_all([metres(t,u) for t in p.fixed])
    free=zone-union_all(list(rooms.values()))
    parts=[g for g in sorted(get_parts(free),key=lambda g:-g.area) if g.area>=1e-6]
    public={k:rooms[k] for k in sorted(p.hubs)}
    wait=set(read(folder/'routes.json')['waiting'])
    candidates=[]
    for g,row in zip(parts,rows,strict=True):
        hits=set()
        wide_hits=set()
        connected=extension=0.
        for width in [1.2,3.]:
            d=width/2
            for component in get_parts(g.buffer(-d,join_style=2).buffer(d,join_style=2)&g):
                if component.area<=1e-6:
                    continue
                keys=connect(component,public,1.2)
                if width==1.2 and keys:
                    connected+=component.area
                    hits.update(keys)
                if width==3. and wait.intersection(keys):
                    extension+=component.area
                    wide_hits.update(wait.intersection(keys))
        candidates.append(dict(index=row['index'],area_px2=g.area/u**2,aspect=row['aspect'],
            narrow=row['aspect']>5,clear12_px2=row['clear_1_2']/u**2,clear30_px2=row['clear_3']/u**2,
            possible_public_px2=connected/u**2,fronts=sorted(hits),possible_waiting_px2=extension/u**2,
            waiting_fronts=sorted(wide_hits),geometry_px=mapping(metres(g,1/u))))
    save(folder/'vacancy.json',candidates)
    table(folder/'vacancy.csv',[{k:v for k,v in r.items() if k!='geometry_px'} for r in candidates])
    isolated=[]
    for item in read_csv(root/'audit/isolates.csv'):
        k=item['id']
        geom=rooms.get(k)
        if geom is None:
            geom=metres(shape(plan['landscape_px'][k]),u)
        same=sorted((geom.distance(rooms[j]),j) for j,s in p.spaces.items() if j!=k and
                    s['scope']==item['scope'] and p.graph.degree(j))
        isolated.append(dict(item,nearest=same[0][1] if same else None,
            gap_px=same[0][0]/u if same else None,core_gap_px=min(geom.distance(rooms[j]) for j in p.cores)/u,
            core_contact=[j for j in p.cores if (geom.boundary&rooms[j].boundary).length>.001],
            related_front=[j for _,j in same if (geom.boundary&rooms[j].boundary).length>=1.2],
            aspect=max(geom.bounds[2]-geom.bounds[0],geom.bounds[3]-geom.bounds[1])**2/geom.envelope.area,
            added_edges=0,engineering_verified=None))
    table(folder/'isolated.csv',isolated)
    sums={k:sum(r[k] for r in candidates) for k in ['clear12_px2','clear30_px2',
          'possible_public_px2','possible_waiting_px2']}
    return dict(name=tag,net_px2=p.free.area,unassigned_px2=free.area/u**2,
                fragments=len(parts),aspect_gt5=metrics['thin_parts'],largest_px2=candidates[0]['area_px2'],
                gardens_px2=sum(g.area for g in p.fixed),public_px2=sum(g.area for g in public.values())/u**2,
                waiting_subset_px2=sum(public[k].area for k in wait)/u**2,
                non_relay_px2=sum(g.area for k,g in rooms.items() if k not in p.relays)/u**2,**sums)


def summarize(root):
    p=program(root)
    rows=[]
    scores=read(root/'evaluation.json')
    reference=read(root/'A/usage.json')
    for tag,t in scores.items():
        if 'geometry_sha256' not in t:
            continue
        metrics=residual(root,p,tag)
        rows.append(metrics)
        uses=read(root/tag/'usage.json')
        counters={}
        for k,v in uses.items():
            kind=p.spaces[k]['type']
            counts=counters.setdefault(kind,Counter())
            counts[str(v['passed'])]+=1
            if v['passed'] is not None and reference[k]['passed'] is not None:
                counts['matched']+=1
                counts['original_pass']+=int(reference[k]['passed'])
                counts['generated_pass']+=int(v['passed'])
        save(root/tag/'quality.json',dict(use=counters,space=metrics))
    table(root/'space.csv',rows)
    save(root/'space.json',rows)
    print('historical digests verified',regression(root))
    print(rows[-1])


if __name__=='__main__':
    summarize(ACCEPTANCE/sys.argv[1])
