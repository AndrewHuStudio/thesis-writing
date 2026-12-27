"""Clean v2 five-fold retrospective comparison. Existing data and model files read-only."""
import argparse, json, hashlib, math, sys, random, warnings
from pathlib import Path
from dataclasses import replace
from collections import Counter, defaultdict
from statistics import mean,stdev
import numpy as np
import torch
from torch import nn
from shapely.geometry import Polygon
from shapely import make_valid
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'experiments'/'hierarchy-v1-proxy'))
from experiment import StableFrequency, Neural, fit_historical, historical, append
from adapter import bind_frozen
from training.data import ResearchDataset,prepare_plan,read_json,DATASET
from training.engine import fit
from evaluation.ranking_diagnostics import ValidationRanking,budget_counts,summarize_budget
from evaluation.relation_metrics import rank_weights,score_candidate_chunks,candidate_labels
from evaluation.selection_metrics import threshold_metrics
from models.relation import pair_key
from prior_rules_p1 import Space,build_edges,RULE_FAMILY
BASE=ROOT.parent/'p-平面标注与数据处理'
CLEAN=BASE/'geometry-clean-v2-20261225'/'full-final'
INTEG=BASE/'annotation-qa-v1-20261225'/'integrated'
PROXY=BASE/'hierarchy-v1-20261225'/'full'/'design_proxy'
SEEDS=(20261207,20261208,20261209)
CFG={'hidden':64,'epochs':15,'learning_rate':.001,'frequency_strength':4.,'budget_per_node':1.}
MODES=('design','conditional')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,obj):p.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')
def val_or_none(x):return float(x) if np.isfinite(x) else None
def induced(p,ids):
    old={s:i for i,s in enumerate(p.space_ids)}
    rows=[old[s] for s in ids]; remap={j:i for i,j in enumerate(rows)}
    def keep(pairs):return tuple(sorted((remap[a],remap[b]) for a,b in pairs if a in remap and b in remap))
    return replace(p,space_ids=tuple(ids),node_features=p.node_features[rows].copy(),prior_edges=(),positive_pairs=keep(p.positive_pairs),negative_pairs=keep(p.negative_pairs))
def pure_proxy(p,doc,index):
    # filter original node features; regenerate existing rules on eligible inventory, no source true graph.
    nodeby={r['space_id']:r for r in doc['nodes']}; ns=[nodeby[i] for i in p.space_ids]
    spaces=[Space(*(n[k] for k in ('type','level','known','scope','functional_zone'))) for n in ns]
    ed,_=build_edges(spaces)
    source={'nodes':ns,'edges':[dict(source=p.space_ids[i],target=p.space_ids[j],rule=r,family=RULE_FAMILY[r],kind='design_prior') for i,j,r in ed]}
    return bind_frozen(p,source,index,build_edges,Space,RULE_FAMILY)
def shape(poly):
    try:
        g=Polygon(poly)
        if not g.is_valid:g=make_valid(g)
        if g.is_empty or g.area<=0 or g.length<=0:return None
        box=g.minimum_rotated_rectangle
        if box.area<=0:return None
        xy=np.array(box.exterior.coords);lengths=np.linalg.norm(np.diff(xy,axis=0),axis=1);short=float(lengths.min())
        if short<=0:return None
        return g.area, float(lengths.max()/short), min(1.,4*math.pi*g.area/g.length**2),g.area/box.area,np.array(g.centroid.coords[0]),np.array(g.bounds)
    except (ValueError,AttributeError,TypeError):return None
def readplan(orig,index):
    a=CLEAN/orig.sample_id/'display_geometry.json';b=INTEG/orig.sample_id/'integrated.json';c=PROXY/f'{orig.sample_id}.json'
    ca,ib,pr=read_json(a),read_json(b),read_json(c)
    assert ca['sample_id']==ib['sample_id']==pr['sample_id']==orig.sample_id
    elig={r['id'] for r in ca['rooms']}
    assert elig<=set(orig.space_ids)
    ids=[i for i in orig.space_ids if i in elig];p=induced(orig,ids)
    proxy=pure_proxy(p,pr,index)
    # Check direct label projection against final clean geometry export; it is never input to predictors.
    expected={tuple(sorted((ids[i],ids[j]))) for i,j in p.positive_pairs}
    audit={tuple(sorted(x)) for x in ca['display_reviewed_access_edges']}
    assert expected==audit,(p.sample_id,len(expected),len(audit))
    # Only original polygons and original observed_region_ids; never suggested/group/screen fields.
    rooms={r['space_id']:r for r in ib['rooms']};assert set(ids)<=rooms.keys()
    obs={r['region_id']:r for r in ib['observed_regions']}
    raw=[shape(rooms[i]['geometry']['polygon_px']) for i in ids]
    valid=[r for r in raw if r is not None]
    assert valid
    bounds=np.array([r[5] for r in valid]);origin=bounds[:,:2].min(0);width=float(bounds[:,2].max()-origin[0]);area_total=sum(r[0] for r in valid)
    assert width>0 and area_total>0
    idrow={i:j for j,i in enumerate(ids)}; region=[]; f=[];boxes=[];centers=[]
    for i,r in zip(ids,raw):
        rids=rooms[i]['observed_region_ids']; region.append(tuple(sorted(rids)))
        ext=[np.nan,np.nan]
        if len(rids)==1 and rids[0] in obs:
            mm=[idrow[x] for x in obs[rids[0]]['member_space_ids'] if x in idrow]
            assert idrow[i] in mm
            ext=[len(mm)/len(ids),sum(raw[x][0] for x in mm if raw[x] is not None)/area_total]
        if r is None:
            f.append([np.nan]*4+ext+[np.nan]*2);boxes.append([np.nan]*4);centers.append([np.nan]*2)
        else:
            ar,asp,comp,rect,ct,bb=r
            cn=(ct-origin)/width;bn=(bb-np.tile(origin,2))/width
            f.append([ar/area_total,asp,comp,rect]+ext+cn.tolist());boxes.append(bn);centers.append(cn)
    return proxy,np.array(f),np.array(boxes),np.array(centers),region,{'clean':sha(a),'integrated':sha(b),'proxy':sha(c)}
def folds(ds,allplans):
    gs=defaultdict(list)
    for p in allplans: gs[ds.source_group(p.sample_id)].append(p)
    rng=random.Random(SEEDS[0]);keys=list(sorted(gs));rng.shuffle(keys);keys.sort(key=lambda k:-len(gs[k]))
    counts=[Counter() for _ in range(5)];out=[[] for _ in range(5)]
    for k in keys:
        c=Counter(p.sample_class for p in gs[k]);i=min(range(5),key=lambda j:(sum(counts[j][s]*n for s,n in c.items()),len(out[j]),j))
        counts[i].update(c);out[i].extend(p.sample_id for p in gs[k])
    assert len(set().union(*map(set,out)))==110 and sum(map(len,out))==110
    return [sorted(x) for x in out]
def hist_fit(records):
    # existing prior helper uses group medians and support; 6 dims not target.
    return fit_historical([(p,g,a[:,:6]) for p,g,a in records])
def hist_features(p,state):return historical(p,state)
def fit_q(records):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',RuntimeWarning)
        return np.nanquantile(np.concatenate([a for _,_,a in records]),[1/3,2/3],axis=0)
def bin_features(a,q):
    c=np.where(np.isfinite(a)&np.isfinite(q).all(0),((a>q[0]).astype(int)+(a>q[1]).astype(int)),3)
    return np.eye(4,dtype=np.uint8)[c].reshape(len(a),-1)
class Context:
    def __init__(self,bits):self.bits=torch.from_numpy(bits.astype(np.uint8))
    def select(self,pairs):return self.bits[pairs[:,0],pairs[:,1]].to(torch.float32)
def semantic_context(p):
    x=p.node_features; n=len(x);bits=np.zeros((n,n,7),np.uint8)
    for j,(lo,hi) in enumerate(((59,74),(49,59))):
        f=x[:,lo:hi];known=f.sum(1)==1
        both=known[:,None]&known[None,:]; same=(f.argmax(1)[:,None]==f.argmax(1)[None,:])&both
        bits[:,:,2*j]=same;bits[:,:,2*j+1]=both
    for i,j,r in p.prior_edges:
        k=('local','business','circulation').index(RULE_FAMILY[r])+4;bits[i,j,k]=bits[j,i,k]=1
    return bits
def layout_context(p,boxes,centers,regions):
    n=len(p.space_ids)
    dist=np.linalg.norm(centers[:,None,:]-centers[None,:,:],axis=-1)
    gap=np.linalg.norm(np.maximum(0,np.maximum(boxes[:,None,:2]-boxes[None,:,2:],boxes[None,:,:2]-boxes[:,None,2:])),axis=-1)
    def db(a,thresholds):
        return np.eye(4,dtype=np.uint8)[np.where(np.isfinite(a),np.digitize(a,thresholds),3)]
    rg=np.zeros((n,n,2),np.uint8)
    for i in range(n):
        for j in range(i+1,n):
            both=bool(regions[i]) and bool(regions[j]); same=both and bool(set(regions[i])&set(regions[j]))
            rg[i,j]=rg[j,i]=(same,both)
    # two cutpoints yield 3 categories + missing. bbox-near edges not real doors.
    bits=np.concatenate([semantic_context(p),db(dist,[.05,.2]),db(gap,[.005,.05]),rg],axis=-1)
    near=np.isfinite(gap)&(gap<=.005);np.fill_diagonal(near,False)
    e=set((i,j,r) for i,j,r in p.prior_edges);existing={(i,j) for i,j,_ in e}
    for i in range(n):
        jj=np.flatnonzero(near[i])
        if not len(jj):continue
        th=np.sort(dist[i,jj])[min(3,len(jj)-1)]
        for j in jj[dist[i,jj]<=th]:
            a,b=sorted((i,int(j)))
            if (a,b) not in existing:e.add((a,b,'bbox-near'))
    return bits,tuple(sorted(e))
class Freq(StableFrequency):
    def keys(self,enc,pairs):
        sig,use,ctx=enc;packed=np.packbits(ctx.select(pairs).to(torch.uint8).cpu().numpy(),axis=1)
        for (i,j),b in zip(pairs.tolist(),packed,strict=True):
            u=pair_key(use[i],use[j]); k=bytes(b).hex();yield(u,(u,k),(pair_key(sig[i],sig[j]),k))
class Net(Neural):
    def __init__(self,dims,width,graph):
        super().__init__(dims,CFG['hidden'],graph)
        h=CFG['hidden'];self.decode=nn.Sequential(nn.Linear(2*h+width,h),nn.ReLU(),nn.Linear(h,1))
def batch(p,bits):return replace(prepare_plan(p,torch.device('cpu')),pair_features=Context(bits))
def desc(p):
    n=len(p.space_ids);d=np.zeros(n,int);co=Counter();lab=Counter();pos=set(p.positive_pairs);neg=set(p.negative_pairs)
    for i,j,r in p.prior_edges:
        d[i]+=1;d[j]+=1;co[RULE_FAMILY.get(r,r)]+=1;lab['positive' if (i,j) in pos else 'negative' if (i,j) in neg else 'unknown']+=1
    return {'sample':p.sample_id,'class':p.sample_class,'nodes':n,'edges':len(p.prior_edges),'density':len(p.prior_edges)/max(1,n*(n-1)/2),'isolated':int((d==0).sum()),'degree_mean':float(d.mean()),'degree_max':int(d.max()),'families':dict(co),'label_overlap':dict(lab)}
def data_for(ds,sets,meta,mode):
    train=sets['train'];records=[(meta[i][0],ds.source_group(i),meta[i][1]) for i in train]
    hf=hist_fit(records); cross={g:hist_fit([r for r in records if r[1]!=g]) for g in {r[1] for r in records}} if mode=='design' else {}
    q=fit_q(records);result={}
    for split,ids in sets.items():
        rows=[]
        for i in ids:
            p,f,boxes,centers,region,_=meta[i]
            if mode=='design':
                fit_=cross[ds.source_group(i)] if split=='train' else hf
                ff=hist_features(p,fit_);bits=semantic_context(p);pp=append(p,ff)
                # Do not use target geometry or target labels for design features; mutation leaves output unchanged.
                altered=replace(p,positive_pairs=(),negative_pairs=())
                assert np.array_equal(hist_features(altered,fit_),ff) and np.array_equal(semantic_context(altered),bits)
            else:
                ff=bin_features(f,q);bits,edges=layout_context(p,boxes,centers,region);pp=replace(append(p,ff),prior_edges=edges)
            rows.append(batch(pp,bits))
        result[split]=tuple(rows)
    return result
def score(model,bats,ds,archive=None,identity=False):
    rows=[];groups=defaultdict(list);classes=defaultdict(list);labs=[];scores=[]
    support=Counter();payload={}
    for b in bats:
        actual=replace(b,adjacency=torch.eye(len(b.plan.space_ids))) if identity else b
        pairs,logit=score_candidate_chunks(model,actual);pairs=pairs.numpy();sc=logit.numpy();lab=candidate_labels(b,pairs)
        assert np.isfinite(sc).all()
        prior=np.zeros((len(b.plan.space_ids),)*2,bool)
        for i,j,r in b.plan.prior_edges:prior[i,j]=True
        row=budget_counts(b,lab,prior[tuple(pairs.T)],sc,1.)
        groups[ds.source_group(b.plan.sample_id)].append(row);classes[b.plan.sample_class].append(row);rows.append(row);labs.append(lab);scores.append(sc)
        if archive is not None:
            key=b.plan.sample_id;payload[key+'_pairs']=pairs;payload[key+'_labels']=lab;payload[key+'_scores']=sc;payload[key+'_ids']=np.array(b.plan.space_ids)
    if archive is not None:np.savez_compressed(archive,**payload)
    source={g:summarize_budget(v) for g,v in groups.items()}
    return {'overall':summarize_budget(rows)|threshold_metrics(np.concatenate(labs),np.concatenate(scores)),'source_macro_recall':mean(r['recall'] for r in source.values() if r['recall'] is not None),'by_source':source,'by_class':{k:summarize_budget(v) for k,v in classes.items()}}
def qa(d):
    for split in d['design']:
        for x,y in zip(d['design'][split],d['conditional'][split],strict=True):
            assert x.plan.space_ids==y.plan.space_ids and torch.equal(x.pairs,y.pairs) and torch.equal(x.labels,y.labels) and torch.equal(x.candidates(),y.candidates())
    b=next(x for x in d['conditional']['val'] if x.plan.prior_edges)
    dim=b.features.shape[1];width=b.pair_features.bits.shape[-1];torch.manual_seed(SEEDS[0]);m=Net(dim,width,False);g=Net(dim,width,True);g.load_state_dict(m.state_dict())
    ctx=b.graph_for(g);pairs=b.candidates()
    with torch.no_grad():
        assert torch.equal(m(b.features,ctx,pairs),g(b.features,(torch.eye(len(b.plan.space_ids)),ctx[1]),pairs))
        assert torch.allclose(g(b.features,ctx,pairs),g(b.features,ctx,pairs.flip(1)),atol=1e-7,rtol=1e-6)
        delta=float((g(b.features,ctx,pairs)-m(b.features,ctx,pairs)).abs().max());assert delta>1e-7
    return {'identity_and_swap':True,'propagation_max_logit_change':delta,'sample':b.plan.sample_id}
def main():
    ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['qa','run']);ap.add_argument('--out',required=True);args=ap.parse_args()
    out=Path(args.out);out.mkdir(parents=True,exist_ok=False)
    torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
    ds=ResearchDataset();index=read_json(DATASET/'features/node_features_index.json')
    ps=sum((list(ds.plans(s)) for s in ('train','val','test')),[]);meta={p.sample_id:readplan(p,index) for p in ps}
    counts={'nodes':sum(len(z[0].space_ids) for z in meta.values()),'positive':sum(len(z[0].positive_pairs) for z in meta.values()),'negative':sum(len(z[0].negative_pairs) for z in meta.values())}
    fs=folds(ds,ps);manifest={'config':CFG,'seeds':SEEDS,'outer_folds':fs,'counts':counts,'original_split_hash':ds.split_sha256,'code_sha':sha(Path(__file__)),'protocol_sha':sha(HERE/'PROTOCOL.md'),'dependency_hashes':{str(x.relative_to(ROOT)):sha(x) for x in (ROOT/'experiments'/'hierarchy-v1-proxy'/'experiment.py',ROOT/'experiments'/'hierarchy-v1-proxy'/'adapter.py',ROOT/'training'/'engine.py',ROOT/'training'/'data.py',ROOT/'evaluation'/'ranking_diagnostics.py',ROOT/'evaluation'/'relation_metrics.py',ROOT/'data_processing'/'research_dataset.py',ROOT/'data_processing'/'prior_rules_p1.py')},'source_hashes':{i:z[-1] for i,z in meta.items()}}
    write(out/'manifest.json',manifest);print('COUNTS',counts,'fold sizes',list(map(len,fs)),flush=True)
    for k in range(5):
        v=(k+1)%5;sets={'test':fs[k],'val':fs[v],'train':sorted(sum([fs[i] for i in range(5) if i not in (k,v)],[]))}
        gg={s:{ds.source_group(i) for i in ids} for s,ids in sets.items()};assert not any(gg[a]&gg[b] for a,b in [('train','val'),('train','test'),('val','test')])
        d={mode:data_for(ds,sets,meta,mode) for mode in MODES};check=qa(d)
        if k==0:
            # Replace held-out geometry/regions in memory and recompute entire design path.
            mm=dict(meta)
            for i in sets['val']+sets['test']:
                p,a,b,c,r,h=meta[i];mm[i]=(p,np.full_like(a,-12345),np.full_like(b,9999),np.full_like(c,-9999),[('fake',)]*len(r),h)
            altered=data_for(ds,sets,mm,'design')
            for split in sets:
                for old,new in zip(d['design'][split],altered[split],strict=True):
                    assert torch.equal(old.features,new.features) and torch.equal(old.pair_features.bits,new.pair_features.bits) and torch.equal(old.adjacency,new.adjacency)
            check['heldout_geometry_regions_perturbed_design_unchanged']=True
        folder=out/f'fold{k}';folder.mkdir();write(folder/'data.json',{'sets':sets,'qa':check,'graphs':{mode:{s:[desc(b.plan) for b in bats] for s,bats in z.items()} for mode,z in d.items()},'feature_dims':{mode:[d[mode]['train'][0].features.shape[1],d[mode]['train'][0].pair_features.bits.shape[-1]] for mode in MODES}})
        print('QA FOLD',k,check,flush=True)
        if args.mode=='qa':continue
        results={}
        for mode in MODES:
            tr,va,te=(d[mode][s] for s in ('train','val','test'));rank=ValidationRanking(va)
            for seed in SEEDS:
                for name in ('Frequency','MLP','GCN'):
                    torch.manual_seed(seed);model=Freq() if name=='Frequency' else Net(tr[0].features.shape[1],tr[0].pair_features.bits.shape[-1],name=='GCN')
                    best,h=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{mode}_{name}_{seed}'
                    torch.save(model.state_dict(),folder/(key+'.pt'))
                    vmetrics=score(model,va,ds);tmetrics=score(model,te,ds,folder/(key+'.npz'))
                    r={'best_epoch':best,'history':h,'val':vmetrics,'outer':tmetrics,'checkpoint_sha':sha(folder/(key+'.pt')),'prediction_sha':sha(folder/(key+'.npz'))}
                    if name=='GCN':r['identity_control']=score(model,te,ds,identity=True)
                    results[key]=r;write(folder/'results.json',results)
                    print('RESULT',k,key,best,round(tmetrics['overall']['recall'],5),flush=True)
        write(folder/'complete.json',{'count':len(results)})
    write(out/'complete.json',{'mode':args.mode,'folds':5})
if __name__=='__main__':main()


