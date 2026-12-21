"""Read-only reference atlas. Never import reference polygons in the synthesizer."""
from collections import Counter
from hashlib import sha256
import json
from math import dist, pi, sqrt
from statistics import median
import xml.etree.ElementTree as ET

import networkx as nx
import numpy as np
from PIL import Image
from shapely import Polygon, Point, union_all, get_parts, make_valid
from experiments.layout_evidence import DATA, ROOT, ACCEPTANCE, read, save, shape

SELECT = {'67':'dev','70':'dev','89':'dev','01':'dev','57':'dev','42':'dev',
          '84':'hold','78':'hold','100':'hold','109':'hold','49':'hold','03':'hold'}
CLINIC = {'consultation','treatment','examination'}
PUBLIC = {'hall','corridor'}


def summary(values):
    return np.percentile(values,[25,50,75]).round(4).tolist() if values else []


def dimensions(p):
    a,b,c = list(p.minimum_rotated_rectangle.exterior.coords)[:3]
    return sorted([dist(a,b),dist(b,c)])


def analyze(polys, types, graph):
    # The traced area can be discontinuous. Do not close gaps or claim a facade.
    floor = union_all([p for k,p in polys.items() if types[k] not in ('landscape','courtyard')])
    outer = union_all([Polygon(s.exterior) for s in get_parts(floor) if s.area])
    courts = union_all([p for k,p in polys.items() if types[k]=='courtyard'])
    a,b = dimensions(floor)
    features = {}
    for k,p in polys.items():
        u,v = dimensions(p)
        features[k] = dict(type=types[k],aspect=v/u,fill=p.area/u/v,share=p.area/floor.area,
                           depth_index=u/sqrt(floor.area),degree=graph.degree(k),
                           exterior=(p.boundary & outer.boundary).length/p.length,
                           court=0 if courts.is_empty else (p.boundary & courts.boundary).length/p.length,
                           neighbours=Counter(types[j] for j in graph[k]))
    def area(t):
        return sum(f['share'] for f in features.values() if f['type']==t)
    trans = [k for k in graph if types[k] in PUBLIC]
    sub = graph.subgraph(trans)
    return dict(n=len(polys),edges=graph.size(),components=nx.number_connected_components(graph),
                cycles=len(nx.cycle_basis(sub)),junctions=sum(d>=3 for _,d in sub.degree),
                aspect=b/a,fill=floor.area/(a*b),solidity=outer.area/outer.convex_hull.area,
                compact=4*pi*outer.area/outer.length**2,parts=len(list(get_parts(outer))),
                enclosed=(outer.area-floor.area)/floor.area,hall=area('hall'),corridor=area('corridor'),
                maximum=max((graph.degree(i) for i in trans),default=0),
                rooms=features)


def history(root):
    from PIL import ImageOps
    records, previews = {}, []
    for base in sorted(ACCEPTANCE.glob('layout*')):
        if not base.is_dir() or '02g' in base.name:
            continue
        info = Counter()
        for path in base.rglob('*.json'):
            d = read(path)
            if isinstance(d,dict) and path.name in ('result.json','audit.json'):
                info[path.name+' '+str(d.get('status'))]+=1
            if path.name=='floor_layout.json':
                pp = [shape(s) for s in d['spaces']]
                info['layouts']+=1
                info['invalid']+=sum(not p.is_valid for p in pp)
                info['openings']+=len(d['openings'])
        for f in base.rglob('*.svg'):
            ET.parse(f)
            info['svg']+=1
        img = next(base.rglob('*plan*.png'),next(base.rglob('*.png'),None))
        if img:
            previews.append(ImageOps.contain(Image.open(img).convert('RGB'),(360,240)))
            info['preview']=str(img.relative_to(base))
        records[base.name]=info
    records['docs']={p.name:[l for l in p.read_text(encoding='utf8').splitlines()
                              if l.startswith(('#','**','|'))] for p in (ROOT/'../docs/layout').glob('Layout*.md')
                     if '02G' not in p.name}
    save(root/'history.json',records)
    page = Image.new('RGB',(1080,720),'white')
    for i,img in enumerate(previews):
        page.paste(img,(360*(i%3),240*(i//3)))
    page.save(root/'history.jpg')


def collect(root):
    root.mkdir(parents=True,exist_ok=True)
    if (root/"cases.json").exists():
        raise FileExistsError(root)
    reviewed = {d['sample_id']:d for d in map(json.loads,(DATA/'access_review/direct_access.jsonl')
                                              .read_text(encoding='utf8').splitlines())}
    rows = {}
    sheet = Image.new('RGB',(1600,1320),'white')
    for idx,m in enumerate(read(DATA/'manifest.json')['samples']):
        i = m['sample_id']
        paths = {k:ROOT.parent/v['path'] for k,v in m['files'].items()}
        for k,p in paths.items():
            assert sha256(p.read_bytes()).hexdigest()==m['files'][k]['sha256']
        svg = ET.parse(paths['svg'])
        with Image.open(paths['image']) as img:
            img.thumbnail((158,118))
            sheet.paste(img.convert('RGB'),(idx%10*160,idx//10*120))
        raw = read(paths['annotation'])
        spaces = {s['id']:s for s in raw['spaces']}
        types = {k:s['type'] for k,s in spaces.items()}
        graph = nx.Graph()
        graph.add_nodes_from(reviewed[i]['space_ids'])
        graph.add_edges_from(reviewed[i]['access'])
        assert set(graph)==set(spaces)
        polys = {k:Polygon(s['polygon_px']) for k,s in spaces.items()}
        bad = [k for k,p in polys.items() if not p.is_valid]
        for k in bad:
            polys[k]=make_valid(polys[k])
        row = analyze(polys,types,graph)
        entries = [e for e in raw['relations'] if e['type']=='entrance']
        for k,v in row['rooms'].items():
            v.update({a:spaces[k].get(a) for a in ('name','level','scope','area_ratio')})
            v['ports']=[]
        for e in raw['relations']:
            for op in e.get('openings',[]):
                if op.get('position_px'):
                    for k in (e['source'],e['target']):
                        if k in spaces:
                            p=polys[k]
                            q=Point(op['position_px'])
                            row['rooms'][k]['ports'].append([op['id'],op['kind'],p.boundary.distance(q)/sqrt(p.area),
                                                            min(q.distance(Point(pt)) for pt in spaces[k]['polygon_px'])/sqrt(p.area)])
        rows[i]=dict(**row,project=m['project'],grade=m['sample_class'],files=m['files'],invalid=bad,
                     svg_elements=sum(1 for _ in svg.iter()),entrances=entries,access=reviewed[i]['access'],
                     relations=Counter(e['type'] for e in raw['relations']))
        if i in SELECT:
            dest=root/i
            dest.mkdir(exist_ok=True)
            # No source coordinates, door bearings or individual aspect ratios.
            scale=144/median(p.area for p in polys.values())
            save(dest/'input.json',dict(id=i,split=SELECT[i],types=types,edges=reviewed[i]['access'],
                 areas={k:p.area*scale for k,p in polys.items()},entries=[[e['id'],e['target']] for e in entries],
                 scopes={k:s.get('scope') for k,s in spaces.items()}))
    assert len(rows)==110
    save(root/'cases.json',rows)
    sheet.save(root/'overview.jpg')
    summarize(root,rows)


def summarize(root,rows):
    stats={}
    for name,subset in [('all',list(rows)),('train',[i for i in rows if i not in SELECT])]+[
            (g,[i for i,r in rows.items() if r['grade']==g]) for g in 'ABC']:
        rr=[rows[i] for i in subset]
        rooms=[s for r in rr for s in r['rooms'].values()]
        by_type={}
        for kind in sorted(set(s['type'] for s in rooms)):
            group=[s for s in rooms if s['type']==kind]
            by_type[kind]=dict(n=len(group),**{k:summary([s[k] for s in group])
                              for k in ('aspect','fill','degree','share','exterior','depth_index')},
                              court=sum(s['court']>0 for s in group),
                              corner=summary([p[3] for s in group for p in s['ports']]),
                              near=sum((Counter(s['neighbours']) for s in group),Counter()))
        stats[name]=dict(sheets=len(rr),types=by_type,**{k:summary([r[k] for r in rr]) for k in
                         ('n','aspect','fill','solidity','parts','maximum','hall','corridor','enclosed')},
                         loops=sum(r['cycles']>0 for r in rr),branch=sum(r['junctions']>0 for r in rr))
    save(root/'stats.json',stats)
    history(root)


if __name__=='__main__':
    import sys
    collect(ACCEPTANCE/sys.argv[1])
