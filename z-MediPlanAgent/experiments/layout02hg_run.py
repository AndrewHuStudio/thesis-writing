"""Blind, budgeted construction. This process cannot open A, the survey or old candidates."""
from pathlib import Path
from time import perf_counter
from math import sqrt
import json
import sys
import traceback

from shapely import box,union_all
from shapely.geometry import mapping
from experiments.layout02hf_run import lock
from experiments.layout02hf_inputs import FILES,validate
from experiments.layout02hf_organize import Program, Unsupported, pieces, snap
from experiments.layout02hf_audit import ACCEPTANCE,read,save,digest,fingerprint
from experiments.layout02hg_frame import Frame,infer
from experiments.layout02hg_links import spine,head
from experiments.layout02hg_bands import terminal,wing
from experiments.layout02hg_branches import clinics,terminal_lobby,ticket_hall


def policies(data):
    p = Program(data)
    groups = infer(p)
    projected = {v['axis'] for v in groups['faces']}
    ratio = (p.free.area-sum(
        t for k,t in p.area.items() if k not in p.cores))/p.free.area
    supports = len(groups['paired'])==2 and len(projected)>1
    dominant = max(p.area[k] for k in p.hubs)/p.free.area
    # Choose the macro family using access interfaces. The local choice accounts for spare
    # area and programme type. A compact split is only applicable with multi-sided demand.
    auto = 'paired rails' if supports else 'projecting arms'
    prefer = ratio>.06 and any(p.spaces[k]['type']=='consultation' for k in p.area)
    jobs = {}
    for i in range(6):
        for arm in 'BC':
            active = arm=='C'
            jobs[arm+str(i+1)] = dict(auto=active,family=auto if active else 'paired rails',
                order='alternate' if i in (2,3) else 'direct',reverse=bool(i%2),
                compact=active and prefer,shape=[1.04,1.07,1.10][i//2])
    return dict(analysis=groups,spare_fraction=ratio,largest_hub_share=dominant,
                recommendation=auto,automatic_dimension_split=prefer,jobs=jobs)


def infill(p):
    # Isolated nodes may have a service edge even with no access edge.
    missing = set(p.area)-set(p.cells)
    if any(p.G.degree(k) or k in p.services for k in missing):
        raise Unsupported('unassigned nodes with outstanding interface')
    for k in p.sort(missing):
        residual = p.free-union_all(list(p.cells.values()))
        opts = []
        for part in pieces(residual):
            if part.area<p.A[k]:
                continue
            x,y,u,v = part.bounds
            sides = {sqrt(p.A[k]),u-x,p.A[k]/(v-y)}
            corners = list(part.exterior.coords)
            corners.extend((x0,y0) for x0 in (x,u) for y0 in (y,v))
            for w in sorted(sides):
                h = p.A[k]/w
                if max(h/w,w/h)>5:
                    continue
                for x0,y0 in corners:
                    for a,b in [(x0,y0),(x0-w,y0),(x0,y0-h),(x0-w,y0-h)]:
                        g = snap(box(a,b,a+w,b+h))
                        if part.covers(g):
                            aspect = max(w/h,h/w)
                            key = (aspect>2.5,part.area,aspect) if p.job['compact'] else (aspect,part.area)
                            opts.append((key,g))
        if not opts:
            raise Unsupported('isolated infill lacks a contiguous site')
        p.put(k,min(opts,key=lambda a:a[0])[1])
    p.log.append(dict(role='disconnected',members=sorted(missing)))


def construct(p):
    if p.job['family']=='projecting arms':
        from experiments.layout02hf_halls import build
        old = Program(p.data)
        old.cells,old.log = p.cells,p.log
        build(old,dict(mode='frontage',flip=p.job['reverse'],aspect=p.job['shape']))
        return
    p.roles()
    spine(p)
    head(p)
    terminal(p)
    f,b = wing(p)
    clinics(p,f,b)
    terminal_lobby(p,b)
    ticket_hall(p)
    infill(p)


def execute(root,tags):
    paths = {k:root/'blind'/f'{k}.json' for k in FILES}
    if len(set(tags))!=len(tags) or not tags:
        raise ValueError('missing or repeated attempt')
    if tags!=['plan'] and any(t not in {a+str(i) for a in 'BC' for i in range(1,7)} or
                              (root/t).exists() for t in tags):
        raise FileExistsError('budget slot occupied or invalid')
    sources = {x.name:digest(x) for x in sorted(Path('experiments').glob('layout02hg*.py'))}
    lock(paths.values())
    data = {k:read(v) for k,v in paths.items()}
    signature = validate(data)
    decision = policies(data)
    stamp = dict(sources=sources,input_sha256=signature,policy_sha256=fingerprint(decision))
    if tags==['plan']:
        save(root/'organization.json',dict(**stamp,**decision))
        return
    for tag in tags:
        out = root/tag
        out.mkdir()
        job = decision['jobs'][tag]
        save(out/'started.json',dict(job=job,**stamp))
        start = perf_counter()
        p = Frame(data,job)
        failure = trace = None
        try:
            construct(p)
        except Exception as exc:
            failure = str(exc)
            trace = traceback.format_exc()
        result = dict(job=job,rejection=failure,trace=trace,events=p.log,elapsed_s=perf_counter()-start,
                      missing=sorted(set(p.area)-set(p.cells)),geometry={k:mapping(v) for k,v in p.cells.items()})
        save(out/'generation.json',result)
        print(tag,len(p.cells),failure,result['missing'],flush=True)


if __name__=='__main__':
    execute(ACCEPTANCE/sys.argv[1],sys.argv[2:])
