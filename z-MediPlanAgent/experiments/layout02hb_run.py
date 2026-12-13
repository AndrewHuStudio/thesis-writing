"""Generate and preserve 02H-B layouts. Never mutate an archived input or previous run."""
from hashlib import sha256
from itertools import product
from random import Random
import sys

from shapely import Polygon, union_all
from shapely.affinity import affine_transform, translate
from shapely.geometry import mapping, shape
from experiments.layout02f import Program, compose, options
from experiments.layout02f_run import ACCEPTANCE, SOURCES, checked, fingerprint, materialize, read, save
from experiments.layout02hb_wings import small, folded, double_court, central_entries, assemble
from experiments.layout02hb_court import make_wing, build, propose, variants
from experiments.layout02h_review import check_geometry

BASE=ACCEPTANCE/'layout02h-a-20261213'
ROOT=ACCEPTANCE/'layout02h-b-20261213'
GOALS={17:420,23:680,63:2350,154:7000}
OFFSETS={23:(4000,3650),63:(12000,6400),154:(17000,8000)}


def trace(key,n,reference=False):
    row=read(BASE/f'boundary/{key}.json')
    assert sha256((BASE/row['source']).read_bytes()).hexdigest()==row['sha256']
    if n==17:
        assert key=='H5'
        return read(BASE/'C/mask.json')
    scale=(GOALS[n]*1e6/row['footprint_px2'])**.5
    if reference:
        bar=row['dimension']['bar_px']
        scale=10000/(bar[1][0]-bar[0][0])
    a,b=map(min,zip(*row['outer']))
    def poly(coords):
        return Polygon([(round(scale*(x-a)),round(scale*(y-b))) for x,y in coords])
    shell=poly(row['outer'])
    garden=union_all([poly(v) for v in row['courts']])
    cores=list(map(poly,row['cores']))
    floor=shell-union_all([garden,*cores])
    assert floor.is_valid
    return dict(source=row['sha256'],mm_per_px=scale,margin_mm=0,origin_px=[a,b],
                interpretation='graphic_reference' if reference else 'test_assumption',
                to_site_mm=[1,0,0,1,*OFFSETS[n]],shell=mapping(shell),
                court=mapping(garden),cores=list(map(mapping,cores)),floor=mapping(floor))


def setup(root,n,inp):
    assert inp['design_brief']['site']['target_gross_floor_m2']['value']==GOALS[n]
    path=root/f'inputs{n}.json'
    if not path.exists():
        save(path,inp)
    assert read(path)==inp


def emit(root,name,m,inp,store,layout,**kw):
    dest=root/name
    dest.mkdir()
    save(dest/'mask.json',m)
    rec=dict(status='generated' if layout else 'no_candidate',input_hash=fingerprint(inp),
             strategy=name,reserved=[],**kw)
    materialize(dest,store,inp,layout,rec)
    print(name,rec.get('audit'),rec.get('blocked'),rec.get('failures'),flush=True)


def h4(root,n):
    m=trace('H4',n,n==63)
    with checked(SOURCES[n]) as (store,inp):
        setup(root,n,inp)
        p=Program(inp)
        series={23:[(14400,1320),(14600,1350)],63:[(24300,1300,6400),(24500,1400,6400)],
                154:[(38000,1450,26700,36400)]}
        for idx,args in enumerate(series[n]):
            proposal={23:small,63:folded,154:double_court}[n](p,m,*args)
            if n==154 and not isinstance(proposal,str):
                distant,meta=assemble(p,m,proposal)
                emit(root,'H4-154-outer',m,inp,store,distant,hubs=[p.main,p.work],args=args,**meta)
                proposal=central_entries(p,m,proposal,round((562-238)*m['mm_per_px'])+4200)
            result=proposal if isinstance(proposal,str) else assemble(p,m,proposal)
            layout,meta=(None,dict(rejection=result)) if isinstance(result,str) else result
            emit(root,f'H4-{n}-{idx}',m,inp,store,layout,hubs=[p.main,p.work],args=args,**meta)


def transfer(root,n):
    """Matched-depth test of 02F families. Archive the least conflicting rejected geometry."""
    from tools.layout_embedding import assemble_layout
    from shapely import LineString
    from shapely.prepared import prep
    depths={23:[13000,14500,16000],63:[19000,21000,23000],154:[30000,32500,35000]}
    with checked(SOURCES[n]) as (_,inp):
        setup(root,n,inp)
        p=Program(inp)
        models=[]
        for mode,depth in product(options(p.n),depths[n]):
            rooms,sides,_,_=compose(p,mode,depth,Random(2029))
            union=union_all(list(rooms.values()))
            layout,miss=assemble_layout(inp,p.info,p.graph,rooms,sides,1200)
            assert not miss
            for axes in [(1,0,0,1),(0,-1,1,0),(-1,0,0,-1),(0,1,-1,0)]:
                g=affine_transform(union,[*axes,0,0])
                models.append((mode,depth,axes,g,layout))
        for key in ['H1','H2','H3','H4','H5']:
            m=trace(key,n,key=='H4' and n==63)
            shell=shape(m['shell'])
            floor=shape(m['floor'])
            domain=prep(floor)
            u,v=shell.bounds[2:]
            # The same placement of the building applies to every tested room arrangement.
            land=p.land.bounds
            if key!='H4':
                m['to_site_mm']=[1,0,0,1,round((land[0]+land[2]-u)/2),round((land[1]+land[3]-v)/2)]
            fits=p.land.covers(affine_transform(shell,m['to_site_mm']))
            trials=[]
            best=None
            for mode,depth,axes,g,layout in models:
                a,b,c,d=g.bounds
                for fx,fy in product([0,.5,1],repeat=2):
                    dx,dy=round(-a+(u-c+a)*fx),round(-b+(v-d+b)*fy)
                    h=translate(g,dx,dy)
                    intrusion=0 if domain.covers(h) else (h-floor).area/1e6
                    matrix=[*axes,dx,dy]
                    trials.append([mode,depth,matrix,intrusion])
                    if best is None or intrusion<best[0]:
                        best=intrusion,mode,depth,matrix,h,layout
            intrusion,mode,d,matrix,h,layout=best
            def points(seq):
                return [list(q) for q in affine_transform(LineString([(x*1000,y*1000) for x,y in seq]),matrix).coords]
            cells={r['id']:points(r['polygon']['exterior']) for r in layout['spaces']}
            doors=[dict(o,segment=points(o['segment'])) for o in layout['openings']]
            assert intrusion>0, 'a fully contained layout requires formal audit'
            dest=root/f'transfer-{key}-{n}'
            dest.mkdir()
            save(dest/'mask.json',m)
            save(dest/'trials.json',trials)
            save(dest/'near.json',dict(rooms=cells,openings=doors))
            summary=dict(input_hash=fingerprint(inp),status='rejected',seed=2029,
                         site_contains_shell=fits,trial_count=len(trials),mode=mode,depth=d,
                         matrix=matrix,outside_floor_m2=intrusion,outer=(h-shell).area/1e6,
                         court=(h & shape(m['court'])).area/1e6,
                         cores=(h & union_all(list(map(shape,m['cores'])))).area/1e6)
            save(dest/'summary.json',summary)
            print(key,n,round(intrusion,2),fits,flush=True)



def h5(root):
    m=trace('H5',17)
    with checked(SOURCES[17]) as (store,inp):
        setup(root,17,inp)
        assert inp==read(BASE/'inputs.json')
        p=make_wing(inp,m)
        log=[]
        # Keep contrasting split families, even when the thin section disconnects.
        cases={(2980,9150,1250,2740,4050,5298,-1,'side'):'H5-step',
               (2980,9150,1250,2740,4200,5298,-1,'side'):'H5-bay',
               (2980,9150,1250,2740,4050,5298,0,'side'):'H5-side',
               (2980,9150,1250,2800,4050,5298,0,'side'):'H5-width',
               (2980,9150,1250,2540,4050,5298,0,'end'):'H5-end',
               (2980,10050,1250,2740,4050,5298,0,'side'):'H5-short'}
        for args in variants():
            pp=build(p,*args)
            if isinstance(pp,str):
                log.append([args,pp])
                continue
            necks=[k for k,g in pp.items() if (k.startswith('topology:') or 'wait' in k)
                   and g.buffer(-601).geom_type!='Polygon']
            log.append([args,'split' if necks else 'screen',necks,sum(g.area for g in pp.values())/1e6])
            if args in cases:
                layout=propose(p,pp,m)
                assert layout and not check_geometry(layout,m,inp)['issues']
                emit(root,cases[args],m,inp,store,layout,hubs=[],args=args)
        save(root/'sections.json',log)






def door_trial(root,source,key):
    """Search the fixed hall interfaces. No change of room geometry or graph."""
    from copy import deepcopy
    from experiments.layout02hb_check import audit_layout, evaluate, seat_pass
    from tools.layout_generation import straight_segments
    from tools.layout_geometry.routes import inner_portal
    src=root/source
    layout=read(src/'floor_layout.json')
    m=read(src/'mask.json')
    rooms={s['id']:Polygon(s['polygon']['exterior']) for s in layout['spaces']}
    n=len(rooms)
    rows=[]
    best=None
    with checked(SOURCES[n]) as (store,inp):
        for d in layout['openings']:
            if key not in (d['from_id'],d['to_id']):
                continue
            i,j=d['from_id'],d['to_id']
            wall=rooms[i].boundary & rooms[j].boundary
            original=d['segment']
            for piece in straight_segments(wall):
                a,b=sorted(piece)
                axis=int(a[0]==b[0])
                lo,hi=round(a[axis]*1000)+50,round(b[axis]*1000)-1250
                if lo>hi:
                    continue
                for x in sorted({round(lo+(hi-lo)*t/16) for t in range(17)}):
                    test=[list(a),list(a)]
                    test[0][axis],test[1][axis]=x/1000,(x+1200)/1000
                    if not all(inner_portal(rooms[k],test,.602) for k in (i,j)):
                        continue
                    d['segment']=test
                    audit=audit_layout(store,layout)
                    if audit['status']!='passed':
                        rows.append([d['id'],test,'audit'])
                        continue
                    u=evaluate(layout,audit)
                    witness=u['rooms'][key]['witness']
                    doors=[o for o in audit['openings'] if key in [o['from_id'],o['to_id']]]
                    if not witness or seat_pass(rooms[key],doors,witness['seats']):
                        rows.append([d['id'],test,'blocked',u['seats']])
                        continue
                    length=sum(r['length_m'] for r in audit['circulation'] if r['kind']=='patient')
                    score=len(u['failures']),-u['seats'],length
                    rows.append([d['id'],test,'free',score])
                    if not best or score<best[0]:
                        best=score,deepcopy(layout),d['id'],original
            d['segment']=original
        assert best
        name=source+'-door'
        emit(root,name,m,inp,store,best[1],hubs=read(src/'result.json')['hubs'],
             prior=source,moved=best[2],original=best[3])
        save(root/name/'doors.json',rows)


def improve(root):
    door_trial(root,'H4-23-1','brief:clinic01_wait:1')
    door_trial(root,'H5-bay','brief:diagnostic_wait:1')


if __name__=='__main__':
    root=ACCEPTANCE/sys.argv[1]
    root.mkdir()
    h5(root)
    for n in [23,63,154]:
        h4(root,n)
        transfer(root,n)
    improve(root)
