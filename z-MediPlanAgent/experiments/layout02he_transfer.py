"""Held-out test. Read the plotted scale, annotated voids and cores. Do not fit to the task."""
from hashlib import sha256
from pathlib import Path
import sys

from shapely import Polygon, union_all, get_parts
from shapely.geometry import mapping

from experiments.layout02hb_check import caliper
from experiments.layout02he_run import ACCEPTANCE, Program, read, save, fingerprint
from experiments.layout02he_zones import sections

# Photograph coordinates are in the original image. Exclude external entrance aprons.
OUTLINE = [(398,48),(720,48),(720,58),(909,58),(909,48),(1230,48),(1230,157),
           (1272,157),(1272,253),(1226,253),(1226,373),(1236,373),(1236,445),
           (1226,445),(1226,649),(910,649),(910,626),(719,626),(719,649),
           (402,649),(402,578),(386,578),(386,514),(402,514),(402,412),(386,412),
           (386,374),(402,374),(402,151),(386,151),(386,128),(356,128),(356,86),(398,86)]


def survey():
    archive = Path('../p-平面标注与数据处理/标注试样')
    folder, = archive.glob('71_*')
    image, = folder.rglob('*原图.png')
    labels, = folder.rglob('annotation.json')
    data = read(labels)
    cores = {s['id']:s['polygon_px'] for s in data['spaces'] if s['type']=='vertical_core'}
    cores['NE_stair'] = [(911,57),(979,57),(979,96),(911,96)]
    courts = {s['id']:s['polygon_px'] for s in data['spaces'] if s['type']=='courtyard'}
    assert set(courts)=={'S119','S145'}
    return dict(image=image.as_posix(),files={p.as_posix():sha256(p.read_bytes()).hexdigest()
                for p in (image,labels)},shell=OUTLINE,scale_px=[[480,786],[597,786]],scale_m=10,
                cores=cores,courts=courts)


def assess(observation,px,tasks):
    mm = observation['scale_m']*1000/px
    origin = Polygon(observation['shell']).bounds[:2]
    def convert(coords):
        return Polygon([(round((x-origin[0])*mm),round((y-origin[1])*mm)) for x,y in coords])
    shell = convert(observation['shell'])
    court = union_all([convert(q) for q in observation['courts'].values()])
    cores = [convert(q) for q in observation['cores'].values()]
    floor = shell-court-union_all(cores)
    assert floor.is_valid and shell.contains(court)
    mask = dict(shell=mapping(shell),court=mapping(court),cores=list(map(mapping,cores)),floor=mapping(floor))
    try:
        sections(mask)
    except ValueError as exc:
        unsupported = str(exc)
    else:
        unsupported = None
    limits = {}
    for n,p in tasks.items():
        x,y,u,v = p.land.bounds
        reasons = []
        if caliper(shell)>min(u-x,v-y)/1000:
            reasons.append('minimum span exceeds frozen site')
        if sum(p.a.values())*.99>floor.area:
            reasons.append('99 percent net programme exceeds buildable floor')
        if unsupported:
            reasons.append(unsupported)
        limits[n] = dict(net_m2=sum(p.a.values())/1e6,site_short_m=min(u-x,v-y)/1000,stops=reasons)
    return dict(scale_px=px,mm_per_px=mm,hash=fingerprint(mask),mask=mask,minimum_span_m=caliper(shell),
                gross_m2=shell.area/1e6,available_m2=floor.area/1e6,
                largest_m2=max(g.area for g in get_parts(floor))/1e6,limits=limits)


def run(root):
    assert (root/'large/decision.json').exists()
    survey_px = survey()
    tasks = {n:Program(read(root/f'inputs{n}.json')) for n in (63,154)}
    standard = survey_px['scale_px'][1][0]-survey_px['scale_px'][0][0]
    checks = [assess(survey_px,px,tasks) for px in range(standard-1,standard+2)]
    save(root/'transfer71.json',dict(observation=survey_px,checks=checks))


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1])
