"""Separate process boundary. No input polygon, SVG, image or previous result can be opened here."""
import json
import os
import sys
from pathlib import Path
from time import perf_counter
from hashlib import sha256

from shapely.geometry import mapping

from experiments.layout02hf_organize import Program, policies, Unsupported
from experiments.layout02hf_halls import build
from experiments.layout02hf_inputs import validate, FILES
from experiments.layout02hb_run import ACCEPTANCE, save, fingerprint


def lock(files):
    allow = {os.path.normcase(os.path.realpath(p)) for p in files}
    def guard(event,args):
        if event=='open':
            path,mode,flags = args
            if isinstance(path,(str,bytes)) and not flags & os.O_WRONLY:
                canon = os.path.normcase(os.path.realpath(os.fsdecode(path)))
                if canon not in allow:
                    raise PermissionError('not in blind manifest: '+canon)
    sys.addaudithook(guard)


def proposal(records,job):
    p = Program(records)
    start = perf_counter()
    reason = None
    try:
        build(p,job)
    except Unsupported as exc:
        reason = str(exc)
    return dict(job=job,rejection=reason,events=p.log,count=len(p.cells),
                missing=sorted(set(p.area)-set(p.cells)),elapsed_s=perf_counter()-start,
                geometry={k:mapping(v) for k,v in p.cells.items()})


def execute(root,actions):
    files = {k:root/'blind'/f'{k}.json' for k in FILES}
    if actions==['init']:
        destinations = []
    else:
        if not actions or len(set(actions))!=len(actions) or any(
            k not in {a+str(i) for i in range(1,7) for a in 'BC'} for k in actions):
            raise ValueError('six attempts per arm')
        destinations = [root/k for k in actions]
        if any(path.exists() for path in destinations):
            raise FileExistsError('a trial cannot be overwritten')
    source = {p.name:sha256(p.read_bytes()).hexdigest() for p in Path('experiments').glob('layout02hf*.py')}
    lock(files.values())
    data = {k:json.loads(path.read_text('utf-8-sig')) for k,path in files.items()}
    signature = validate(data)
    context = Program(data)
    analysis = context.describe()
    rules = policies(context)
    stamp = dict(input_sha256=signature,policy_sha256=fingerprint(rules),sources=source)
    if not destinations:
        save(root/'organization.json',dict(**stamp,**analysis,**rules))
    for path in destinations:
        path.mkdir()
        pair = rules['jobs'][int(path.name[1])-1]
        job = dict(pair,mode=pair['manual' if path.name.startswith('B') else 'auto'])
        save(path/'started.json',dict(**stamp,job=job))
        result = proposal(data,job)
        save(path/'generation.json',result)
        print(path.name,result['count'],result['rejection'],round(result['elapsed_s'],3),flush=True)


if __name__=='__main__':
    execute(ACCEPTANCE/sys.argv[1],sys.argv[2:])
