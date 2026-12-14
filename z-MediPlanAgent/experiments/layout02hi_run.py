"""Budgeted construction from only the four frozen input documents."""
from pathlib import Path
import sys
import traceback
from time import perf_counter
from shapely.geometry import mapping
from experiments.layout02hf_run import lock
from experiments.layout02hf_inputs import FILES,validate
from experiments.layout02hf_audit import ACCEPTANCE,digest,read,save
from experiments.layout02hi_rails import Campus
from experiments.layout02hi_returns import return_bank,dispensary
from experiments.layout02hi_street import street
from experiments.layout02hi_arc import receiving,tangent,curved_entry,wedge


def construct(p):
    p.choose()
    p.parallel()
    return_bank(p)
    dispensary(p)
    street(p)
    tangent(p)
    receiving(p)
    curved_entry(p)
    wedge(p)
    p.finish_boundary()


def run(root,tags):
    files={k:root/'blind'/f'{k}.json' for k in FILES}
    slots={a+str(i) for a in 'BC' for i in range(1,7)}-{'C1'}
    if not (root/'frozen-first/C2/generation.json').exists() or not tags or len(tags)!=len(set(tags)):
        raise ValueError('missing first trial or repeated tag')
    if set(tags)-slots or any((root/t).exists() for t in tags):
        raise ValueError('invalid or occupied candidate slot')
    sources={}
    for src in Path('experiments').glob('layout02hi*.py'):
        h=digest(src)
        dest=root/'versions'/(h+'.txt')
        dest.parent.mkdir(exist_ok=True)
        if not dest.exists():
            dest.write_bytes(src.read_bytes())
        sources[src.name]=h
    lock(files.values())
    data={k:read(v) for k,v in files.items()}
    sig=validate(data)
    for tag in tags:
        dest=root/tag
        dest.mkdir()
        i=int(tag[1])-1
        job=dict(auto=tag[0]=='C',order=['direct','alternate','balanced'][i//2],
                 reverse=i in (1,3,5),family=None if tag[0]=='C' else 'court banks',
                 seed=2029,fit=i==5)
        save(dest/'started.json',dict(job=job,sources=sources,input_sha256=sig))
        start=perf_counter()
        p=Campus(data,job)
        failure=trace=None
        try:
            construct(p)
        except Exception as err:
            failure=str(err)
            trace=traceback.format_exc()
        save(dest/'generation.json',dict(job=job,analysis=p.info,events=p.log,
             rejection=failure,trace=trace,elapsed_s=perf_counter()-start,
             missing=sorted(set(p.area)-set(p.cells)),geometry={k:mapping(g) for k,g in p.cells.items()}))
        print(tag,len(p.cells),failure,flush=True)


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1],sys.argv[2:])
