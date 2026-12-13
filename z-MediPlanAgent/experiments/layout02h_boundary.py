"""Reproducible digitisation records and vector review layers. No room geometry."""
from pathlib import Path
from hashlib import sha256
import base64
import sys

import numpy as np
from PIL import Image
from shapely import Polygon, LineString, box, union_all
from shapely.geometry import mapping
from shapely.affinity import affine_transform
from experiments.layout02h_sources import records
from experiments.layout_evidence import ACCEPTANCE, save, read


def rings(poly):
    return [list(x) for x in list(poly.exterior.coords)[:-1]]


def features(row):
    yield 'shell',row['outer'],'#dc2626'
    for k,col in [('courts','#00906b'),('cores','#7136b7'),('uncertain','#e98100')]:
        for pts in row[k]:
            yield k,pts,col


def line_support(gray,points):
    """Dark-pixel proximity only. Does not prove a line is a wall."""
    ring=LineString([*points,points[0]])
    x,y=np.rint([ring.interpolate(i).coords[0] for i in range(int(ring.length))]).astype(int).T
    pad=np.pad(gray,4,constant_values=255)
    def near(n):
        return np.minimum.reduce([pad[y+4+a,x+4+b] for a in range(-n,n+1)
                                  for b in range(-n,n+1)])<150
    hit=near(2)
    changes=np.diff(np.r_[0,~hit,0])
    gaps=[dict(start_px=[int(x[a]),int(y[a])],end_px=[int(x[b-1]),int(y[b-1])],samples=int(b-a))
          for a,b in zip(np.where(changes==1)[0],np.where(changes==-1)[0]) if b-a>=10]
    return dict(samples=len(x),gray_below=150,step_px=1,linf_2px=float(hit.mean()),
                linf_4px=float(near(4).mean()),unsupported_runs_10px=gaps)


def trace(root):
    folder=root/'boundary'
    folder.mkdir(exist_ok=True)
    for key,row in records().items():
        src=root/'source'/f'{key}.png'
        with Image.open(src) as im:
            w,h=im.size
            gray=np.asarray(im.convert('L'))
        support=dict(outer=line_support(gray,row['outer']),
                     courts=[line_support(gray,pts) for pts in row['courts']])
        save(folder/f'{key}-line-check.json',support)
        poly=Polygon(row['outer'],row['courts'])
        assert poly.is_valid and box(0,0,w,h).covers(poly)
        blocked=union_all([Polygon(p) for p in row['cores']])
        assert blocked.is_valid
        envelope=poly-blocked
        data=dict(**row,source=src.relative_to(root).as_posix(),source_kind='user_upload',
                  sha256=sha256(src.read_bytes()).hexdigest(),pixels=[w,h],unit='px',origin='top_left_y_down',
                  project=None,human_confirmed=False,method='visual_polyline_and_chord_approximation',
                  redline=None,setback=None,exterior_approach=None,verified_usable_floor=None,
                  structure=None,wall_thickness=None,normalized_transform=[1/w,0,0,-1/w,0,h/w],
                  normalized_envelope=mapping(affine_transform(envelope,[1/w,0,0,-1/w,0,h/w])),
                  footprint_px2=poly.area,possible_floor_px2=envelope.area,
                  possible_floor_px=mapping(envelope),unknown_use='all_unverified_except_exclusions',
                  reliability=dict(outer=row['confidence'],cores='indicative',courts='indicative',
                                   uncertain='low',entries='see_each_span'))
        save(folder/f'{key}.json',data)
        for overlay in (True,False):
            svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">']
            if overlay:
                encoded=base64.b64encode(src.read_bytes()).decode()
                svg.append(f'<image width="{w}" height="{h}" opacity=".70" href="data:image/png;base64,{encoded}"/>')
            for name,pts,c in features(row):
                points=' '.join(f'{x},{y}' for x,y in pts)
                fill='none' if name=='shell' else c
                svg.append(f'<polygon class="{name}" points="{points}" stroke="{c}" stroke-width="2.1" fill="{fill}" fill-opacity=".22"/>')
            for item in row['entries']:
                (x,y),(u,v)=item['span']
                svg.append(f'<path d="M{x},{y} L{u},{v}" stroke="#0059cb" stroke-width="6"/>')
            svg.append('</svg>')
            tag='overlay' if overlay else 'boundary'
            (folder/f'{key}-{tag}.svg').write_text('\n'.join(svg),encoding='utf8')


def mask(row,mm):
    # Integer mm construction grid, uniform nominal scale, rounded vertices only.
    assert row['source'].endswith('H5.png')
    x0=min(p[0] for p in row['outer'])
    y0=min(p[1] for p in row['outer'])
    def transform(points):
        return [(round((x-x0)*mm),round((y-y0)*mm)) for x,y in points]
    shell=Polygon(transform(row['outer']))
    garden,=[Polygon(transform(r)) for r in row['courts']]
    cores=[Polygon(transform(r)) for r in row['cores']]
    usable=shell.difference(union_all([garden,*cores]))
    assert usable.is_valid
    return shell,garden,cores,usable


if __name__=='__main__':
    trace(ACCEPTANCE/sys.argv[1])
