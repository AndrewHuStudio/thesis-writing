"""QueryPath frozen research inference, explicit GCN-family opt-in only.
Design-known semantics/names -> 165D prior context -> 153D encoded node input,
47 pair context + 12 train-source path features -> actual QueryPath weights.
No target geometry, actual access or labels are read. Candidate budget is 4N.
"""
import argparse,importlib.util,json,sys,hashlib
from pathlib import Path
import numpy as np
import torch
from training.data import ResearchPlan
ROOT=Path(__file__).resolve().parents[1]
MANIFEST=ROOT/'inference_packages/query-path-153-47-12/manifest.json'
RUN=ROOT/'experiments/query-path-convolution-v1/run01'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def imp(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m

def predict(request,*,model,budget=None):
    if model!='GCN':raise ValueError('QueryPath research package requires explicit model GCN; no fallback')
    manifest=json.loads(MANIFEST.read_text('utf8'))
    for p,h in manifest['files'].items():
        if sha(ROOT/p)!=h:raise ValueError('QueryPath artifact changed: '+p)
    Q=imp('query_path_frozen_research',RUN.parent/'experiment.py');C=Q.C
    A=imp('query_path_allocation_frozen',ROOT/'experiments/topology-candidate-allocation-v1/experiment.py')
    from build import department
    from semantics_p1 import extract_space,index_names
    torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
    ds,idx,meta,fs,frozen,counts=C.load_all()
    frozen_manifest=json.loads((RUN/'manifest.json').read_text('utf8'))
    sets=json.loads((RUN/'fold0/data.json').read_text('utf8'))['sets'];train=sets['train']
    base_manifest=Q.BASE/'manifest.json';base=json.loads(base_manifest.read_text('utf8'))
    if train!=manifest['train']or fs!=frozen_manifest['outer_folds']or counts!=frozen_manifest['counts']or sha(base_manifest)!=frozen_manifest['base_manifest_sha']or base['input_hashes']!={i:r['hashes']for i,r in meta.items()}:raise ValueError('QueryPath training lineage differs')
    groups={k:{ds.source_group(i)for i in ids}for k,ids in sets.items()}
    if any(groups[a]&groups[b]for a,b in [('train','val'),('train','test'),('val','test')]):raise ValueError('Source-group split leakage')
    hist=C.OLD.hist_fit([(meta[i]['p'],ds.source_group(i),meta[i]['geo'])for i in train])
    org=C.ORG.profile_fit([(meta[i]['p'],ds.source_group(i),meta[i]['org'])for i in train])
    stats=C.fitted(C.hist_by_source(train,{i:meta[i]['nodes']for i in train},{i:meta[i]['original']for i in train},ds))
    rules=C.read_json(C.DATASET/'semantic_decisions.json');names=index_names(rules['name_review']);tax=C.read_json(C.DATASET/'taxonomy.json')
    if request['taxonomy_version']!=tax['version']:raise ValueError('Wrong taxonomy')
    rows=[]
    for row in sorted(request['spaces'],key=lambda x:x['id']):
        sem=row['semantics'];name=row.get('name')or sem['type']
        v=extract_space(dict(name=name,type=sem['type'],level=sem['level'],scope=sem['scope']if sem['scope']in rules['raw_scope_mapping']else 'unclassified'),[],{},names,rules)
        for field in ('type','level','scope','known','functional_zone'):
            if sem.get(field)not in ('unknown',None,'unclassified'):v[field]=sem[field]
        rows.append(dict(space_id=row['id'],name=name,**{a:v[a]for a in ('type','level','scope','known','functional_zone')}))
    ids=tuple(r['space_id']for r in rows);n=len(ids)
    if len(set(ids))!=n or not 2<=n<=1024:raise ValueError('Need 2–1024 unique physical spaces')
    p=ResearchPlan('design','A',ids,C.ORG.encode_rows(rows,idx),(),(),())
    p=C.OLD.pure_proxy(p,{'nodes':rows},idx)
    b,diag=C.ORG.hierarchical(p,C.OLD.hist_features(p,hist),C.ORG.profile(p,org),rows,stats,idx)
    graph,en=C.graph_v2(rows,rows,stats);b,_=C.X.T.make_typed(b,graph);b,_=C.X.enrich(b,graph,en)
    if (b.features.shape[1],b.pair_features.bits.shape[-1])!=(165,47):raise ValueError('Incorrect source context dimensions')
    paths=Q.build_paths(b)
    if paths.shape!=(n,n,12):raise ValueError('Incorrect path dimensions')
    path=RUN/'fold0/QueryPath_20261207.pt';expected=json.loads((RUN/'fold0/results.json').read_text('utf8'))['QueryPath_20261207']['checkpoint_sha']
    if sha(path)!=expected:raise ValueError('Checkpoint receipt mismatch')
    net=Q.QueryNet('QueryPath');net.load_state_dict(torch.load(path,map_location='cpu',weights_only=True),strict=True);net.eval()
    with torch.inference_mode():ij,s=Q.score_candidate_chunks(net,b);_,rev=Q.score_candidate_chunks(net,b,reverse=True)
    if not torch.allclose(s,rev,atol=1e-7,rtol=1e-6):raise ValueError('Asymmetric pair scores')
    ij=ij.numpy();s=s.numpy()
    if not np.isfinite(s).all():raise ValueError('Nonfinite scores')
    doc=dict(sample_id='design',rooms={r['space_id']:r|dict(department_literal=department(r['name'])[0])for r in en},room_edges=graph['room_edges'])
    orders,cats=A.env['orderings'](s,ij,np.array(ids),20261207,doc)
    expected_budget=min(n*4,len(s))
    if budget is not None and (type(budget)is not int or budget!=expected_budget):raise ValueError(f'QueryPath 4N package requires budget {expected_budget}; no silent policy change')
    pick,stages=A.allocate(orders,cats,ij,n,expected_budget)
    if len(pick)!=expected_budget or len(set(pick))!=len(pick):raise ValueError('Invalid candidate allocation')
    inv=np.empty(len(s),int);inv[orders['global']]=np.arange(1,len(s)+1)
    covered=set(ij[pick].ravel().tolist());from collections import Counter
    return dict(model='GCN',architecture='QueryPath',checkpoint_sha256=sha(path),freeze_run_sha256=sha(RUN/'manifest.json'),
        package_manifest_sha256=sha(MANIFEST),feature_protocol=manifest['version'],node_features=153,source_context_features=165,pair_features=47,path_features=12,
        seed=20261207,fold=0,training_source_count=len(groups['train']),training_plan_count=len(train),taxonomy_version=tax['version'],prior_version='corrected_hierarchical_v1',
        score_meaning='Raw uncalibrated direct-access logit for review, not confirmed door or permission',selection='covered_quota_pre_registered_v1',
        nodes=n,scored_pairs=len(s),budget=expected_budget,prior_edges=len(graph['room_edges']),candidate_node_coverage=len(covered)/n,
        isolated_node_ids=[id for i,id in enumerate(ids)if i not in covered],selection_counts=dict(Counter(stages)),candidate_status='unconfirmed_candidate_not_a_door',
        candidates=[dict(from_id=ids[ij[i,0]],to_id=ids[ij[i,1]],relation='access',logit=float(s[i]),candidate_rank=rank,
             global_score_rank=int(inv[i]),relation_category=A.CATS[int(cats[i])],selection_reason=stage,status='unconfirmed_candidate_not_a_door')for rank,(i,stage)in enumerate(zip(pick,stages,strict=True),1)])

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--model',required=True,choices=['GCN']);a.add_argument('--budget',type=int);args=a.parse_args()
    json.dump(predict(json.load(sys.stdin),model=args.model,budget=args.budget),sys.stdout,ensure_ascii=False,allow_nan=False)
if __name__=='__main__':main()
