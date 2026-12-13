"""Read-only geometric pressure tests for the adoption decision."""
from itertools import combinations
import sys

from shapely import box, Polygon, union_all
from shapely.affinity import affine_transform
from shapely.geometry import shape

from experiments.layout02hb_run import ACCEPTANCE, BASE, read, save
from experiments.layout02h_review import local
from tools.layout_geometry.routes import clear_path


def passage(d, key):
    a = read(d/'audit.json')
    layout = read(d/'floor_layout.json')
    poly = Polygon(next(s['polygon']['exterior'] for s in layout['spaces'] if s['id']==key))
    doors = [s for s in a['openings'] if key in (s['to_id'],s['from_id'])]
    usage = read(d/'usage.json')['rooms'][key]['witness']
    modes = {'empty':[], 'single':usage['seats']}
    more = read(d/'supplement.json')['rows'].get(key)
    if more:
        modes['selected'] = more['selected']['seats']
    result = {}
    for label,seats in modes.items():
        free = poly-union_all([box(*r) for r in seats])
        tests = []
        for u,v in combinations(doors,2):
            good = []
            for mm in [1200,1225,1250,1275,1300,1350,1400,1450,1500]:
                if clear_path(free,u['segment_m'],v['segment_m'],mm/1000):
                    good.append(mm)
            tests.append(dict(pair=[u['id'],v['id']],verified_discs=good))
        result[label] = tests
    return result


def run(root):
    table = {}
    for name in ('H5-before','H5-blocked','H5-aligned','H1-pair'):
        folder = root/name
        layout = read(folder/'floor_layout.json')
        m = read(folder/'mask.json')
        halls = read(folder/'review.json')['waiting']
        result = dict(doors={k:passage(folder,k) for k in halls})
        table[name] = result
        if name.startswith('H5'):
            rooms = {s['id']:Polygon(s['polygon']['exterior']) for s in local(layout,m)['spaces']}
            result['sample_bays'] = [rooms[f'brief:sample:{i}'].bounds for i in (1,2)]
            result['traffic'] = {k:g.area for k,g in rooms.items() if k.startswith('topology:')}
            result['room_to_wall'] = {}
            for o in local(layout,m)['openings']:
                if not o['from_id'].startswith('brief:treatment:'):
                    continue
                wall = rooms[o['from_id']].boundary & rooms[o['to_id']].boundary
                result['room_to_wall'][o['id']] = wall.length
        else:
            shell = affine_transform(shape(m['shell']),m['to_site_mm'])
            land = Polygon(layout['site']['buildable_areas'][0]['polygon']['exterior'])
            from shapely.affinity import scale
            actual = scale(shell,.001,.001,origin=(0,0))
            result['land_margin_m'] = actual.distance(land.boundary)
            result['land_expansion'] = {mm:land.covers(actual.buffer(mm/1000))
                                        for mm in [25,50,60,75,100]}
            mark = read(BASE/'boundary/H1.json')
            a,b = m['origin_px']
            region = Polygon([(round((x-a)*m['mm_per_px'])/1000,round((y-b)*m['mm_per_px'])/1000)
                              for x,y in mark['uncertain'][0]])
            crossed = {}
            for r in local(layout,m)['spaces']:
                poly = Polygon(r['polygon']['exterior'])
                if (poly&region).area>0:
                    crossed[r['id']] = (poly&region).area
            result['uncertain_if_void'] = crossed
            result['uncertain_area'] = region.area
    for name in read(root/'verification.json'):
        folder = root/name
        layout = read(folder/'floor_layout.json')
        m = read(folder/'mask.json')
        cells = [Polygon([(round(x*1000),round(y*1000)) for x,y in r['polygon']['exterior']])
                 for r in layout['spaces']]
        rest = affine_transform(shape(m['floor']),m['to_site_mm'])-union_all(cells)
        opening = rest.buffer(-600,quad_segs=32).buffer(600,quad_segs=32)
        data = table.setdefault(name,{})
        data['unreachable_by_any_1200_disc_m2'] = (rest-opening).area/1e6
        data['residual_m2'] = rest.area/1e6
    save(root/'stability.json',table)


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1])
