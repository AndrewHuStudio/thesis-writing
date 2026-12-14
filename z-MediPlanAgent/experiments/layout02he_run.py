"""Isolated candidate workers. A failure consumes its slot. Never overwrite a previous run."""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import platform
import sys
from time import perf_counter

import ortools
import shapely
from shapely.geometry import mapping

from experiments.layout02hb_run import Program, ACCEPTANCE, trace, emit, setup, SOURCES, checked, read, save, fingerprint
from experiments.layout02hd_run import H4, ARCHIVE, evidence, regression
from experiments.layout02hd_score import audit_candidate, check_regression, export
from experiments.layout02hd_quality import choose
from experiments.layout02hd_analysis import analyse, SEED
from experiments.layout02he_zones import schedules, allocate
from experiments.layout02he_geometry import construct, finish, budget, recover

PREVIOUS = ACCEPTANCE/'layout02h-d-20261213'
BASE = 'b7f4c512a0e56c76aef1f8972aa561aca25f5b97'


def inputs(root,n):
    mask = trace('H4',n,n==63)
    with checked(SOURCES[n]) as (_,inp):
        assert inp==read(ARCHIVE/f'inputs{n}.json')
        assert fingerprint(mask)==fingerprint(read(ARCHIVE/H4[n]/'mask.json'))
        setup(root,n,inp)
        data = analyse(inp,mask)
        assert data['partition']==read(PREVIOUS/f'regression/analysis{n}.json')['analysis']['partition']
        fields = evidence(inp,mask,n)
        save(root/f'analysis{n}.json',dict(**fields,analysis=data))
        return fields


def evaluate(root,name,n,job,fn):
    started = perf_counter()
    folder = root/name
    with checked(SOURCES[n]) as (store,inp):
        mask = trace('H4',n,n==63)
        assert inp==read(root/f'inputs{n}.json')
        p = Program(inp)
        data = read(root/f'analysis{n}.json')['analysis']
        fixed = data['partition']['assignment'] if name.startswith('B') else None
        alloc,cells,entries,why = fn(p,mask,data,job,fixed)
        allocation_s = perf_counter()-started
        ledger = None
        layout,meta = None,{}
        if not why:
            ledger = budget(p,mask,alloc['selected'],cells)
            if ledger['errors']:
                why = 'partition coverage: '+str(ledger['errors'])
            else:
                value = finish(p,mask,alloc,cells,entries)
                if isinstance(value,str):
                    why = value
                else:
                    layout,meta = value
        build_s = perf_counter()-started
        if why:
            meta.update(rejection=why)
        emit(root,name,mask,inp,store,layout,hubs=[p.main,p.work],args=job,**meta)
        save(folder/'zones.json',alloc)
        if cells:
            save(folder/'local_mm.json',{k:mapping(g) for k,g in cells.items()})
        if ledger:
            save(folder/'budget.json',ledger)
        if layout:
            exported = read(folder/'floor_layout.json')
            back = recover(exported,mask)
            assert all(back[k].equals(g) for k,g in cells.items())
            assert ledger==budget(p,mask,alloc['selected'],back)
    reviewed = perf_counter()
    with checked(SOURCES[n]) as (store,inp):
        row = audit_candidate(root,name,inp,store,mask,False)
    result = read(folder/'result.json')
    row.update(name=name,args=job,allocation_s=allocation_s,build_s=build_s,
               audit_s=result.get('audit_s'),use_s=result.get('use_s'),
               review_s=perf_counter()-reviewed,elapsed_s=perf_counter()-started,
               input_hash=fingerprint(inp),mask_hash=fingerprint(mask),partition=alloc['selected'])
    save(folder/'evaluation.json',row)
    return row


def generate(p,mask,data,job,fixed):
    alloc = allocate(p,mask,data,job,fixed)
    return alloc,*construct(p,mask,alloc,job)


def batch(root):
    frozen = inputs(root,63)
    settings = schedules()
    assert len(settings)<=6
    tasks = [(arm+str(i+1),job) for i,job in enumerate(settings) for arm in 'BC']
    save(root/'schedule.json',dict(tasks=tasks,limit=6,seed=SEED,
         input_hash=frozen['input_sha256'],mask_hash=frozen['mask_sha256']))
    with ProcessPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(evaluate,root,name,63,job,generate) for name,job in tasks]
        for future in futures:
            row = future.result()
            print(row['name'],row['hard'],row.get('passed'),row.get('seats'),flush=True)
    return compare(root)


def compare(root):
    a = root/'regression'/H4[63]
    reference = read(a/'evaluation.json')
    result = read(a/'result.json')
    reference.update(name='A1',source=str(a.relative_to(root)),args=result['args'],
                     input_hash=result['input_hash'],mask_hash=fingerprint(read(a/'mask.json')),
                     audit_s=result['audit_s'],use_s=result['use_s'])
    rows = [reference]
    for name,job in sorted(read(root/'schedule.json')['tasks']):
        row = read(root/name/'evaluation.json')
        assert row['args']==job and row['input_hash']==reference['input_hash']
        assert row['mask_hash']==reference['mask_hash']
        rows.append(row)
    assert len(set(v['name'] for v in rows))==len(rows)
    selection = {}
    for arm in 'ABC':
        part = [v for v in rows if v['name'][0]==arm]
        assert len(part)<=6
        selection[arm] = choose(part,reference)
    save(root/'selection.json',selection)
    export(root,rows)
    print(selection,flush=True)
    return selection


def version(root):
    files = [*Path('experiments').glob('layout02he_*.py'),*Path('tests').glob('test_layout02he*.py')]
    save(root/'versions.json',dict(base=BASE,python=platform.python_version(),ortools=ortools.__version__,
         shapely=shapely.__version__,geos=shapely.geos_version_string,seed=SEED,model_tokens=0,
         sources={p.as_posix():sha256(p.read_bytes()).hexdigest() for p in files}))


def run(root):
    root.mkdir()
    version(root)
    regression(root)
    check_regression(root)
    return batch(root)


if __name__=='__main__':
    target = ACCEPTANCE/sys.argv[1]
    if sys.argv[2:]==['after-regression']:
        version(target)
        batch(target)
    else:
        run(target)
