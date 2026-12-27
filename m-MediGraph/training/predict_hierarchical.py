"""Explicit 165D/47D research inference. Uses only design-known semantics/names.
Frozen training-source profiles are rebuilt locally; no target geometry/edges.
The original 5-fold research artifacts are not modified.
"""
import argparse, importlib.util, json, sys, hashlib, math
from pathlib import Path
import numpy as np
import torch
from training.data import ResearchPlan
from training.hierarchical_retrieval import orderings, select

ROOT=Path(__file__).resolve().parents[1]
MANIFEST=ROOT/'inference_packages/hierarchical-165-47/manifest.json'
RUN=ROOT/'experiments/courtyard-corrected-v1/run01'
MODELS={'Frequency':'Frequency','MLP':'LocalMLP','GCN':'LocalGCN'}

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def predict(request, *, model, budget=None):
    if model not in MODELS:raise ValueError('Unknown research model')
    manifest=json.loads(MANIFEST.read_text('utf8'))
    for path,expected in manifest['files'].items():
        if sha(ROOT/path)!=expected:raise ValueError('Research package changed: '+path)
    spec=importlib.util.spec_from_file_location('hierarchical_frozen_experiment',RUN.parent/'experiment.py')
    C=importlib.util.module_from_spec(spec);sys.modules[spec.name]=C;spec.loader.exec_module(C)
    from build import department
    from semantics_p1 import extract_space,index_names
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    ds,idx,meta,fs,frozen,counts=C.load_all()
    train=sorted(sum(fs[2:],[]))
    if train!=manifest['train']:raise ValueError('Frozen train sources differ')
    hist=C.OLD.hist_fit([(meta[i]['p'],ds.source_group(i),meta[i]['geo']) for i in train])
    org=C.ORG.profile_fit([(meta[i]['p'],ds.source_group(i),meta[i]['org']) for i in train])
    stats=C.fitted(C.hist_by_source(train,{i:meta[i]['nodes'] for i in train},{i:meta[i]['original'] for i in train},ds))
    rules=C.read_json(C.DATASET/'semantic_decisions.json')
    names=index_names(rules['name_review'])
    tax=C.read_json(C.DATASET/'taxonomy.json')
    if request['taxonomy_version']!=tax['version']:raise ValueError('Wrong taxonomy')
    rows=[]
    for row in sorted(request['spaces'],key=lambda x:x['id']):
        sem=row['semantics']
        name=row.get('name') or sem['type']
        v=extract_space(dict(name=name,type=sem['type'],level=sem['level'],scope=sem['scope'] if sem['scope'] in rules['raw_scope_mapping'] else 'unclassified'),[],{},names,rules)
        # Confirmed design task taxonomy takes precedence over name-based candidate classification.
        for field in ('type','level','scope','known','functional_zone'):
            if sem.get(field) not in ('unknown',None,'unclassified'):v[field]=sem[field]
        rows.append(dict(space_id=row['id'],name=name,**{a:v[a] for a in ('type','level','scope','known','functional_zone')}))
    ids=tuple(r['space_id']for r in rows); n=len(ids)
    if len(set(ids))!=n or not 2<=n<=1024:raise ValueError('Need 2–1024 unique rooms')
    p=ResearchPlan('design','A',ids,C.ORG.encode_rows(rows,idx),(),(),())
    p=C.OLD.pure_proxy(p,{'nodes':rows},idx)
    b,diag=C.ORG.hierarchical(p,C.OLD.hist_features(p,hist),C.ORG.profile(p,org),rows,stats,idx)
    graph,en=C.graph_v2(rows,rows,stats)
    b,_=C.X.T.make_typed(b,graph)
    b,_=C.X.enrich(b,graph,en)
    if (b.features.shape[1],b.pair_features.bits.shape[-1])!=(165,47):raise ValueError('Incorrect schema dimensions')
    alias=MODELS[model]; path=RUN/'fold0'/f'{alias}_20261207.pt'
    net=C.mk(alias);net.load_state_dict(torch.load(path,map_location='cpu',weights_only=True))
    if hasattr(net,'eval'):net.eval()
    with torch.inference_mode():ij,s=C.score_candidate_chunks(net,b);_,rev=C.score_candidate_chunks(net,b,reverse=True)
    if not torch.allclose(s,rev,atol=1e-7,rtol=1e-6):raise ValueError('Asymmetric pair scores')
    ij=ij.numpy();s=s.numpy()
    if not np.isfinite(s).all():raise ValueError('Nonfinite scores')
    doc=dict(sample_id='design',rooms={r['space_id']:r|dict(department_literal=department(r['name'])[0])for r in en},room_edges=graph['room_edges'])
    orders,cats=orderings(s,ij,np.array(ids),20261207,doc)
    budget=min(n*4,len(s)) if budget is None else budget
    if type(budget) is not int or not 1<=budget<=len(s):raise ValueError('Invalid candidate budget')
    pick=select(orders,cats,'typed_RRF',budget)
    assert len(set(pick))==budget
    return dict(model=model,checkpoint_sha256=sha(path),freeze_run_sha256=sha(RUN/'manifest.json'),
        package_manifest_sha256=sha(MANIFEST),feature_protocol=manifest['version'],node_features=165,pair_features=47,
        seed=20261207,fold=0,taxonomy_version=tax['version'],prior_version='corrected_hierarchical_v1',
        score_meaning='Raw direct-access logit used for ranking; not a confirmed opening',
        selection='typed_RRF',nodes=n,scored_pairs=len(s),budget=budget,prior_edges=len(graph['room_edges']),
        candidates=[dict(from_id=ids[ij[i,0]],to_id=ids[ij[i,1]],relation='access',logit=float(s[i])) for i in pick])

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--model',required=True,choices=tuple(MODELS));a.add_argument('--budget',type=int)
    args=a.parse_args();json.dump(predict(json.load(sys.stdin),model=args.model,budget=args.budget),sys.stdout,ensure_ascii=False,allow_nan=False)
if __name__=='__main__':main()
