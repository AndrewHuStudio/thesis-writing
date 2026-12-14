"""Survey layer. Only derived brief, topology and fixed site data cross the generation boundary."""
from collections import Counter
from math import dist
from pathlib import Path
import sqlite3
import sys
import xml.etree.ElementTree as ET

from PIL import Image
import networkx as nx
from shapely import Polygon,Point,union_all
from shapely.geometry import mapping

from experiments.layout02hf_audit import ARCHIVE, ACCEPTANCE, digest, read, save, table, calibrate
from experiments.layout02hf_inputs import build

# Scan pixel coordinates, +y down.  The two lateral notches are exterior ground.
TRACE = [(684,482),(1730,482),(1730,708),(2311,708),(2311,1860),
         (1426,1860),(1426,2775),(941,2775),(941,2655),(538,2655),
         (538,2540),(684,2540),(684,2397),(637,2397),(637,2084),
         (684,2084),(684,1860),(538,1860),(538,1707),(151,1707),
         (151,708),(684,708)]
SAMPLES = [('10-11',6600,(274,268),(399,268)),('22-23',6600,(2021,268),(2151,268)),
           ('X-W',12000,(110,488),(110,717)),('W-V',5100+2700,(110,717),(110,866)),
           ('U-T',7200,(110,935),(110,1074))]


def classify(r,records):
    if r['type']!='access':
        return r['type']
    if r.get('openings'):
        return 'located'
    a,b = (records[r[k]] for k in ('source','target'))
    levels = {a['level'],b['level']}
    if levels=={'open_space'}:
        return 'open continuity'
    if 'core_block' in levels or 'semi_open_space' in levels or (
            r['id'] in {'R191','R192'} or any(s['type']=='vestibule' for s in [a,b])):
        return 'conceptual access'
    return 'opening unresolved'


def examine(folder):
    src = read(folder/'annotation.json')
    doc = (folder/'标注说明.md').read_text('utf-8-sig')
    assert 'S050' in doc and 'S061' in doc and '120' in doc
    with Image.open(folder/src['image']['file']) as im:
        im.load()
        assert im.size==(2444,3260)
    xml = ET.parse(folder/'标注.svg').getroot()
    ids = {g.attrib['id']:g for g in xml.iter() if g.get('id')}
    assert ids['plan'].get('transform')=='translate(0 122.2)'
    records = {s['id']:s for s in src['spaces']}
    assert len(records)==len(src['spaces'])
    polys = {}
    for k,s in records.items():
        g = ids[k]
        assert s['name'] and g.get('data-space-name')==s['name'] and g.get('data-space-type')==s['type']
        points = [tuple(map(float,p.split(','))) for p in g.find('{*}polygon').get('points').split()]
        assert Polygon(points).equals(Polygon(s['polygon_px']))
        polys[k] = Polygon(points)
        assert polys[k].area>0 and polys[k].is_valid
    area = sum(t.area for t in polys.values())
    ratio = max(abs(s['area_ratio']-polys[k].area/area) for k,s in records.items())
    overlaps = area-union_all(list(polys.values())).area
    assert ratio<1e-7 and overlaps<1e-6
    entries,openings,rows = [],[],[]
    graph = nx.Graph()
    graph.add_nodes_from(records)
    for r in src['relations']:
        a,b = r['source'],r['target']
        assert b in records and (a in records if r['type']!='entrance' else a is None)
        if r['type']=='access':
            graph.add_edge(a,b)
        if r['type']=='entrance':
            entries.append(r)
        rows.append(dict(id=r['id'],source=a,target=b,category=classify(r,records),
                         point_count=len(r.get('openings',[]))))
        for o in [r] if r['type']=='entrance' else r.get('openings',[]):
            g = ids[o['id']]
            c = g.find('{*}circle')
            assert list(map(float,[c.get('cx'),c.get('cy')]))==o['position_px']
            if a:
                assert g.get('data-relation-id')==r['id'] and g.get('data-kind')==o['kind']=='door'
                assert (g.get('data-source'),g.get('data-target'))==(a,b)
                offsets = [polys[k].boundary.distance(Point(o['position_px'])) for k in [a,b]]
                openings.append(dict(id=o['id'],relation=r['id'],point=o['position_px'],offsets=offsets))
    assert len(set(r['id'] for r in rows))==len(rows)
    assert len(set(o['id'] for o in openings))==len(openings)
    audit = dict(n=len(records),md_lines=len(doc.splitlines()),svg_groups=len(ids),
                 ratio_error=ratio,area_px2=area,overlap_px2=overlaps,
                 ratio_sum=sum(s['area_ratio'] for s in records.values()),
                 relations=Counter(r['category'] for r in rows),
                 components=sorted(map(len,nx.connected_components(graph)),reverse=True),
                 isolated=sorted(nx.isolates(graph)),openings=len(openings),
                 **{key:Counter(s[key] for s in records.values()) for key in ('level','type','scope')})
    return src,polys,entries,rows,openings,audit


def site_data(src,polys,entries,scale):
    shell = Polygon(TRACE)
    cores = {s['id']:polys[s['id']] for s in src['spaces'] if s['level']=='core_block'}
    assert shell.is_valid and all(shell.covers(g) for g in cores.values())
    anchors = []
    for r in entries:
        point = Point(r['position_px'])
        wall = shell.exterior.interpolate(shell.exterior.project(point))
        anchors.append(dict(id=r['id'],target=r['target'],observed=r['position_px'],
                            wall=list(wall.coords[0]),offset_px=point.distance(wall)))
    return dict(version='trace-1',mm_px=scale,axes='image_px',shell=mapping(shell),
                cores={k:mapping(v) for k,v in cores.items()},structure=[],courts=[],
                external_voids=mapping(shell.envelope-shell),anchors=anchors,
                gross_px2=shell.area,free_px2=(shell-union_all(list(cores.values()))).area)


def snapshot(root):
    # No production database is opened. Freeze a dedicated source DB and back up the input set.
    with sqlite3.connect(root/'audit/source.sqlite3') as db:
        db.execute('create table documents(kind text primary key, sha256 text, value text)')
        for path in sorted((root/'blind').glob('*.json')):
            db.execute('insert into documents values(?,?,?)',(path.stem,digest(path),path.read_text('utf-8-sig')))
        db.commit()
        with sqlite3.connect(root/'trial.sqlite3') as other:
            db.backup(other)
            assert other.execute('pragma integrity_check').fetchone()==('ok',)
            assert other.execute('select count(*) from documents').fetchone()==(4,)


def run(root):
    folder, = ARCHIVE.glob('19_*')
    out = root/'audit'
    out.mkdir()
    src,polys,entries,rows,points,audit = examine(folder)
    cal = calibrate(SAMPLES)
    site = site_data(src,polys,entries,cal['mm_px'])
    audit.update(sources={p.name:digest(p) for p in folder.iterdir() if p.is_file()},
                 outside={k:(g-Polygon(TRACE)).area for k,g in polys.items() if not Polygon(TRACE).covers(g)})
    save(out/'reference.json',src)
    save(out/'audit.json',audit)
    save(out/'calibration.json',cal)
    save(out/'boundary.json',site)
    table(out/'evidence.csv',rows)
    table(out/'points.csv',points)
    build(root)
    snapshot(root)
    print(audit,cal,flush=True)


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1])
