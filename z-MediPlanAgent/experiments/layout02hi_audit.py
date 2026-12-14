"""Scan-side survey only. No movable shape or opening coordinate in construction input."""
from collections import Counter
from itertools import combinations,pairwise
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image
from shapely import Point,Polygon,LineString,union_all
from shapely.geometry import mapping
import networkx as nx
from experiments.layout02hf_audit import ARCHIVE,ACCEPTANCE,read,save,digest,table
from experiments.layout02hf_inputs import strip,validate
from experiments.layout02hg_audit import snapshot

# Native scan, no rotation, subject building only. Outer covered approach excluded.
OUTLINE=[(727,538),(800,528),(862,508),(918,486),(972,462),(1031,426),(1083,388),(1127,350),(1158,316),(1196,280),(1245,247),(1393,175),(1473,145),(1552,131),(1583,324),(1633,317),(1707,317),(1759,324),(1792,131),(1850,142),(1944,173),(2032,212),(2104,258),(2184,334),(2313,334),(2365,293),(2467.24,293),(2467.24,1921),(2033,1921),(2033,2119),(1306.92,2119),(1306.92,1920.16),(1129,1920.16),(1129,2119),(727,2119)]
GARDENS={'S048':'中央医疗街北侧梯形绿化，固定开放景观，顶盖不明',
 'S066':'急诊内院，七点折线沿弧形翼收分，固定庭院',
 'S153':'双扶梯间的树池及绿化，固定开放景观，不假定为露天庭院',
 'S173':'西南诊疗排之间的狭长内院，固定庭院',
 'S209':'儿科诊疗排与楼梯之间的内院，固定庭院',
 'S236':'中央医疗街南侧梯形绿化，固定开放景观，顶盖不明'}
# Only one direction has legible chain marks. These are sensitivity assumptions.
SCALE=62.0


def category(r,index):
    if r['type']!='access':
        return r['type']
    if r.get('openings'):
        return 'located'
    if all(index[r[k]]['level']=='open_space' for k in ('source','target')):
        return 'open continuity'
    if r['id']=='R091':
        return 'opening unresolved'
    return 'conceptual access'


def project(shell,pt):
    choices=[]
    for a,b in pairwise(shell.exterior.coords):
        seg=LineString([a,b])
        margin=700/SCALE
        if seg.length<2*margin:
            continue
        q=seg.interpolate(max(margin,min(seg.length-margin,seg.project(pt))))
        choices.append((pt.distance(q),q))
    return min(choices,key=lambda t:t[0])


def history(root,src):
    hashes={p.name:digest(p) for p in src.iterdir() if p.is_file()}
    words=['深圳大学学府','09_深圳','学府医院',*hashes.values()]
    hits={}
    for f in read(root/'freeze.json')['files']:
        if ('layout02h' in f.lower() and Path(f).suffix in ('.py','.md')):
            text=Path(f).read_text('utf-8-sig')
            hits[f]=[w for w in words if w in text]
    save(root/'audit/provenance.json',dict(originals=hashes,prior_search=hits,
         prior_boundaries=read(ACCEPTANCE/'layout02h-f-20261214/audit/provenance.json')['archives']))
    return hashes


def audit(root):
    src,=ARCHIVE.glob('09_*')
    out=root/'audit'
    out.mkdir(exist_ok=True)
    hashes=history(root,src)
    d=read(src/'annotation.json')
    note=(src/'标注说明.md').read_text('utf-8-sig')
    assert 'S159' in note and 'S008' in note
    with Image.open(src/d['image']['file']) as image:
        image.load()
        assert image.size==(3260,2444)
    svg=ET.parse(src/'标注.svg')
    ids={x.get('id'):x for x in svg.iter() if x.get('id')}
    assert ids['plan'].get('transform')=='translate(0 125)'
    info={s['id']:s for s in d['spaces']}
    assert len(info)==len(d['spaces'])==237
    P={}
    for k,s in info.items():
        t=ids[k]
        assert s['name'] and t.get('data-space-type')==s['type'] and t.get('data-space-name')==s['name']
        coords=[tuple(map(float,a.split(','))) for a in t.find('{*}polygon').get('points').split()]
        g=Polygon(s['polygon_px'])
        assert g.is_valid and g.area>0 and g.equals(Polygon(coords))
        P[k]=g
    total=sum(g.area for k,g in P.items() if k not in GARDENS)
    error=max(abs(g.area/total-info[k]['area_ratio']) for k,g in P.items() if k not in GARDENS)
    assert error<1e-7
    overlap=[dict(a=a,b=b,px2=(P[a]&P[b]).area) for a,b in combinations(P,2) if P[a].intersects(P[b])
             and (P[a]&P[b]).area>1e-8]
    table(out/'overlap.csv',overlap)
    shell=Polygon(OUTLINE)
    cores={k:g for k,g in P.items() if info[k]['level']=='core_block'}
    fixed=[*cores.values(),*[P[k] for k in GARDENS]]
    assert shell.is_valid and all(shell.covers(g) for g in fixed)
    assert abs(sum(g.area for g in fixed)-union_all(fixed).area)<1e-5
    graph=nx.Graph()
    graph.add_nodes_from(info)
    anchors,points,rows=[],[],[]
    for e in d['relations']:
        a,b=e['source'],e['target']
        assert b in P and (a in P if e['type']!='entrance' else a is None)
        if e['type']=='access':
            graph.add_edge(a,b)
        rows.append(dict(id=e['id'],source=a,target=b,category=category(e,info),
                         point_count=len(e.get('openings',[]))))
        for o in [e] if a is None else e.get('openings',[]):
            item=ids[o['id']]
            dot=item.find('{*}circle')
            assert [float(dot.get(v)) for v in ('cx','cy')]==o['position_px']
            pt=Point(o['position_px'])
            if a is None:
                dist,pos=project(shell,pt)
                anchors.append(dict(id=e['id'],target=b,observed=o['position_px'],
                               wall=list(pos.coords[0]),offset_px=dist))
            else:
                assert [item.get('data-'+v) for v in ('relation-id','source','target','kind')]==[
                    e['id'],a,b,o['kind']]
                points.append(dict(id=o['id'],kind=o['kind'],relation=e['id'],point=o['position_px'],
                    offset_px=[P[k].boundary.distance(pt) for k in [a,b]]))
    assert len(rows)==len({e['id'] for e in rows})==317
    assert len(points)==len({e['id'] for e in points})==280
    iso=sorted(nx.isolates(graph))
    assert set(GARDENS)<=set(iso)
    table(out/'isolates.csv',[dict(id=k,name=info[k]['name'],scope=info[k]['scope'],
           reason=GARDENS.get(k,'管井，检修接口未定位' if info[k]['type']=='building_services'
                              else '辅助用房，未证实人员通行边')) for k in iso])
    table(out/'landscape.csv',[dict(id=k,role=v,vertices=len(info[k]['polygon_px']),area_px2=P[k].area,
          rectangular=P[k].equals(P[k].envelope)) for k,v in GARDENS.items()])
    site=dict(version='I-scan-1',axes='native xy px, normalized only, 62 artificial units per pixel',
              mm_px=SCALE,shell=mapping(shell),cores={k:mapping(g) for k,g in cores.items()},structure=[],
              courts=[dict(mapping(P[k]),id=k,name=info[k]['name']) for k in GARDENS],
              external_voids=mapping(shell.envelope-shell),anchors=anchors,gross_px2=shell.area,
              free_px2=(shell-union_all(fixed)).area)
    report=dict(sources=hashes,svg_ids=len(ids),levels=Counter(s['level'] for s in info.values()),
        scopes=Counter(s['scope'] for s in info.values()),indoor_px2=total,max_ratio_error=error,
        ratio_sum=sum(s.get('area_ratio',0) for s in info.values()),overlap_px2=sum(t['px2'] for t in overlap),
        outside_px2={k:(g-shell).area for k,g in P.items() if not shell.covers(g)},
        components=sorted(map(len,nx.connected_components(graph)),reverse=True),
        isolated=iso,relations=Counter(t['category'] for t in rows),openings=Counter(t['kind'] for t in points))
    probes=[]
    for a,b in [(95,194),(292,390),(487,585),(1245,1342),(1439,1535),(1632,1729)]:
        probes.append(dict(axis='Y',start=[2870,a],end=[2870,b],pixels=b-a,
                           tentative_mm=6000,conditional_ratio=6000/(b-a),residual=(b-a)*SCALE/6000-1))
    save(out/'calibration.json',dict(verified=False,mm_per_px=None,X=[],Y=probes,
        reason='Single partly legible chain. No second direction for independent validation.',
        normalized_units_per_px=SCALE))
    for k,v in [('audit',report),('boundary',site),('reference',d)]:
        save(out/(k+'.json'),v)
    for key,items in [('points',points),('anchors',anchors),('evidence',rows),('relations',d['relations'])]:
        table(out/(key+'.csv'),items)
    records=strip(d|dict(spaces=[s for s in info.values() if s['level']!='landscape']),site)
    records['brief']['area_basis']='Normalized ONLY. area_px2 authoritative. area_m2 is legacy solver storage, not a survey.'
    sig=validate(records)
    folder=root/'blind'
    folder.mkdir()
    for k,v in records.items():
        save(folder/f'{k}.json',v)
    table(root/'brief.csv',[{k:v for k,v in s.items() if k!='polygon_px'} |
          dict(area_px2=P[s['id']].area,fixed=s['id'] in cores or s['id'] in GARDENS) for s in d['spaces']])
    table(root/'categories.csv',[dict(source=k,layout=v,status='exact' if v else 'unmapped')
            for k,v in (records['semantics']|{'landscape':'fixed landscaping'}).items()])
    save(root/'input_hashes.json',dict(combined=sig,hashes={p.name:digest(p) for p in folder.iterdir()}))
    snapshot(root)
    print(report,anchors,sig)


if __name__=='__main__':
    audit(ACCEPTANCE/sys.argv[1])
