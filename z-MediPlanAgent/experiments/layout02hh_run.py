"""Budgeted construction from only the four frozen input documents."""
from pathlib import Path
import sys
import traceback
from time import perf_counter
import networkx as nx
from shapely.geometry import mapping
from experiments.layout02hf_run import lock
from experiments.layout02hf_inputs import FILES,validate
from experiments.layout02hf_audit import ACCEPTANCE,digest,read,save
from experiments.layout02hg_run import infill
from experiments.layout02hh_network import Network,choice,Unsupported,orient,affine_transform
from experiments.layout02hh_feeders import feeders
from experiments.layout02hh_street import concourse
from experiments.layout02hh_loops import imaging,transfer,terminal


def construct(p):
    if p.job['auto']:
        p.job['family']=choice(p.info)
    if p.job['family']!='parallel feeders':
        raise Unsupported('use prior strategy outside the new interface family')
    p.axes()
    feeders(p)
    concourse(p)
    gate,left=imaging(p)
    end=transfer(p,gate,left)
    terminal(p,end)
    p.services=nx.Graph([(r['source'],r['target']) for r in p.edges if r['type']=='service'])
    infill(p)


def run(root,tags):
    files={k:root/'blind'/f'{k}.json' for k in FILES}
    slots={a+str(i) for a in 'BC' for i in range(1,7)}-{'C1'}
    if not (root/'zero/C1/started.json').exists() or not tags or len(tags)!=len(set(tags)):
        raise ValueError('missing first trial or repeated tag')
    if set(tags)-slots or any((root/t).exists() for t in tags):
        raise ValueError('invalid or occupied candidate slot')
    sources={}
    for src in Path('experiments').glob('layout02hh*.py'):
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
                 reverse=i in (1,3,5),compact=tag[0]=='C',family=None if tag[0]=='C' else 'parallel feeders',
                 seed=2029)
        save(dest/'started.json',dict(job=job,sources=sources,input_sha256=sig))
        start=perf_counter()
        records,back=orient(data)
        p=Network(records,job)
        failure=trace=None
        try:
            construct(p)
        except Exception as err:
            failure=str(err)
            trace=traceback.format_exc()
        if back:
            p.cells={k:affine_transform(g,back) for k,g in p.cells.items()}
        save(dest/'generation.json',dict(job=job,analysis=p.info,events=p.log,inverse=back,
             rejection=failure,trace=trace,elapsed_s=perf_counter()-start,
             missing=sorted(set(p.area)-set(p.cells)),geometry={k:mapping(g) for k,g in p.cells.items()}))
        print(tag,len(p.cells),failure,flush=True)


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1],sys.argv[2:])
