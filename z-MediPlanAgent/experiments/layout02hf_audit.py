"""Read-only evidence extraction. Only the four allowlisted JSON files cross into generation."""
from collections import Counter
from hashlib import sha256
import csv
import json
from math import dist
from pathlib import Path
from statistics import mean
import sys
import xml.etree.ElementTree as ET

import networkx as nx
from PIL import Image
from shapely import Point, Polygon, box, union_all, get_parts
from shapely.geometry import mapping
from experiments.layout02hb_run import BASE, ACCEPTANCE, read, save, fingerprint


ARCHIVE = Path('../p-平面标注与数据处理/标注试样')
# Survey layer only, read on the upright scan. No internal partitions form the envelope.
OUTER = [(250,541),(735,541),(735,999),(1370,999),(1370,1039),(1447,1039),
         (1545,941),(1755,941),(1791,905),(2400,905),(2400,541),(2844,541),
         (2844,2098),(1784,2098),(1556,1870),(1478,1948),(1478,1968),
         (872,1968),(872,1529),(250,1529)]
ESCALATOR = [(1475,1675),(1646,1501),(1701,1553),(1528,1727)]
COLUMNS = [(1374,1645),(1478,1538),(1605,1413),(1663,1720),(1790,1596)]
# Grid intersections on original JPEG. Millimetres, not relative areas.
SAMPLES = [('F–G',8100,(924,73),(1096,71)),('G–H',8100,(1096,71),(1267,66)),
           ('H–K',8100,(1267,66),(1439,64)),('4–5',7200,(2044,569),(2044,724)),
           ('15–16',7200,(2044,1944),(2044,2098)),('17–18',7200,(2044,2251),(2044,2407))]


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def upright(pt,width=2444):
    return pt[1],width-pt[0]


def table(path,items):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in items for k in row)))
        w.writeheader()
        for row in items:
            w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict,tuple)) else v
                        for k,v in row.items()})


def history(root):
    scans = {}
    inputs = {}
    for n in [19,20]:
        folder, = ARCHIVE.glob(f'{n}_*')
        inputs[str(n)] = {p.name:digest(p) for p in folder.iterdir() if p.is_file()}
    search = [name for items in inputs.values() for name in items if '哈尔滨' in name]
    search += [v for items in inputs.values() for v in items.values()]
    search += ['哈尔滨医科','哈医大','19_哈尔滨','20_哈尔滨']
    for base,pattern in [('experiments','layout02h*.py'),('tests','test_layout02h*.py'),('../docs/layout/layout01-02','Layout02H*.md')]:
        for p in Path(base).glob(pattern):
            if '02hf' in p.name.lower() or '02h-f' in p.name.lower():
                continue
            s = p.read_text('utf8')
            scans[str(p)] = dict(sha256=digest(p),hits=[t for t in search if t in s])
    historical = {}
    for p in sorted((BASE/'boundary').glob('H?.json')):
        b = read(p)
        assert digest(BASE/b['source'])==b['sha256']
        historical[p.stem] = dict(hash=b['sha256'],pixels=b['pixels'],source=b['source'])
    other = read(ACCEPTANCE/'layout02h-e-20261214/transfer71.json')['observation']
    return dict(commit='bc1573c05aaa325f18ce0b77aceb3eed8244a3d6',cases=inputs,
                files=scans,archives=historical,other=other['files'])


def calibrate(samples):
    rows = []
    for label,mm,start,end in samples:
        px = dist(start,end)
        rows.append(dict(axis=label,mm=mm,start=start,end=end,px=px,mm_px=mm/px,
                         direction='X' if abs(start[0]-end[0])>abs(start[1]-end[1]) else 'Y'))
    means = {d:mean(r['mm_px'] for r in rows if r['direction']==d) for d in 'XY'}
    scale = mean(means.values())
    for r in rows:
        r.update(relative_error=r['px']*scale/r['mm']-1)
    if len(rows)<3 or any(abs(r['relative_error'])>.025 for r in rows):
        raise ValueError('dimension chains disagree, stop before metric mode')
    return dict(observations=rows,means=means,mm_px=scale,relative_direction_gap=abs(means['X']-means['Y'])/scale)


def inspect(folder,data):
    with Image.open(folder/data['image']['file']) as img:
        assert img.size==(2444,3260)
        img.load()
    note = (folder/'标注说明.md').read_text('utf-8-sig')
    assert 'area_ratio' in note or '归一化' in note
    xml = ET.parse(folder/'标注.svg').getroot()
    ns = '{http://www.w3.org/2000/svg}'
    groups = {v.attrib['id']:v for v in xml.iter(ns+'g')}
    assert groups['plan'].attrib['transform']=='translate(0 125)'
    spaces = {v['id']:v for v in data['spaces']}
    assert len(spaces)==len(data['spaces'])
    rooms = {}
    for k,row in spaces.items():
        g = groups[k]
        assert g.attrib['data-space-name']==row['name'] and g.attrib['data-space-type']==row['type']
        pts = [upright(pt) for pt in row['polygon_px']]
        other = [tuple(map(float,v.split(','))) for v in g.find(ns+'polygon').attrib['points'].split()]
        assert len(pts)==len(other) and max(dist(a,b) for a,b in zip(pts,other))<.1
        rooms[k] = Polygon(pts)
        assert rooms[k].is_valid and rooms[k].area>0 and box(0,0,3260,2444).covers(rooms[k])
    graph = nx.Graph()
    graph.add_nodes_from(rooms)
    offsets = []
    for r in data['relations']:
        a,b = r['source'],r['target']
        assert b in rooms
        if r['type']=='entrance':
            assert a is None
            circle = groups[r['id']].find(ns+'circle')
            assert dist(upright(r['position_px']),tuple(float(circle.get(t)) for t in ('cx','cy')))<.1
            continue
        assert a in rooms and a!=b
        if r['type']=='access':
            graph.add_edge(a,b)
        else:
            assert r['type'] in ('service','shared_wall') and not r.get('openings')
        for op in r.get('openings',[]):
            g = groups[op['id']]
            c = g.find(ns+'circle')
            assert g.get('data-relation-id')==r['id'] and g.get('data-source')==a and g.get('data-target')==b
            assert c.get('transform')=='matrix(0 -1 1 0 0 2444)'
            assert [float(c.get(t)) for t in ('cx','cy')]==op['position_px']
            pt = upright(op['position_px'])
            offsets.append(dict(id=op['id'],relation=r['id'],point=pt,
                                offset_px=[rooms[k].boundary.distance(Point(pt)) for k in (a,b)]))
    assert len(set(r['id'] for r in data['relations']))==len(data['relations'])
    total = sum(g.area for g in rooms.values())
    union = union_all(list(rooms.values()))
    error = max(abs(g.area/total-spaces[k]['area_ratio']) for k,g in rooms.items())
    assert error<1e-7 and abs(total-union.area)<1e-5
    info = dict(count=len(rooms),levels=Counter(v['level'] for v in spaces.values()),
                types=Counter(v['type'] for v in spaces.values()),scopes=Counter(v['scope'] for v in spaces.values()),
                sum_ratio=sum(v['area_ratio'] for v in spaces.values()),area_px2=total,max_ratio_error=error,
                components=len(list(get_parts(union))),overlap_px2=total-union.area,
                relations=Counter(r['type'] for r in data['relations']),opening_offsets=offsets,
                md_lines=len(note.splitlines()),svg_groups=len(groups),isolated=sorted(nx.isolates(graph)),
                graph_components=sorted(map(len,nx.connected_components(graph)),reverse=True))
    return rooms,info


def boundary(rooms,data,mm):
    shell = Polygon(OUTER)
    cores = {s['id']:rooms[s['id']] for s in data['spaces'] if s['level']=='core_block'}
    fixed = [Polygon(ESCALATOR),*[box(x-9,y-9,x+9,y+9) for x,y in COLUMNS]]
    assert shell.is_valid and all(shell.covers(g) for g in [*cores.values(),*fixed])
    assert not any((g&h).area for g in cores.values() for h in fixed)
    anchors = []
    for r in data['relations']:
        if r['type']!='entrance':
            continue
        point = Point(upright(r['position_px']))
        edge = shell.exterior
        foot = edge.interpolate(edge.project(point))
        if r['target'] in cores:
            # The entrance belongs to a fixed core. Require the projected point on both faces.
            face = cores[r['target']].boundary & edge
            if face.is_empty:
                raise ValueError('core entrance face must be surveyed directly')
        anchors.append(dict(id=r['id'],target=r['target'],observed=list(point.coords[0]),
                            wall=list(foot.coords[0]),offset_px=foot.distance(point)))
    floor = shell-union_all([*cores.values(),*fixed])
    return dict(version='scan-1',mm_px=mm,axes='upright_px',shell=mapping(shell),
                cores={k:mapping(g) for k,g in cores.items()},structure=list(map(mapping,fixed)),
                courts=[],external_voids=mapping(shell.envelope-shell),anchors=anchors,
                gross_px2=shell.area,free_px2=floor.area)


def run(root):
    folder, = ARCHIVE.glob('20_*')
    out = root/'audit'
    out.mkdir()
    h = history(root)
    save(out/'provenance.json',h)
    data = read(folder/'annotation.json')
    rooms,info = inspect(folder,data)
    measures = calibrate(SAMPLES)
    save(out/'audit.json',info)
    save(out/'calibration.json',measures)
    save(out/'reference.json',data)
    site = boundary(rooms,data,measures['mm_px'])
    save(out/'boundary.json',site)
    print(info['levels'],info['relations'],measures['means'],site['gross_px2'],site['free_px2'])


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1])
