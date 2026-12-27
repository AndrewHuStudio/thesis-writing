"""Independent pilot; no frozen artifact modification. Run from MediGraph root."""
import argparse, hashlib, json, math, sys
from dataclasses import replace
from pathlib import Path
from collections import defaultdict
import numpy as np
import torch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from training.data import ResearchDataset, prepare_plan, feature_schema, read_json, DATASET
from training.engine import fit, make_model
from evaluation.ranking_diagnostics import ValidationRanking
from prior_rules_p1 import Space, build_edges

FIELDS=('polygon_area_share_of_sum','oriented_aspect_ratio','compactness_4pi_area_perimeter2','rectangularity')
SEED=20261207
SIDE=ROOT.parent/'p-平面标注与数据处理'/'geometry-v1-20261225'/'full'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def raw(plan):
    path=SIDE/plan.sample_id/'geometry.json'
    obj=read_json(path)
    assert obj['sample_id']==plan.sample_id
    rows={s['id']:s for s in obj['spaces']}
    assert len(rows)==len(obj['spaces']) and all(n in rows for n in plan.space_ids)
    return np.array([[float(rows[n][f]) if rows[n].get(f) is not None else np.nan for f in FIELDS] for n in plan.space_ids]),sha(path)
def types(plan):
    x=plan.node_features[:,:42]
    return np.where(x.sum(1)==1,x.argmax(1),-1)
def masked(plan):
    # Condition on assumed design inventory specifying type and level; never read retrospective zone/scope/confirmed flag.
    x=plan.node_features.copy(); x[:,48:]=0
    index=read_json(DATASET/'features/node_features_index.json')['blocks']
    def label(row,key):
        b=index[key]; v=row[b['start']:b['stop']]
        return b['codes'][int(v.argmax())] if v.sum()==1 else 'unknown'
    spaces=[Space(label(row,'type'),label(row,'level'),'confirmed' if label(row,'type')!='unknown' else 'unknown','unknown','unknown') for row in x]
    edges,_=build_edges(spaces)
    return replace(plan,node_features=x,prior_edges=tuple(tuple(r) for r in edges))
def fit_prior(records):
    # Each source group contributes one per-type median, not per-room counts.
    per=defaultdict(list)
    for plan,g,a in records:
        for t,v in zip(types(plan),a): per[(g,int(t))].append(v)
    by=defaultdict(list)
    for (g,t),values in per.items(): by[t].append(np.nanmedian(values,axis=0))
    return {t:np.nanmedian(v,axis=0) for t,v in by.items()}
def thresholds(records):
    # Training-only bin edges; excluded-source-specific in crossfit.
    return np.nanquantile(np.concatenate([r[2] for r in records]),[1/3,2/3],axis=0)
def bins(a,qs):
    # 3 bins plus explicit missing, true binary bits valid for existing Frequency packbits.
    c=np.where(np.isfinite(a),((a>qs[0]).astype(int)+(a>qs[1]).astype(int)),3)
    return np.eye(4,dtype=np.uint8)[c].reshape(len(a),-1)
def design_features(plan, records):
    pri=fit_prior(records); q=thresholds(records)
    return bins(np.array([pri.get(int(t),np.full(len(FIELDS),np.nan)) for t in types(plan)]),q)
def augment(plan,x): return replace(plan,node_features=np.concatenate([plan.node_features,x],axis=1))
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--epochs',type=int,default=2); ap.add_argument('--seed',type=int,choices=(20261207,20261208,20261209),default=20261207); ap.add_argument('--out',required=True); args=ap.parse_args()
    global SEED; SEED=args.seed; out=Path(args.out); out.mkdir(parents=True,exist_ok=False)
    torch.set_num_threads(1); torch.use_deterministic_algorithms(True)
    ds=ResearchDataset(); train=list(ds.plans('train')); val=list(ds.plans('val'))
    assert len(train)==88 and len(val)==10
    def group(p):return ds.source_group(p.sample_id)
    trainraw={p.sample_id:raw(p) for p in train}
    records=[(p,group(p),trainraw[p.sample_id][0]) for p in train]
    assert len({g for _,g,_ in records})==83
    # Validation geometry is deliberately not yet read.
    dtrain=[masked(p) for p in train]; dval=[masked(p) for p in val]
    extras={}
    for p in train:
        other=[r for r in records if r[1]!=group(p)]
        assert len(other)<len(records) and not any(r[1]==group(p) for r in other)
        extras[p.sample_id]=design_features(p,other)
    vextras={p.sample_id:design_features(p,records) for p in val}
    # Structural noninterference: design API accepts only plan inventory and training records.
    # Replacing retrospective scope and graph in the input must not alter derived output.
    for p in val:
        xp=p.node_features.copy(); xp[:,49:]=1-xp[:,49:]
        altered=replace(p,node_features=xp,prior_edges=())
        assert np.array_equal(design_features(altered,records),vextras[p.sample_id])
        assert masked(altered).prior_edges==masked(p).prior_edges
        assert np.array_equal(masked(altered).node_features,masked(p).node_features)
    cases=[('design_masked',dtrain,dval),('design_prior', [augment(p,extras[p.sample_id]) for p in dtrain],[augment(p,vextras[p.sample_id]) for p in dval])]
    # Retrospective arm explicitly accepts target finished geometry, but not access/opening/wall labels or relations.
    valraw={p.sample_id:raw(p) for p in val}; q=thresholds(records)
    # Mutate held-out geometry in memory, never writing sidecar; design remaining data pipeline has no dependency.
    for p in val:
        original_design=vextras[p.sample_id].copy()
        altered_geometry=np.nan_to_num(valraw[p.sample_id][0],nan=0.0)*-12345.0+9999.0
        assert not np.array_equal(altered_geometry,valraw[p.sample_id][0])
        assert np.array_equal(design_features(p,records),original_design)
    cases += [('retrospective_semantic',train,val), ('retrospective_geometry',[augment(p,bins(trainraw[p.sample_id][0],q)) for p in train],[augment(p,bins(valraw[p.sample_id][0],q)) for p in val])]
    # All candidate and supervised pairs remain frozen and identical; extra features are binary.
    result={'status':'running','seed':SEED,'epochs':args.epochs,'split_sha256':ds.split_sha256,'train_ids':[p.sample_id for p in train],'val_ids':[p.sample_id for p in val],'test_scored':False,'code_sha256':sha(Path(__file__)),'noninterference':'masked semantics and in-memory target geometry perturbation passed','sidecar_hashes':{k:h for k,(_,h) in (trainraw|valraw).items()},'fields':FIELDS,'metrics':{},'crossfit':'leave one source group out; type median by group; training-only quantile bins, explicit missing','scope':'historical inventory type/level proxy, not actual briefs'}
    def save(): (out/'results.json').write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    for name,tr,va in cases:
        for a,b in zip(tr+va,train+val,strict=True):
            assert a.space_ids==b.space_ids and a.positive_pairs==b.positive_pairs and a.negative_pairs==b.negative_pairs
            assert np.isin(a.node_features,[0,1]).all()
        tb=[prepare_plan(p,torch.device('cpu')) for p in tr]; vb=[prepare_plan(p,torch.device('cpu')) for p in va]
        rank=ValidationRanking(vb); conf={'hidden':32,'epochs':args.epochs,'learning_rate':.001,'frequency_strength':4.0,'budget_per_node':1.0}
        schema=feature_schema()|{'features':tb[0].features.shape[1]}
        row={'train_prior_edges':sum(len(p.prior_edges) for p in tr),'val_prior_edges':sum(len(p.prior_edges) for p in va),'dimensions':schema['features'],'models':{}}
        if schema['features']>74:
            row['extra_feature_bin_counts']={split:np.concatenate([p.node_features[:,74:] for p in plans]).reshape(-1,len(FIELDS),4).sum(0).tolist() for split,plans in [('train',tr),('val',va)]}
        result['metrics'][name]=row; save()
        for modelname in ['Frequency','MLP','GCN']:
            torch.manual_seed(SEED); model=make_model(modelname,schema,conf,torch.device('cpu'))
            e,h=fit(model,tb,vb,conf,SEED,validation_ranking=rank)
            pred=rank.predictions(model)
            quick=rank.quick(pred)
            # use same fixed candidate budget with source-group macro recall
            from evaluation.relation_metrics import rank_weights
            groups=defaultdict(list)
            for b,pa,lab,pr,sc in rank._rows(pred):
                w,*_=rank_weights(sc,min(len(sc),len(b.plan.space_ids)))
                if (lab==1).sum(): groups[group(b.plan)].append(float(w[lab==1].sum()/(lab==1).sum()))
            row['models'][modelname]={'best_epoch':e,'history':h,'val':quick,'source_macro_recall':float(np.mean([np.mean(v) for v in groups.values()])), 'source_recall':{g:float(np.mean(v)) for g,v in groups.items()},'detail':rank.detail(pred,model)}
            print(name,modelname,quick['recall'],row['models'][modelname]['source_macro_recall'],flush=True)
            save()
    result['status']='complete'; save()
if __name__=='__main__':main()


