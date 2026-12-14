"""Audit the same export after a one-edge corridor reconciliation. No new layout search."""
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from time import perf_counter
import sys

from shapely import box, union_all
from shapely.affinity import affine_transform
from shapely.geometry import shape

from experiments.layout02he_run import (ACCEPTANCE, Program, checked, SOURCES, read, save,
    fingerprint, emit, audit_candidate, compare, choose, export)
from experiments.layout02he_geometry import budget, recover


def reconcile(cells,p,allocation,job):
    """Close the unusable sliver along the far leg of each public return up to the work rail."""
    result = cells.copy()
    s = allocation['site']
    strips = []
    for i,wing in enumerate(s['wings']):
        bank = allocation['selected']['arms'][i]
        sections = [allocation['profiles'][k][i]['row'] for k in bank]
        side = sections[-1]['depth']+job['work']+job['main']
        limit = wing['limit']-job['work']
        bottom = wing['toe']+sum(q['width'] for q in sections)
        # The bridge ends at the first point where its full width no longer spans the seam.
        seam = allocation['selected']['cut']['x']
        levels = [y for x,y in cells[p.main].exterior.coords if wing['toe']<y<bottom]
        from shapely import LineString
        line = LineString([(seam,wing['toe']),(seam,bottom)])
        bridge_end = (line & cells[p.main]).bounds[3]
        if not levels or not 0<limit-side<1200 or not bridge_end<bottom:
            raise ValueError('not a residual strip')
        strip = box(side,bridge_end,limit,bottom)
        if i:
            strip = affine_transform(strip,[-1,0,0,1,s['width'],0])
        assert not (strip & union_all(list(cells.values()))).area
        assert (strip.boundary & cells[p.work].boundary).length>=1200
        strips.append(strip)
    result[p.main] = union_all([cells[p.main],*strips]).simplify(0)
    assert result[p.main].geom_type=='Polygon' and not result[p.main].interiors
    return result,[dict(bounds=g.bounds,added_m2=g.area/1e6) for g in strips]


def resume(root):
    """Only read already materialised candidates, including those interrupted during budget comparison."""
    with checked(SOURCES[63]) as (store,inp):
        p = Program(inp)
        for name,job in read(root/'schedule.json')['tasks']:
            f = root/name
            m = read(f/'mask.json')
            r = read(f/'result.json')
            if r.get('rejection'):
                continue
            layout = read(f/'floor_layout.json')
            alloc = read(f/'zones.json')
            cells = {k:shape(g) for k,g in read(f/'local_mm.json').items()}
            back = recover(layout,m)
            assert all(back[k].equals(g) for k,g in cells.items())
            first = budget(p,m,alloc['selected'],cells)
            assert first==budget(p,m,alloc['selected'],back)
            save(f/'integer_budget.json',first)
            if (f/'evaluation.json').exists():
                continue
            start = perf_counter()
            q = audit_candidate(root,name,inp,store,m,False)
            q.update(name=name,args=job,review_s=perf_counter()-start,
                     audit_s=r['audit_s'],use_s=r['use_s'],partition=alloc['selected'],
                     input_hash=fingerprint(inp),mask_hash=fingerprint(m),resumed=True)
            save(f/'evaluation.json',q)
    return compare(root)


def edit(root,name,job):
    origin = root/name
    out = root/'aligned'
    original = read(origin/'evaluation.json')
    if original['hard']:
        return original
    t = perf_counter()
    with checked(SOURCES[63]) as (store,inp):
        p = Program(inp)
        m = read(origin/'mask.json')
        alloc = read(origin/'zones.json')
        layout = read(origin/'floor_layout.json')
        old = recover(layout,m)
        cells,strips = reconcile(old,p,alloc,job)
        budgeted = budget(p,m,alloc['selected'],cells)
        assert not budgeted['errors']
        adjusted = deepcopy(layout)
        primary, = [s for s in adjusted['spaces'] if s['id']==p.main]
        poly = affine_transform(cells[p.main],m['to_site_mm'])
        primary['polygon']['exterior'] = [[x/1000,y/1000] for x,y in list(poly.exterior.coords)[:-1]]
        emit(out,name,m,inp,store,adjusted,hubs=[p.main,p.work],args=job,
             original=original['hash'],strips=strips)
        folder = out/name
        actual = read(folder/'floor_layout.json')
        assert actual['openings']==layout['openings']
        assert [s['id'] for s,r in zip(actual['spaces'],layout['spaces'],strict=True) if s!=r]==[p.main]
        assert budgeted==budget(p,m,alloc['selected'],recover(actual,m))
        save(folder/'budget.json',budgeted)
    with checked(SOURCES[63]) as (store,inp):
        q = audit_candidate(out,name,inp,store,m,False)
    q.update(name=name,args=job,original=original['hash'],partition=alloc['selected'],
             strips=strips,elapsed_s=perf_counter()-t,input_hash=fingerprint(inp),mask_hash=fingerprint(m))
    save(folder/'evaluation.json',q)
    return q


def finalise(root):
    out = root/'aligned'
    base = read(root/'evaluation.json')
    rows = [base['A1']]
    for k,v in base.items():
        if k!='A1':
            r = v if v['hard'] else read(out/k/'evaluation.json')
            assert r['args']==v['args'] and r['partition']==v['partition']
            rows.append(r)
    result = {arm:choose([v for v in rows if v['name'].startswith(arm)],rows[0]) for arm in 'ABC'}
    save(out/'selection.json',result)
    export(out,rows)
    print(result,flush=True)
    return result


def align(root):
    resume(root)
    (root/'aligned').mkdir()
    tasks = read(root/'schedule.json')['tasks']
    with ProcessPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(edit,root,name,job) for name,job in tasks]
        for future in futures:
            row = future.result()
            print(row['name'],row['hard'],row.get('groups'),flush=True)
    return finalise(root)


if __name__=='__main__':
    align(ACCEPTANCE/sys.argv[1])
