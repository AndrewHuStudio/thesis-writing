"""Source-balanced design semantic completion with original zone vocabulary."""
from pathlib import Path
from collections import defaultdict,Counter
import sys, json, re, unicodedata
import numpy as np
from build import HERE,BASE,CLEAN,HIER,FOLD,ResearchDataset,read_json,write,sha,make_graph,check_invariance,stats,tp,legacy,flags,BOARDS,Space
INTEG=BASE/'annotation-qa-v1-20261225'/'integrated'
AMB={'unknown','corridor','toilet','office','staff_support','hall','storage','equipment_room','nurse_station','service_work_area','service','observation','vestibule','entrance','medication_preparation','patient_preparation','auxiliary_room','examination'}
def norm(n):
 return re.sub(r'[\d０-９一二三四五六七八九十]+[号#]?','',unicodedata.normalize('NFKC',n).replace(' ','')).strip(' -_()（）')
def keys(r):return (('name_type_level',norm(r['name']),r['type'],r['level']),('type_level',r['type'],r['level']),('type',r['type']))
def literal(r):
 n=r['name'];t=r['type']
 ctx=[(z,scope) for z,scope,words in [
 ('Z06','emergency',('急诊','抢救','急救')),('Z07','infectious_outpatient',('发热门诊','感染门诊','感染科','传染病')),('Z08','preventive_health',('体检','预防保健','健康管理','接种')),('Z09','inpatient',('住院','病房','病区')),('Z10',None,('手术','介入','围术期'))] if any(w in n for w in words)]
 if len(ctx)==1:return ctx[0][0],ctx[0][1],'literal_dedicated_context'
 if len(ctx)>1:return None,None,'explicit_context_conflict'
 # These are functions, not new categories. Generic internal corridors intentionally not inferred.
 role=[
 ('Z01',('候诊','挂号','收费','导医','门诊大厅','公共大厅','咨询台')),
 ('Z02',('诊室','诊察室','门诊诊察')),
 ('Z03',('检验','化验','影像','放射','CT','MRI','MR室','DR室','X光','B超','超声','心电','脑电','采血','内镜')),
 ('Z04',('处置','输液','注射','康复','换药','治疗室','理疗')),
 ('Z05',('药房','药库','取药','配药','药剂')),
 ('Z11',('行政办公','教学','会议','医护办公')),
 ('Z12',('污物','污洗','消毒供应','后勤','物流')),
 ('Z13',('配电','弱电','消防控制','电气','机电','风机房','强电','空调机房')),
 ('Z14',('交通核','楼梯','电梯','扶梯','公共通道','主通道','医疗街','主入口','门诊入口'))
 ]
 found=[z for z,words in role if any(w.casefold() in n.casefold() for w in words)]
 # Vertical core is the explicit independent vertical circulation role; ordinary corridor remains unknown.
 if t=='vertical_core' and r['level']=='core_block':found.append('Z14')
 found=list(sorted(set(found)))
 if len(found)>1:return None,None,'literal_function_conflict'
 if len(found)==1:
  scope='outpatient' if '门诊' in n and found[0] in ('Z02','Z03','Z04') else None
  if found[0]=='Z01' and any(v in n for v in ('门诊大厅','公共大厅','导医','挂号收费')):scope='shared_public_service'
  if found[0]=='Z14' and any(v in n for v in ('公共通道','主通道','医疗街','主入口')):scope='shared_public_service'
  if found[0]=='Z13':scope='institutional_operations'
  return found[0],scope,'literal_function'
 return None,None,'no_unambiguous_literal'
def hist_by_source(ids,room_dict,original,ds):
 grouped=defaultdict(lambda:defaultdict(Counter))
 for sid in ids:
  g=ds.source_group(sid)
  for r in room_dict[sid]:
   sem=original[sid].get(r['space_id'],{}); z=sem.get('functional_zone')
   if z in BOARDS and sem.get('known')=='confirmed':
    for k in keys(r):grouped[g][k][z]+=1
 return grouped
def fitted(grouped,exclude=None):
 counts=defaultdict(Counter);n=Counter();agree=defaultdict(Counter)
 for g,m in grouped.items():
  if g==exclude:continue
  for k,d in m.items():
   total=sum(d.values());n[k]+=1
   for z,c in d.items():counts[k][z]+=c/total
   for z,c in d.items():
    if c==max(d.values()) and list(d.values()).count(c)==1:agree[k][z]+=1
 return {k:{'sources':n[k],'ranked':[(z,v/n[k],agree[k][z]) for z,v in d.most_common()]} for k,d in counts.items()}
def predict(r,stats_):
 out=dict(r);evidence={'old_zone':r['functional_zone'],'old_scope':r['scope'],'zone_method':'preserved_old','scope_method':'preserved_old','candidates':[]}
 z,scope,why=literal(r)
 if r['scope']=='unknown' and scope:
  out['scope']=scope;evidence['scope_method']=why
 if r['functional_zone'] not in BOARDS and r['functional_zone']=='unknown':
  if z:
   out['functional_zone']=z;evidence['zone_method']=why
  elif why.endswith('conflict'):
   evidence['zone_method']=why
  else:
   for k in keys(r):
    s=stats_.get(k)
    if not s:continue
    z0,weight,agree=s['ranked'][0]
    if not evidence['candidates']:
     evidence['candidates']=[{'zone':z,'mean_source_probability':round(w,4),'agreeing_sources':a,'sources':s['sources'],'key_kind':k[0]} for z,w,a in s['ranked'][:4]]
    # No majority promotion for generic ambiguous functions; no physical context inferred.
    if r['type'] not in AMB and s['sources']>=5 and agree>=5 and weight>=.85:
     out['functional_zone']=z0;evidence['zone_method']='train_source_consensus';evidence['source_support']=s['sources'];evidence['probability']=weight;break
   if out['functional_zone']=='unknown':evidence['zone_method']='unresolved_with_candidates' if evidence['candidates'] else 'unresolved'
 return out,evidence
def graph_v2(base,nodes,st):
 enriched=[];ev={}
 for r in nodes:
  new,e=predict(r,st);enriched.append(new);ev[r['space_id']]=e
 a=make_graph(base,{})
 b=make_graph(enriched,{})  # enriched original taxonomy rules, then protect uncertain role pairs.
 old={tp(x['source'],x['target']):x for x in a['room_edges']}
 known={r['space_id']:r for r in enriched}
 fs={i:flags(r) for i,r in known.items()}
 types=Counter(r['type'] for r in enriched)
 rejected=0;added=0
 for e in b['room_edges']:
  i,j=e['source'],e['target'];k=tp(i,j)
  if k in old:continue
  # No arbitrary same-zone clique. Keep new room hypotheses only if actual named dept evidence or unambiguous
  # distinct role anchors in small non-competing inventory. Graph relation, never direct access.
  same=fs[i]['dep'] and fs[i]['dep']==fs[j]['dep'] and known[i]['type']!=known[j]['type']
  small=len(enriched)<=40 and len({f['dep'] for f in fs.values() if f['dep']})<=1 and known[i]['type']!=known[j]['type'] and (types[known[i]['type']]==1 or types[known[j]['type']]==1)
  explicit_public= ((fs[i]['public_hall'] and (fs[j]['intake'] or fs[j]['wait'])) or (fs[j]['public_hall'] and (fs[i]['intake'] or fs[i]['wait'])))
  if same or small or explicit_public:
   for rel in e['relations']:rel['v2_semantic_completion']=True
   old[k]=e;added+=1
  else:rejected+=1
 b['room_edges']=[old[k] for k in sorted(old)]
 b['semantic_completion']=ev;b['ambiguous_new_rule_edges_withheld']=rejected;b['new_room_edges_after_filter']=added
 return b,enriched
def evaluate(base,enriched,ev,truth):
 c=Counter();conf=Counter()
 for r,p in zip(base,enriched,strict=True):
  if r['functional_zone']!='unknown':continue
  c['previously_unknown']+=1; y=truth.get(r['space_id'],{}).get('functional_zone')
  z=p['functional_zone'];c['assigned']+=z in BOARDS
  method=ev[r['space_id']]['zone_method'];c['method:'+method]+=1
  if y in BOARDS:
   c['diagnostic_original_known']+=1
   if z in BOARDS:
    c['diagnostic_assigned']+=1;c['diagnostic_correct']+=(z==y);conf[(y,z)]+=1
 return dict(c),{f'{y}->{z}':n for (y,z),n in conf.items()}
def main():
 out=HERE/'output-v2';assert not out.exists();out.mkdir()
 ds=ResearchDataset();ps=sum((list(ds.plans(s)) for s in ('train','val','test')),[]);rooms={};original={};truth={};classes={};hashes={}
 for p in ps:
  sid=p.sample_id;pr=HIER/'design_proxy'/f'{sid}.json';cl=CLEAN/sid/'display_geometry.json';ing=INTEG/sid/'integrated.json'
  clean=read_json(cl);ids={r['id'] for r in clean['rooms']};nodes=[r for r in read_json(pr)['nodes'] if r['space_id'] in ids]
  assert len(nodes)==len(ids)
  b=read_json(ing);original[sid]={r['space_id']:r['baseline_semantics'] for r in b['rooms']} # never read suggestions, candidate groups, real edges.
  rooms[sid]=nodes
  truth[sid]=({tp(p.space_ids[i],p.space_ids[j]) for i,j in p.positive_pairs if p.space_ids[i] in ids and p.space_ids[j] in ids},{tp(p.space_ids[i],p.space_ids[j]) for i,j in p.negative_pairs if p.space_ids[i] in ids and p.space_ids[j] in ids})
  assert truth[sid][0]=={tp(*x) for x in clean['display_reviewed_access_edges']}
  classes[sid]=p.sample_class;hashes[sid]={'proxy':sha(pr),'integrated_baseline_semantics_container':sha(ing),'clean':sha(cl)}
 fs=read_json(FOLD)['outer_folds'];all_ids=sorted(rooms);all_hist=hist_by_source(all_ids,rooms,original,ds);full=fitted(all_hist)
 diagnosis=Counter(r['type'] for ns in rooms.values() for r in ns if r['functional_zone']=='unknown')
 names=Counter(r['name'] for ns in rooms.values() for r in ns if r['functional_zone']=='unknown')
 summary={'unknown_by_type':dict(diagnosis),'unknown_by_name_top50':names.most_common(50),'display':{},'folds':{},'source_hashes':hashes,'code_sha':sha(Path(__file__))}
 def run(sid,st,where,meta):
  n=rooms[sid];g,en=graph_v2(n,n,st);g.update(meta,sample_id=sid,sample_class=classes[sid])
  # Actual extra-field/row-order perturbation does not alter enriched semantic decisions.
  for r in n:
   altered=r|{'geometry':'fake','observed_region_ids':['fake'],'actual_edges':['fake'],'suggested':{'zone':'Z99'}}
   z,e=predict(altered,st);a,b=predict(r,st)
   assert all(z[k]==a[k] for k in ('functional_zone','scope')) and e==b
  ids=g['room_ids'];pos,neg=truth[sid];e={tp(x['source'],x['target']) for x in g['room_edges']}
  row=stats(ids,e,pos,neg)
  vr={x['source'] for x in g['hierarchy_edges'] if x['source'] in g['rooms']}
  row.update(virtual_room_covered=len(vr),withheld=g['ambiguous_new_rule_edges_withheld'],new_edges=g['new_room_edges_after_filter'],zone_unknown=sum(r['functional_zone']=='unknown' for r in en),scope_unknown=sum(r['scope']=='unknown' for r in en))
  counts,conf=evaluate(n,en,g['semantic_completion'],original[sid]);row['diagnostic']=counts;row['confusion']=conf;row['class']=classes[sid]
  write(where/f'{sid}.json',g);return row
 for sid in all_ids:
  summary['display'][sid]=run(sid,full,out/'display',{'mode':'all_source_display_only'})
 print('DISPLAY V2 COMPLETE',flush=True)
 for k in range(5):
  v=(k+1)%5;parts={'test':fs[k],'val':fs[v],'train':sorted(sum([fs[i] for i in range(5) if i not in(k,v)],[]))}
  groups={s:{ds.source_group(i) for i in ids} for s,ids in parts.items()};assert not any(groups[a]&groups[b] for a,b in [('train','val'),('train','test'),('val','test')])
  hh=hist_by_source(parts['train'],rooms,original,ds);assert set(hh)<=groups['train']
  f=fitted(hh);cross={g:fitted(hh,g) for g in groups['train']}
  rows={}
  for s,ids in parts.items():
   rows[s]={}
   for sid in ids:
    excluded=ds.source_group(sid) if s=='train' else None
    gset=sorted(g for g in hh if g!=excluded)
    rows[s][sid]=run(sid,cross[excluded] if excluded else f,out/f'fold{k}'/s,{'mode':'fold_train_only_mapping','fold':k,'split':s,'training_source_groups':gset,'excluded_training_source':excluded})
  summary['folds'][str(k)]=rows;print('FOLD V2 COMPLETE',k,flush=True)
 write(out/'summary.json',summary)
 print('V2 COMPLETE',flush=True)
if __name__=='__main__':main()

