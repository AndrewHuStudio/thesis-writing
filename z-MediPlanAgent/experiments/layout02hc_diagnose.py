"""Distinguish site span, floor capacity, finite search, and relation checks. No new search."""
from collections import Counter
from hashlib import sha256
from math import sqrt
from shapely import LineString, Polygon, union_all
from shapely.geometry import shape
from shapely.affinity import affine_transform
import numpy as np
from PIL import Image

from experiments.layout02h_boundary import line_support
from experiments.layout02hb_check import caliper
from experiments.layout02hb_run import BASE, ACCEPTANCE, Program, trace, read, save, fingerprint, GOALS


def diagnose(root):
    archive = ACCEPTANCE/'layout02h-b-verified-20261213'
    results = {}
    for key in ['H1','H2','H3']:
        row = read(BASE/f'boundary/{key}.json')
        file = BASE/row['source']
        assert sha256(file.read_bytes()).hexdigest()==row['sha256']
        with Image.open(file) as img:
            assert list(img.size)==row['pixels']
            gray = np.asarray(img.convert('L'))
        check = line_support(gray,row['outer'])
        assert check==read(BASE/f'boundary/{key}-line-check.json')['outer']
        entry = dict(image_hash=row['sha256'],outer=check,
                     court=[line_support(gray,p)['linf_2px'] for p in row['courts']],
                     core=[line_support(gray,p)['linf_2px'] for p in row['cores']],
                     confirmed_entries=row['entries'],unknown=row['unknown'],cases={})
        results[key] = entry
        for n in [23,63,154]:
            folder = archive/f'transfer-{key}-{n}'
            m = read(folder/'mask.json')
            ref = trace(key,n)
            assert all(fingerprint(m[k])==fingerprint(ref[k]) for k in ref if k!='to_site_mm')
            inp = read(root/f'inputs{n}.json')
            p = Program(inp)
            old = read(folder/'summary.json')
            assert old['input_hash']==fingerprint(inp)
            trials = read(folder/'trials.json')
            assert min(q[-1] for q in trials)==old['outside_floor_m2']>0
            assert len(trials)==old['trial_count']
            best = read(folder/'near.json')
            assert set(best['rooms'])==set(p.info)
            occupied = union_all([Polygon(g) for g in best['rooms'].values()])
            shell, court, floor = [shape(m[k]) for k in ['shell','court','floor']]
            reserved = union_all([shape(c) for c in m['cores']])
            cores = (shell-court) & reserved
            assert floor.equals(shell-court-cores)
            decomposition = [(occupied-shell).area/1e6,(occupied&court).area/1e6,(occupied&cores).area/1e6]
            assert abs(sum(decomposition)-old['outside_floor_m2']) < 1e-6
            height = (p.land.bounds[3]-p.land.bounds[1])/1000
            span = caliper(shell)
            net = floor.area/1e6
            required = sum(p.a.values())/1e6
            doors = []
            for d in best['openings']:
                if d['to_id'] is not None:
                    continue
                line = LineString(d['segment'])
                doors.append(dict(id=d['from_id'],on_shell=shell.boundary.covers(line),
                                  nearest_m=line.distance(shell.boundary)/1000,
                                  anchor=p.anchors[d['from_id']]))
            area_limit = net*(height/span)**2
            entry['cases'][n] = dict(goal=GOALS[n],net=net,site=p.land.area/1e6,
                targets=required,ratio=required/net,span=span,height=height,
                gross=shell.area/1e6,holes=court.area/1e6,protected=cores.area/1e6,
                core_outside=(reserved-shell).area/1e6,upper_net_if_rescaled=area_limit,
                scale_for_rooms_at_minus_1pct=sqrt(.99*required/net),scale_limit=height/span,
                placed_shell_excess=(affine_transform(shell,m['to_site_mm'])-p.land).area/1e6,
                source=folder.relative_to(ACCEPTANCE).as_posix(),summary=old,
                trials_hash=fingerprint(trials),modes=Counter(r[0] for r in trials),
                entries=doors,exclusive_intrusion=decomposition,raw_overlap=sum(
                    old[k] for k in ['outer','court','cores'])-sum(decomposition),
                site_check='width_excludes' if span>height else 'not_excluded',
                floor_area='net_exceeds_room_sum' if net>required else 'review',
                generation='all_archived_placements_intrude',
                budget='finite_enumeration_complete_no_timeout_recorded',
                professional_conflict='not_evaluated_on_rejected_geometry')
    save(root/'diagnosis.json',results)
