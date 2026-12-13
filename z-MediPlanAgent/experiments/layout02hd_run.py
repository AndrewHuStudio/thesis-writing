"""Offline reproduction. python -m experiments.layout02hd_run NEW_DIRECTORY"""
from hashlib import sha256
from pathlib import Path
from time import perf_counter
import platform
import sys

import shapely
import ortools
from experiments.layout02hb_run import (Program, setup, trace, ACCEPTANCE, SOURCES, checked, make_wing,
                                        fingerprint, read, save, emit, propose)
from experiments.layout02hc_run import (H4, SELECT, regress, orientation, candidate, terminal_bays, project)
from experiments.layout02hd_analysis import analyse, SEED
from experiments.layout02hd_generate import actions, construct, revise

ARCHIVE = ACCEPTANCE/'layout02h-c-20261213'
CONTROLS = {'H1':(23,'H1-pair','dual'),'H5':(17,'H5-aligned','court')}


def evidence(inp,m,n):
    return dict(input_sha256=fingerprint(inp), brief_revision=inp['brief_revision'],
                topology_revision=inp['topology_revision'], boundary_version=m['interpretation'],
                source_sha256=m['source'], mask_sha256=fingerprint(m),
                db_sha256=sha256((SOURCES[n]/'source.sqlite3').read_bytes()).hexdigest(),
                components={k:fingerprint(inp[k]) for k in ('site','design_brief','spatial_topology')},
                ids=[v['id'] for v in inp['spatial_topology']['instances']])


def compare(root,tag):
    n,ref,locked = CONTROLS[tag]
    with checked(SOURCES[n]) as (store,inp):
        setup(root,n,inp)
        assert inp==read(ARCHIVE/f'inputs{n}.json')
        raw = trace(tag,n)
        m = orientation(Program(inp),raw) if tag=='H1' else raw
        assert fingerprint(m)==fingerprint(read(ARCHIVE/ref/'mask.json'))
        t = perf_counter()
        data = analyse(inp,m)
        p = Program(inp) if data['paired'] else make_wing(inp,m)
        hubs = [p.main,p.work] if data['paired'] else []
        bundle = dict(**evidence(inp,m,n),analysis=data,analysis_s=perf_counter()-t,attempts=[])
        for arm,lock in [('A',None),('B',locked),('C',None)]:
            t = perf_counter()
            if arm=='A':
                args = read(ARCHIVE/ref/'result.json').get('args',SELECT)
                jobs = [dict(mode='historical',parameters=args)]
            else:
                jobs = actions(data,lock)
            bundle[arm] = dict(lock=lock,count=len(jobs),schedule_s=perf_counter()-t)
            history = []
            for j,job in enumerate(jobs,1):
                job,why = revise(jobs,j-1,history,data['paired']) if arm=='C' else (job,'locked')
                name = f'{tag}-{arm}{j}'
                t = perf_counter()
                if arm=='A':
                    if data['paired']:
                        value = candidate(p,m,args)
                    else:
                        rooms = terminal_bays(p,*args)
                        value = project(propose(p,rooms,m,-1),m,True),dict(bias=-1,station=True)
                else:
                    value = construct(p,m,data,job)
                log = dict(decision=why,name=name,arm=arm,args=job,build_s=perf_counter()-t)
                if isinstance(value,str):
                    log.update(stop=value)
                    layout,meta = None,dict(rejection=value)
                else:
                    layout,meta = value
                    if arm=='A':
                        assert layout==read(ARCHIVE/ref/'floor_layout.json')
                emit(root,name,m,inp,store,layout,hubs=hubs,args=job,**meta)
                feedback = dict(mode=job['mode'])
                if (root/name/'routes.json').exists():
                    feedback.update(seats=read(root/name/'usage.json')['seats'],
                                    blocked=read(root/name/'routes.json')['blocked'])
                else:
                    feedback.update(reason=log.get('stop','audit'))
                history.append(feedback)
                log['feedback'] = feedback
                log['elapsed_s'] = perf_counter()-t
                bundle['attempts'].append(log)
                save(root/f'{tag}.json',bundle)


def generate(root):
    save(root/'settings.json',dict(seed=SEED,upper_bound=6,workers=1,model=None,model_tokens=0,
        python=platform.python_version(),shapely=shapely.__version__,ortools=ortools.__version__,
        base='707e1a59e27cba3b39c3e9fca90a58e9f45b4238',
        sources={p.name:sha256(p.read_bytes()).hexdigest()
                 for p in Path(__file__).parent.glob('layout02hd_*.py')}))
    for key in CONTROLS:
        compare(root,key)


def regression(root):
    folder = root/'regression'
    folder.mkdir()
    t = perf_counter()
    regress(folder)
    save(folder/'elapsed.json',dict(seconds=perf_counter()-t))


def run(root):
    from experiments.layout02hd_score import assess, check_regression
    root.mkdir()
    folder = root/'final'
    folder.mkdir()
    generate(folder)
    assess(folder)
    regression(root)
    check_regression(root)


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1])
