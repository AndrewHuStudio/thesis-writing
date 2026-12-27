"""Locked four-arm experiment; no observed validation or test features read."""
import argparse, hashlib, json, math, sys, warnings
from dataclasses import replace
from pathlib import Path
from collections import Counter,defaultdict
from statistics import mean,stdev
import numpy as np
import torch
from torch import nn
ROOT=Path(__file__).resolve().parents[2]; HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from training.data import ResearchDataset,prepare_plan,read_json,DATASET,pair_feature_schema
from training.engine import fit
from evaluation.ranking_diagnostics import ValidationRanking,budget_counts,summarize_budget
from evaluation.relation_metrics import rank_weights,score_candidate_chunks
from evaluation.selection_metrics import threshold_metrics
from models.relation import RelationNetwork,Frequency,pair_key
from models.decoder_variants import PairFeatures
from prior_rules_p1 import Space,build_edges,RULE_FAMILY
from adapter import bind_frozen,graph_summary

SOURCE=ROOT.parent/'p-平面标注与数据处理'
GEOM=SOURCE/'geometry-v1-20261225'/'full'
HIER=SOURCE/'hierarchy-v1-20261225'/'full'
SEEDS=(20261207,20261208,20261209)
ARMS=('I','II','III','IV')
CONFIG={'hidden':64,'epochs':30,'learning_rate':0.001,'frequency_strength':4.0,'budget_per_node':1.0}
FIELDS=('polygon_area_share_of_sum','oriented_aspect_ratio','compactness_4pi_area_perimeter2','rectangularity','region_size_share','region_area_share')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def code_hashes():
    return {str(p.relative_to(ROOT)):sha(p) for p in (HERE/'experiment.py',HERE/'adapter.py',HERE/'PROTOCOL.md',ROOT/'training'/'engine.py',ROOT/'training'/'data.py',ROOT/'models'/'relation.py',ROOT/'models'/'decoder_variants.py',ROOT/'data_processing'/'prior_rules_p1.py',ROOT/'data_processing'/'research_dataset.py',ROOT/'evaluation'/'ranking_diagnostics.py',ROOT/'evaluation'/'relation_metrics.py')}
def masked(p):
    # inventory type/level proxy; reconstruct graph only in III/IV.
    x=p.node_features.copy();x[:,48:]=0
    return replace(p,node_features=x,prior_edges=())
def type_codes(p):
    x=p.node_features[:,:42]
    return np.where(x.sum(1)==1,x.argmax(1),-1)
def train_history(plan):
    g=GEOM/plan.sample_id/'geometry.json';o=HIER/'observed'/f'{plan.sample_id}.json'
    doc=read_json(g);obs=read_json(o)
    assert doc['sample_id']==obs['sample_id']==plan.sample_id
    rows={x['id']:x for x in doc['spaces']}
    assert len(rows)==len(doc['spaces']) and set(rows)==set(plan.space_ids)
    nodes={x['space_id']:x for x in obs['nodes']}
    assert len(nodes)==len(obs['nodes']) and set(nodes)==set(plan.space_ids)
    regions={r['region_id']:r for r in obs['regions']}
    def value(x,k):
        v=x.get(k)
        return float(v) if v is not None else np.nan
    values=[]
    for pid in plan.space_ids:
        row=rows[pid];f=[value(row,k) for k in FIELDS[:4]]
        rids=nodes[pid]['observed_region_ids']
        if len(rids)==1:
            mem=regions[rids[0]]['member_space_ids']
            assert pid in mem and len(mem)==len(set(mem)) and set(mem)<=rows.keys()
            f.extend([len(mem)/len(rows),sum(value(rows[k],FIELDS[0]) for k in mem)])
        else:f.extend([np.nan,np.nan])
        values.append(f)
    return np.array(values),{str(g.relative_to(ROOT.parent)):sha(g),str(o.relative_to(ROOT.parent)):sha(o)}
def fit_historical(records):
    per=defaultdict(list)
    for p,g,a in records:
        for t,v in zip(type_codes(p),a):per[(g,int(t))].append(v)
    by=defaultdict(list)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',RuntimeWarning)
        for (g,t),vs in per.items():by[t].append(np.nanmedian(vs,axis=0))
        prior={}
        for t,vs in by.items():
            array=np.array(vs);support=np.isfinite(array).sum(0)
            prior[t]=np.where(support>=3,np.nanmedian(array,axis=0),np.nan)
        q=np.nanquantile(np.concatenate([r[2] for r in records]),[1/3,2/3],axis=0)
    return prior,q
def historical(plan,fit):
    pri,q=fit;a=np.array([pri.get(int(t),np.full(len(FIELDS),np.nan)) for t in type_codes(plan)])
    codes=np.where(np.isfinite(a)&np.isfinite(q).all(0),((a>q[0]).astype(int)+(a>q[1]).astype(int)),3)
    return np.eye(4,dtype=np.uint8)[codes].reshape(len(a),-1)
def append(p,f):return replace(p,node_features=np.concatenate([p.node_features,f],axis=1))
class PairContext:
    def __init__(self,context,active): self.context,self.active=context,active
    def select(self,pairs):
        if not self.active:return torch.zeros((len(pairs),7),device=pairs.device)
        # same zone, both known, same scope, both known, 3 relation family bits
        return self.context.select(pairs)[:,:7]
class Neural(RelationNetwork):
    uses_pair_features=True
    def __init__(self,num_features,hidden,propagate):
        super().__init__(num_features,hidden,use_graph=propagate)
        self.decode=nn.Sequential(nn.Linear(2*hidden+7,hidden),nn.ReLU(),nn.Linear(hidden,1))
    def encode(self,features,adjacency):
        graph,context=adjacency
        return super().encode(features,graph),context
    def score_pairs(self,encoding,pairs):
        em,context=encoding;left,right=em[pairs].unbind(dim=1)
        return self.decode(torch.cat(((left-right).abs(),left*right,context.select(pairs)),dim=-1)).squeeze(-1)
class StableFrequency(Frequency):
    uses_pair_features=True
    def __init__(self):super().__init__(slice(0,42),4.)
    def encode(self,features,adjacency):
        assert torch.all((features==0)|(features==1))
        sig,use=super().encode(features,None);return sig,use,adjacency[1]
    def keys(self,encoding,pairs):
        sig,use,context=encoding
        bits=context.select(pairs).to(torch.uint8).cpu().numpy()
        packed=np.packbits(bits,axis=1).reshape(-1).tolist()
        for (i,j),b in zip(pairs.tolist(),packed,strict=True):
            u=pair_key(use[i],use[j]); yield (u,(u,b),(pair_key(sig[i],sig[j]),b))
    def fit(self,batches):
        seen=[Counter() for _ in range(3)];pos=[Counter() for _ in range(3)]
        total=positive=0
        for b in batches:
            for keys,y in zip(self.keys(self.encode(b.features,b.graph_for(self)),b.pairs),b.labels.tolist(),strict=True):
                total+=1;positive+=int(y)
                for l,k in enumerate(keys):seen[l][k]+=1;pos[l][k]+=int(y)
        self._state={'labeled':total,'positive':positive,'tables':[{k:(pos[l][k],v) for k,v in d.items()} for l,d in enumerate(seen)]}
    def scoring(self,encoding,pairs):
        base=(self._state['positive']+1)/(self._state['labeled']+2)
        probs=[];supports=[]
        for keys in self.keys(encoding,pairs):
            rate=base;level=0
            for i,k in enumerate(keys):
                pos,n=self._state['tables'][i].get(k,(0,0))
                if n>=8: rate=(pos+4*rate)/(n+4);level=i+1
            probs.append(math.log(rate)-math.log1p(-rate));supports.append(level)
        return torch.tensor(probs,dtype=torch.float32,device=pairs.device),np.array(supports)
    def score_pairs(self,encoding,pairs):return self.scoring(encoding,pairs)[0]
def batches(plans,arm):
    rows=[]
    for p in plans:
        b=prepare_plan(p,torch.device('cpu'),pair_blocks=pair_feature_schema())
        rows.append(replace(b,pair_features=PairContext(b.pair_features,arm in ('III','IV'))))
    return tuple(rows)
def make(name,dims,arm):return StableFrequency() if name=='Frequency' else Neural(dims,CONFIG['hidden'],name=='GCN' and arm=='IV')
def metrics(model,bats,ds):
    rank=ValidationRanking(bats);pred=rank.predictions(model)
    rows=list(rank._rows(pred));groups=defaultdict(list);classes=defaultdict(list);support=Counter()
    for b,pairs,labels,prior,logits in rows:
        row=budget_counts(b,labels,prior,logits,1.)
        groups[ds.source_group(b.plan.sample_id)].append(row);classes[b.plan.sample_class].append(row)
        if isinstance(model,StableFrequency):
            _,srt=model.scoring(model.encode(b.features,b.graph_for(model)),b.candidates())
            w,*_=rank_weights(logits,min(len(logits),len(b.plan.space_ids)))
            for lvl in range(4):support[str(lvl)]+=float(w[srt==lvl].sum())
    source={g:summarize_budget(v) for g,v in groups.items()}
    return {'overall':rank.quick(pred),'source_macro_recall':float(mean(x['recall'] for x in source.values() if x['recall'] is not None)),'by_source':source,'by_class':{k:summarize_budget(v) for k,v in classes.items()},'frequency_selected_backoff_level_mass':dict(support),'budgets':{str(rate):summarize_budget([budget_counts(b,lab,pr,sc,rate) for b,_,lab,pr,sc in rows]) for rate in (.5,1.,2.)}}
def planning(ds,kind,history,fit_all,plans,index):
    groups={g:fit_historical([r for r in history if r[1]!=g]) for g in {r[1] for r in history}} if kind=='train' else {}
    ret={a:[] for a in ARMS};hashes={}
    for p in plans:
        proxy_path=HIER/'design_proxy'/f'{p.sample_id}.json'
        obj=read_json(proxy_path);assert obj['sample_id']==p.sample_id
        base=masked(p); f=historical(base,groups[ds.source_group(p.sample_id)] if kind=='train' else fit_all)
        prox=bind_frozen(p,obj,index,build_edges,Space,RULE_FAMILY)
        # Perturb all retrospective semantics, original graph, labels, and forbidden top-level target material.
        bad=replace(p,node_features=np.ones_like(p.node_features),prior_edges=(),positive_pairs=(),negative_pairs=())
        q=dict(obj);q['raw_typed_relations']=[{'kind':'direct_access','source':'fake'}];q['geometry']={'fake':1}
        mutated=bind_frozen(bad,q,index,build_edges,Space,RULE_FAMILY)
        assert np.array_equal(mutated.node_features,prox.node_features) and mutated.prior_edges==prox.prior_edges
        badbaseline=replace(p,node_features=np.concatenate([p.node_features[:,:48],np.ones_like(p.node_features[:,48:])],axis=1),prior_edges=())
        assert np.array_equal(masked(badbaseline).node_features,base.node_features)
        assert np.array_equal(historical(masked(badbaseline),groups[ds.source_group(p.sample_id)] if kind=='train' else fit_all),f)
        ret['I'].append(base);ret['II'].append(append(base,f));ret['III'].append(append(prox,f));ret['IV'].append(append(prox,f))
        hashes[str(proxy_path.relative_to(ROOT.parent))]=sha(proxy_path)
        for a in ARMS:
            x=ret[a][-1];assert x.space_ids==p.space_ids and x.positive_pairs==p.positive_pairs and x.negative_pairs==p.negative_pairs
            assert np.isin(x.node_features,[0,1]).all()
    return ret,hashes
def diagnostics(plans):
    rows=[graph_summary(p,RULE_FAMILY) | {'sample_id':p.sample_id,'unknown_zone':int((p.node_features[:,59:74].sum(1)==0).sum()),'unknown_scope':int((p.node_features[:,49:59].sum(1)==0).sum())} for p in plans]
    return {'per_plan':rows,'total_nodes':sum(r['nodes'] for r in rows),'total_edges':sum(r['edges'] for r in rows),'feature_counts':np.concatenate([p.node_features for p in plans]).sum(0).tolist()}
def qa(tr,va):
    # Same context for III/IV, graph identity equivalence plus evidence of nonzero propagation.
    sample=next((p for p in va['IV'] if p.prior_edges),None)
    assert sample is not None and any(p.prior_edges for p in tr['IV'])
    b=batches([sample],'IV')[0];dims=b.features.shape[1]
    torch.manual_seed(SEEDS[0]);m=make('MLP',dims,'III');g=make('GCN',dims,'IV')
    g.load_state_dict(m.state_dict());assert sum(p.numel() for p in m.parameters())==sum(p.numel() for p in g.parameters())
    ident=torch.eye(len(sample.space_ids))
    p=b.candidates()
    with torch.no_grad():
        c=b.graph_for(g)
        assert torch.equal(m(b.features,c,p),g(b.features,(ident,c[1]),p))
        assert torch.allclose(g(b.features,c,p),g(b.features,c,p.flip(1)),atol=1e-7,rtol=1e-6)
        delta=float((g(b.features,c,p)-m(b.features,c,p)).abs().max())
        assert delta>1e-7
    return {'sample':sample.sample_id,'identity_matches_mlp':True,'endpoint_swap':True,'propagation_max_logit_change':delta,'parameters_each':sum(p.numel() for p in m.parameters()),'no_target_observed_reads':True}
def main():
    ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['qa','train','test']);ap.add_argument('--out',required=True);args=ap.parse_args()
    out=Path(args.out);torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
    ds=ResearchDataset();assert ds.split_sha256=='960e619a73f45e19de3a7ef544e2e596cd6683a15bb893a2de2d179e06dade72'
    index=read_json(DATASET/'features/node_features_index.json');train=ds.plans('train');val=ds.plans('val')
    hist=[];hashes={}
    for p in train:
        a,h=train_history(p);hist.append((p,ds.source_group(p.sample_id),a));hashes.update(h)
    assert len(train)==88 and len(val)==10 and len({g for _,g,_ in hist})==83
    hfit=fit_historical(hist)
    tr,h=planning(ds,'train',hist,hfit,train,index);hashes.update(h)
    va,h=planning(ds,'val',hist,hfit,val,index);hashes.update(h)
    check=qa(tr,va)
    manifest={'protocol':sha(HERE/'PROTOCOL.md'),'code':code_hashes(),'input_hashes':hashes,'split':ds.split_sha256,'train_ids':[p.sample_id for p in train],'val_ids':[p.sample_id for p in val],'seeds':SEEDS,'config':CONFIG,'qa':check,'data':{a:{'train':diagnostics(tr[a]),'val':diagnostics(va[a])} for a in ARMS}}
    if args.mode=='qa':
        out.mkdir(parents=True,exist_ok=False);write(out/'qa.json',manifest);print('QA PASS',check,flush=True);return
    if args.mode=='train':
        out.mkdir(parents=True,exist_ok=False);write(out/'manifest.json',manifest)
        rows={}; checkpoints={}
        # I and II compare Frequency and MLP; III Frequency and MLP; IV graph only, all matched.
        for arm in ARMS:
            tb=batches(tr[arm],arm);vb=batches(va[arm],arm);rank=ValidationRanking(vb)
            for seed in SEEDS:
                for name in (('Frequency','MLP') if arm!='IV' else ('GCN',)):
                    torch.manual_seed(seed);model=make(name,tb[0].features.shape[1],arm)
                    key=f'{arm}_{name}_{seed}'
                    e,history=fit(model,tb,vb,CONFIG,seed,validation_ranking=rank)
                    m=metrics(model,vb,ds);rows[key]={'best_epoch':e,'history':history,'metrics':m}
                    if arm=='IV':
                        control=tuple(replace(b,adjacency=torch.eye(len(b.plan.space_ids))) for b in vb)
                        rows[key]['identity_graph_control']=metrics(model,control,ds)
                    file=out/(key+'.pt');torch.save(model.state_dict(),file);checkpoints[key]=sha(file)
                    write(out/'validation.json',rows);print(key,e,m['overall']['recall'],flush=True)
        write(out/'lock.json',{'manifest_sha256':sha(out/'manifest.json'),'validation_sha256':sha(out/'validation.json'),'checkpoint_sha256':checkpoints,'test_policy':'score all predeclared conditions exactly once; no posttest tuning'})
        print('TRAIN COMPLETE LOCKED',flush=True);return
    assert args.mode=='test'
    lock=read_json(out/'lock.json')
    assert sha(out/'manifest.json')==lock['manifest_sha256'] and sha(out/'validation.json')==lock['validation_sha256']
    assert read_json(out/'manifest.json')==json.loads(json.dumps(manifest))
    assert len(lock['checkpoint_sha256'])==21
    for k,h in lock['checkpoint_sha256'].items():assert sha(out/(k+'.pt'))==h
    marker=out/'test_started.json'
    with marker.open('x',encoding='utf-8') as f:json.dump({'lock_sha256':sha(out/'lock.json')},f)
    test=ds.plans('test');assert len(test)==12
    te,h=planning(ds,'test',hist,hfit,test,index)
    result={}
    for key in lock['checkpoint_sha256']:
        arm,name,seed=key.split('_');bb=batches(te[arm],arm);model=make(name,bb[0].features.shape[1],arm)
        model.load_state_dict(torch.load(out/(key+'.pt'),map_location='cpu',weights_only=True))
        result[key]={'metrics':metrics(model,bb,ds)}
        if arm=='IV':result[key]['identity_graph_control']=metrics(model,tuple(replace(b,adjacency=torch.eye(len(b.plan.space_ids))) for b in bb),ds)
        print('TEST',key,result[key]['metrics']['overall']['recall'],flush=True)
    write(out/'test.json',{'results':result,'proxy_hashes':h,'test_ids':[p.sample_id for p in test],'diagnostics':{a:diagnostics(te[a]) for a in ARMS},'lock_sha256':sha(out/'lock.json')})
if __name__=='__main__':main()

