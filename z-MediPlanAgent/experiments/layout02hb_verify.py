"""Cross-check archived exports; estimate sensitivity to unmodelled perimeter losses."""
from itertools import combinations
from statistics import mean
import sys

from shapely import Polygon, box, union_all
from shapely.affinity import affine_transform
from shapely.geometry import shape

from experiments.layout02hb_run import ACCEPTANCE, BASE, ROOT, read, save, fingerprint
from experiments.layout02hb_check import seat_pass


def stress(folder,m):
    transform=m['to_site_mm']
    floor=affine_transform(shape(m['floor']),transform)
    layout=read(folder/'floor_layout.json')
    rooms={s['id']:Polygon([(round(1000*x),round(1000*y)) for x,y in s['polygon']['exterior']])
           for s in layout['spaces']}
    assert floor.covers(union_all(list(rooms.values())))
    result={}
    for mm in [25,50,100]:
        safe=floor.buffer(-mm,join_style='mitre')
        cut={k:(g-safe).area/1e6 for k,g in rooms.items() if not safe.covers(g)}
        result[mm]=dict(lost=sum(cut.values()),rooms=cut)
    return result


def verify(root,other=None):
    report=read(root/'verification.json')
    summaries={}
    repeated=[]
    assert len(report)==16
    for key,row in report.items():
        prior=key in ['A','C']
        src=BASE/key if prior else root/key
        d=root/('prior-'+key) if prior else src
        layout=read(src/'floor_layout.json')
        a=read(src/'audit.json')
        q=read(d/'review.json')
        rr=read(src/'routes.json')
        assert fingerprint(layout)==row['hash']
        assert not q['portal_failures']
        if key!='A':
            assert all(v['path'] for v in q['shell_approaches'].values())
        if not prior and other and (other/key/'floor_layout.json').is_file():
            assert row['hash']==fingerprint(read(other/key/'floor_layout.json'))
            assert rr==read(other/key/'routes.json')
            repeated.append(key)
        if key.endswith('-door'):
            before=read(root/key[:-5]/'floor_layout.json')
            assert layout['spaces']==before['spaces']
            changed=[b['id'] for b,c in zip(before['openings'],layout['openings'],strict=True) if b!=c]
            assert changed==[read(d/'result.json')['moved']]
        for k,w in q['waiting'].items():
            if not w['extra']:
                continue
            poly=Polygon(next(r['polygon']['exterior'] for r in layout['spaces'] if r['id']==k))
            seats=w['extra']['seats']
            rects=[box(*b) for b in seats]
            assert all(poly.buffer(1e-7).covers(g) and abs(g.area-.72)<1e-7 for g in rects)
            assert not any((g&h).area>1e-7 for g,h in combinations(rects,2))
            doors=[s for s in a['openings'] if k in [s['from_id'],s['to_id']]]
            assert not seat_pass(poly,doors,seats)
        stats={}
        for kind in row['length']:
            paths=[r for r in rr['routes'] if r['kind']==kind]
            lengths=[r['length']-r['outdoor'] for r in paths]
            stats[kind]=dict(indoor_mean=mean(lengths),indoor_max=max(lengths),
                             whole_mean=mean(r['length'] for r in paths),count=len(paths))
        result=dict(paths=stats)
        if key!='A':
            result['edge_sensitivity']=stress(src,read(src/'mask.json'))
        summaries[key]=result
    assert len(read(root/'transfer.json'))==15
    assert len(read(root/'sections.json'))==945
    for k in ('H5-bay-door','H4-23-1-door','H4-63-1','H4-154-0'):
        assert not report[k]['blocks'] and not report[k]['wait_block']
    save(root/'stress.json',summaries)
    if other:
        save(root/'repeat.json',dict(same_geometry_and_routes=repeated,
                                     unmatched=sorted(set(report)-set(repeated)-{'A','C'})))


if __name__=='__main__':
    verify(ACCEPTANCE/sys.argv[1],ACCEPTANCE/sys.argv[2] if len(sys.argv)>2 else None)
