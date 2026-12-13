"""Offline 02H-C. Run in a new acceptance directory. Never write to a source store."""
from statistics import mean
import sys

from shapely import Polygon, box, get_parts, union_all, Point
from shapely.affinity import affine_transform
from shapely.geometry import shape

from experiments.layout02hb_run import (ACCEPTANCE, SOURCES, Program, make_wing, trace, read, save, emit,
    checked, setup, fingerprint, door_trial, small, folded, double_court, central_entries, assemble, propose)
from experiments.layout02hb_check import review, seat_pass, audit_layout, evaluate, independent
from experiments.layout02hb_verify import stress
from experiments.layout02hc_use import treatments, wall_rows, project
from experiments.layout02hc_ends import terminal_bays, variants as bay_variants
from experiments.layout02hc_skew import candidate, orientation, variants as bank_variants
from experiments.layout02e_use import network_use

B = ACCEPTANCE/'layout02h-b-verified-20261213'
FINAL = 'H5-aligned'
H4 = {23:'H4-23-1-door',63:'H4-63-1',154:'H4-154-0'}
SELECT = (8950,4220,1400,1499,False,1320,2940)


def snapshot(root,n,inp):
    setup(root,n,inp)
    assert read(B/f'inputs{n}.json') == inp
    assert fingerprint(inp)==read(B/'manifest.json')['inputs'][str(n)]


def courtyard(root):
    m = trace('H5',17)
    with checked(SOURCES[17]) as (store,inp):
        snapshot(root,17,inp)
        p = make_wing(inp,m)
        for key,old in [('H5-before','H5-bay-door'), ('H5-blocked','H5-width')]:
            assert m==read(B/old/'mask.json')
            layout = read(B/old/'floor_layout.json')
            emit(root,key,m,inp,store,layout,hubs=[],prior=old)
            assert read(root/key/'routes.json')==read(B/old/'routes.json')
        log = []
        for change in (False,True):
            for args in bay_variants():
                rooms = terminal_bays(p,*args,change)
                log.append([(*args,change), rooms if isinstance(rooms,str) else 'geometry'])
        save(root/'repartition.json',log)
        first = (8950,4220,1550,1499)
        tests = [('H5-centre',first,0),('H5-west',first,-1),('H5-east',first,1),
                 ('H5-rail',SELECT,-1)]
        for name,args,bias in tests:
            rooms = terminal_bays(p,*args)
            assert isinstance(rooms,dict), rooms
            layout = propose(p,rooms,m,bias)
            emit(root,name,m,inp,store,layout,hubs=[],args=args,bias=bias)
        for name,station in [('H5-treatment',False),(FINAL,True)]:
            trial = project(layout,m,station)
            changed = [d['id'] for d,e in zip(trial['openings'],layout['openings'],strict=True) if d!=e]
            emit(root,name,m,inp,store,trial,hubs=[],prior='H5-rail',changed=changed)
        assert read(root/FINAL/'floor_layout.json')['spaces']==layout['spaces']


def paired(root):
    with checked(SOURCES[23]) as (store,inp):
        snapshot(root,23,inp)
        p = Program(inp)
        m = orientation(p,trace('H1',23))
        log = []
        accepted = []
        for args in bank_variants():
            out = candidate(p,m,args)
            if isinstance(out,str):
                log.append(dict(args=args,stop=out))
                continue
            layout,meta = out
            row = dict(args=args,hash=fingerprint(layout))
            log.append(row)
            review_geom = independent(layout,m,inp)
            audit = audit_layout(store,layout)
            row.update(geometry=review_geom['issues'],audit=audit['status'])
            if row['geometry'] or row['audit']!='passed':
                row.update(stop='geometry or approach',layout=layout,
                           issues=[q for q in audit['issues'] if q['severity']=='error'])
                continue
            usage = evaluate(layout,audit)
            network = network_use(layout,audit)
            rooms = {s['id']:Polygon(s['polygon']['exterior']) for s in layout['spaces']}
            blocked = []
            for g in p.groups:
                doors = [d for d in audit['openings'] if g.gate in (d['from_id'],d['to_id'])]
                seats = (usage['rooms'][g.gate]['witness'] or {}).get('seats',[])
                blocked.extend(seat_pass(rooms[g.gate],doors,seats))
            row.update(seats=usage['seats'],failures=usage['failures'],blocked=network['blocked'],
                       after_seats=blocked)
            if row['failures'] or blocked or network['blocked']:
                row.update(stop='use',layout=layout)
                continue
            long = max(r['length']-r['outdoor'] for r in network['routes'])
            # First seat count, then the smaller of the two corridor widths, then longest trip.
            score = (-usage['seats'],-min(args[1:3]),long)
            row.update(stop='valid',score=score)
            accepted.append((score,args,layout,meta))
        save(root/'bank_search.json',log)
        assert accepted
        _,args,layout,meta = min(accepted,key=lambda x:x[:2])
        emit(root,'H1-pair',m,inp,store,layout,hubs=[p.main,p.work],args=args,**meta)


def regress(root):
    for n,ref in H4.items():
        m = trace('H4',n,n==63)
        with checked(SOURCES[n]) as (store,inp):
            snapshot(root,n,inp)
            p = Program(inp)
            name = ref.removesuffix('-door')
            args = read(B/name/'result.json')['args']
            sections = {23:small,63:folded,154:double_court}[n](p,m,*args)
            if n==154:
                sections = central_entries(p,m,sections,round(324*m['mm_per_px'])+4200)
            layout,meta = assemble(p,m,sections)
            emit(root,name,m,inp,store,layout,hubs=[p.main,p.work],args=args,**meta)
        if n==23:
            door_trial(root,name,'brief:clinic01_wait:1')
        assert read(root/ref/'floor_layout.json')==read(B/ref/'floor_layout.json')
        assert read(root/ref/'routes.json')==read(B/ref/'routes.json')


def supplement(folder,rec):
    from itertools import combinations
    m = read(folder/'mask.json')
    layout = read(folder/'floor_layout.json')
    audit = read(folder/'audit.json')
    rev = read(folder/'review.json')
    checks = read(folder/'result.json')['metrics']
    assert not rev['portal_failures'] and all(z['path'] for z in rev['shell_approaches'].values())
    assert checks['room_area_targets']==checks['room_targets_within_1pct']
    assert checks['assigned_target_pairs_total']==checks['assigned_target_pairs_reached']
    rooms = {r['id']:Polygon(r['polygon']['exterior']) for r in layout['spaces']}
    floor = affine_transform(shape(m['floor']),m['to_site_mm'])
    occupied = union_all([Polygon([(round(x*1000),round(y*1000)) for x,y in g.exterior.coords])
                          for g in rooms.values()])
    rest = floor-occupied
    residual = [dict(area=g.area/1e6,bounds=g.bounds,no_1200_disc=g.buffer(-600).is_empty)
                for g in get_parts(rest) if g.area>0]
    narrow = sum(r['area'] for r in residual if r['no_1200_disc'])
    plus = dict(residual=residual,stress=stress(folder,m),beds={},rows={})
    if rec['n']==17:
        plus['beds'] = treatments(layout,m)
    for key,old in rev['waiting'].items():
        if not old['extra']:
            continue
        poly = rooms[key]
        doors = [d for d in audit['openings'] if key in (d['from_id'],d['to_id'])]
        alt = wall_rows(poly,doors,audit,key)
        revised = max((alt,old['extra']),key=lambda a:len(a['seats']))
        seats = [box(*g) for g in revised['seats']]
        assert all(poly.buffer(1e-7).covers(g) and abs(g.area-.72)<1e-7 for g in seats)
        assert not any((a&b).area>1e-7 for a,b in combinations(seats,2))
        assert not seat_pass(poly,doors,revised['seats'])
        surface = poly-union_all(seats)
        assert all(surface.contains(Point(q)) and surface.boundary.distance(Point(q))>=.60
                   for q in revised['stands'])
        plus['rows'][key] = dict(wall=alt,selected=revised)
    routes = read(folder/'routes.json')['routes']
    internal = {k:mean(r['length']-r['outdoor'] for r in routes if r['kind']==k)
                for k in sorted(set(r['kind'] for r in routes))}
    rec.update(residual=rev['residual'],narrow=narrow,indoor=internal,
               combined=sum(len(v['selected']['seats']) for v in plus['rows'].values()),
               paired=sum(v['passed'] for v in plus['beds'].values()),lost100=plus['stress'][100]['lost'])
    save(folder/'supplement.json',plus)


def verify(root, other=None):
    table = {}
    for folder in sorted(root.glob('H*')):
        if not (folder/'floor_layout.json').is_file():
            continue
        n = len(read(folder/'floor_layout.json')['spaces'])
        with checked(SOURCES[n]) as (store,inp):
            snapshot(root,n,inp)
            expected = orientation(Program(inp),trace('H1',23)) if folder.name=='H1-pair' else None
            row = review(root,folder,inp,store,expected_mask=expected)
            supplement(folder,row)
            name = folder.name
            table[name] = row
            if name in [*H4.values(),'H1-pair',FINAL]:
                assert not row['blocks'] and not row['wait_block']
            if other:
                for f in ['floor_layout.json','routes.json','review.json','supplement.json']:
                    assert read(folder/f)==read(other/name/f),(name,f)
            save(root/'verification.json',table)
            print(name,row['passed'],row['seats'],row['additional'],row['combined'],flush=True)
    assert len(table)==13
    assert table['H5-before']['passed']==9 and table['H5-blocked']['blocks']
    assert table[FINAL]['passed']==10 and table[FINAL]['paired']==2
    assert table['H1-pair']['passed']==15 and table['H4-23-1']['wait_block']
    assert table[FINAL]['additional']>=25 and table[FINAL]['seats']>=18
    if other:
        save(root/'repeat.json',dict(compared=other.name,matched=sorted(table)))


def run(root,other=None):
    from experiments.layout02hc_diagnose import diagnose
    root.mkdir()
    courtyard(root)
    paired(root)
    regress(root)
    diagnose(root)
    verify(root,other)


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1], ACCEPTANCE/sys.argv[2] if len(sys.argv)>2 else None)
