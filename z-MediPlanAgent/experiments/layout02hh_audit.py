"""Survey-only image measurements. No movable coordinates enter the placement records."""
from collections import Counter
from copy import deepcopy
import sys
import xml.etree.ElementTree as ET
from PIL import Image
import networkx as nx
from shapely import Polygon,Point,union_all
from shapely.geometry import mapping
from experiments.layout02hf_audit import ARCHIVE,ACCEPTANCE,digest,read,save,table,calibrate
from experiments.layout02hf_inputs import strip,validate
from experiments.layout02hg_audit import snapshot

# Measured scan chains. X and Y refer to the unrotated JPEG.
CHAINS=[('X1',15000,(948,110),(1186,110)),('X2',15000,(1304,116),(1542,116)),
        ('X3',15000,(1661,114),(1901,114)),('Y1',15000,(2197,1063),(2197,1305)),
        ('Y2',15000,(2203,1426),(2203,1673)),('Y3',15000,(2211,1796),(2211,2041))]
# Exterior survey in raw pixels. Keep the entrance arc as a broken line, excluding canopies.
EDGE=[(600,158),(738,158),(738,279),(824,279),(824,401),(831,401),
      (831,912),(850,912),(850,1046),(827,1046),(827,1176),(936,1176),
      (936,1057),(1436,1057),(1436,1060),(2040,1060),(2040,1346),
      (2078,1346),(2078,1397),(2054,1397),(2054,1703),(2090,1703),(2090,1769),
      (2054,1769),(2054,2073),(2085,2073),(2085,2130),(2056,2130),
      (2056,2445),(2090,2445),(2090,2510),(2058,2510),(2058,2790),
      (1425,2790),(1425,2014),(1390,2067),(1347,2111),(1302,2141),
      (1248,2165),(1205,2175),(1154,2175),(1092,2160),(1039,2134),
      (989,2095),(950,2043),(925,1981),(925,1926),(322,1926),(322,1040),
      (352,1040),(352,998),(456,998),(456,1040),(475,1040),(475,280),(600,280)]


def upright(t):
    return [t[1],2444-t[0]]


def label(e,records):
    if e['type']!='access':
        return e['type'],''
    if e.get('openings'):
        return 'located',','.join(o['kind'] for o in e['openings'])
    a,b=[records[e[z]] for z in ('source','target')]
    if a['level']==b['level']=='open_space':
        return 'open continuity','相邻开放区，说明记载连续地面'
    if e['id']=='R204':
        return 'open continuity','说明记载药房内部连续支段'
    if e['id'] in ('R205','R206','R202') or any(
            s['level'] in ('semi_open_space','core_block') for s in [a,b]):
        return 'conceptual access','前区、半墙或整组核心，仅有概念连接'
    return 'opening unresolved','标注未说明具体开口位置'


def audit(root, revision=3):
    src,=ARCHIVE.glob('13_*')
    out=root/'audit'
    out.mkdir(exist_ok=True)
    data=read(src/'annotation.json')
    note=(src/'标注说明.md').read_text('utf-8-sig')
    assert '绿化不参与' in note and '181' in note
    xml=ET.parse(src/'标注.svg')
    with Image.open(src/data['image']['file']) as im:
        im.load()
        assert im.size==(2444,3260)
    svg={x.get('id'):x for x in xml.iter() if x.get('id')}
    assert svg['plan'].get('transform')=='translate(0 122.2)'
    records={s['id']:s for s in data['spaces']}
    assert len(records)==len(data['spaces'])==200
    polys={}
    for k,s in records.items():
        g=svg[k]
        assert s['name'] and g.get('data-space-name')==s['name'] and g.get('data-space-type')==s['type']
        pts=[tuple(map(float,t.split(','))) for t in g.find('{*}polygon').get('points').split()]
        assert Polygon(pts).equals(Polygon(s['polygon_px']))
        polys[k]=Polygon([upright(v) for v in pts])
        assert polys[k].area>0 and polys[k].is_valid
    courts={k:g for k,g in polys.items() if records[k]['level']=='landscape'}
    cores={k:g for k,g in polys.items() if records[k]['level']=='core_block'}
    net=sum(g.area for k,g in polys.items() if k not in courts)
    ratio=max(abs(g.area/net-records[k]['area_ratio']) for k,g in polys.items() if k not in courts)
    overlap=sum(g.area for g in polys.values())-union_all(list(polys.values())).area
    assert ratio<1e-7 and overlap<1e-6
    shell=Polygon(list(map(upright,EDGE)))
    assert shell.is_valid and all(shell.covers(g) for g in [*cores.values(),*courts.values()])
    cal=calibrate(CHAINS)
    graph=nx.Graph()
    graph.add_nodes_from(records)
    anchors,points,rows=[],[],[]
    for e in data['relations']:
        a,b=e['source'],e['target']
        assert b in records and (a in records if e['type']!='entrance' else a is None)
        if e['type']=='access':
            graph.add_edge(a,b)
        category,reason=label(e,records)
        rows.append(dict(id=e['id'],source=a,target=b,category=category,
                         point_count=len(e.get('openings',[])),reason=reason))
        for o in e.get('openings',[]) if a else [e]:
            t=svg[o['id']]
            c=t.find('{*}circle')
            assert [float(c.get(v)) for v in ['cx','cy']]==o['position_px']
            pt=Point(upright(o['position_px']))
            if a:
                assert [t.get('data-'+z) for z in ['relation-id','source','target','kind']]==[e['id'],a,b,o['kind']]
                points.append(dict(id=o['id'],kind=o['kind'],relation=e['id'],point=o['position_px'],
                                   offset_px=[polys[k].boundary.distance(pt) for k in [a,b]]))
            else:
                wall=shell.boundary if b not in cores else shell.boundary & cores[b].boundary
                pos=wall.interpolate(wall.project(pt))
                if revision>=2 and e['id']=='E006':
                    pos=Point(998,2040)  # outer vestibule centre, survey revision
                if b in cores:
                    lines=[x for x in getattr(wall,'geoms',[wall]) if x.length>=1200/cal['mm_px']]
                    line=min(lines,key=lambda x:x.distance(pt))
                    margin=(650 if revision>=3 else 601)/cal['mm_px']
                    pos=line.interpolate(min(line.length-margin,max(margin,line.project(pt))))
                anchors.append(dict(id=e['id'],target=b,observed=list(pt.coords[0]),
                                    wall=list(pos.coords[0]),offset_px=pos.distance(pt)))
    assert len({r['id'] for r in rows})==len(rows)==210
    assert len({r['id'] for r in points})==len(points)==181
    free=shell-union_all([*cores.values(),*courts.values()])
    site=dict(version=f'H-survey-{revision}',mm_px=cal['mm_px'],axes='upright (y,2444-x)',shell=mapping(shell),
              cores={k:mapping(g) for k,g in cores.items()},structure=[],
              courts=[dict(mapping(g),id=k,name=records[k]['name']) for k,g in courts.items()],
              external_voids=mapping(shell.envelope-shell),anchors=anchors,
              gross_px2=shell.area,free_px2=free.area)
    iso=sorted(nx.isolates(graph))
    assert set(courts)<=set(iso)
    report=dict(sources={f.name:digest(f) for f in src.iterdir() if f.is_file()},svg_ids=len(svg),
                levels=Counter(s['level'] for s in records.values()),scopes=Counter(s['scope'] for s in records.values()),
                indoor_area_px2=net,ratio_sum=sum(s.get('area_ratio',0) for s in records.values()),
                ratio_error=ratio,overlap_px2=overlap,components=sorted(map(len,nx.connected_components(graph)),reverse=True),
                isolated=iso,relations=Counter(t['category'] for t in rows),openings=Counter(t['kind'] for t in points),
                outside_px2={k:(g-shell).area for k,g in polys.items() if not shell.covers(g)})
    save(out/'audit.json',report)
    save(out/'calibration.json',cal)
    save(out/'boundary.json',site)
    save(out/'reference.json',data)
    table(out/'points.csv',points)
    table(out/'anchors.csv',anchors)
    table(out/'evidence.csv',rows)
    table(out/'relations.csv',data['relations'])
    table(out/'isolates.csv',[dict(id=k,name=records[k]['name'],reason=(
        '固定绿化庭院，不参与室内通行' if k in courts else '说明明列内部进出证据不足，保留无边状态')) for k in iso])
    # Frozen F/G represent fixed open-to-sky courts in site, not as occupiable rooms.
    inside=deepcopy(data)
    inside['spaces']=[s for s in inside['spaces'] if s['id'] not in courts]
    blind=strip(inside,site)
    sig=validate(blind)
    folder=root/'blind'
    folder.mkdir()
    for k,v in blind.items():
        save(folder/f'{k}.json',v)
    table(root/'brief.csv',[{k:v for k,v in s.items() if k!='polygon_px'} |
         dict(area_px2=polys[s['id']].area,area_m2=polys[s['id']].area*(cal['mm_px']/1000)**2,
              fixed=s['id'] in cores or s['id'] in courts) for s in data['spaces']])
    table(root/'categories.csv',[dict(source=k,layout=v,status='exact' if v else 'unmapped')
            for k,v in (blind['semantics']|{'landscape':'site.courts'}).items()])
    save(root/'input_hashes.json',dict(combined=sig,hashes={p.name:digest(p) for p in folder.iterdir()}))
    snapshot(root)
    print(report,cal['mm_px'],sig)


if __name__=='__main__':
    audit(ACCEPTANCE/sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else 3)
