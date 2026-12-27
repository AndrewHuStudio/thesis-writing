"""Supplement every historical room with provisional suggestion, never overwrite verified labels."""
import argparse,collections,json,hashlib,math,pathlib
from shapely.geometry import Polygon
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def add_dist(scores,counts,weight,why,ev):
 total=sum(counts.values())
 if total:
  for z,k in counts.items():
   if k>0:scores[z]+=weight*k/total;ev[z].append(dict(basis=why,frequency=k,support=total,weight=weight*k/total))
def add(scores,ev,z,w,why,**extra):
 scores[z]+=w;ev[z].append(dict(basis=why,weight=w,**extra))
def ranks(scores,vocab):
 return sorted(((k,float(v)) for k,v in scores.items() if k in vocab),key=lambda z:(-z[1],z[0]))
def main():
 a=argparse.ArgumentParser();a.add_argument('--root',type=pathlib.Path,required=True);a.add_argument('--output',type=pathlib.Path,required=True);args=a.parse_args();root=args.root.resolve();out=args.output.resolve();out.mkdir(exist_ok=False,parents=True)
 qa=out.parent/'full';hier=root/'p-平面标注与数据处理/hierarchy-v1-20261225/full';ds=root/'m-MediGraph/datasets';tax=read(ds/'taxonomy.json')
 Z={z:v['label'] for z,v in tax['functional_zones'].items() if z.startswith('Z')};T={t:v for t,v in tax['space_types'].items() if t not in {'unknown','courtyard','landscape'}};m=read(qa/'manifest.json');h=read(hier/'manifest.json');freeze={}
 ztl=collections.defaultdict(collections.Counter);zs=collections.defaultdict(collections.Counter);zt=collections.defaultdict(collections.Counter);tzl=collections.defaultdict(collections.Counter);tz=collections.defaultdict(collections.Counter);tl=collections.defaultdict(collections.Counter);zg=collections.Counter();tg=collections.Counter()
 # Global frequency priors exclusively use known train labels. Held-out context is only for retrospective annotation suggestions.
 for s in m['samples']:
  if s['partition']!='train':continue
  d=read(qa/'samples'/f'{s["sample_id"]}.json')
  for n in d['rooms']:
   z,t,l,sc=n['functional_zone'],n['type'],n['level'],n['scope']
   if z in Z:
    zg[z]+=1;zs[sc][z]+=1
    if t in T:zt[t][z]+=1;ztl[(t,l,sc)][z]+=1
   if t in T:
    tg[t]+=1;tl[l][t]+=1
    if z in Z:tz[z][t]+=1;tzl[(z,l)][t]+=1
 result=[];counts=collections.Counter();zone_counts=collections.Counter();type_counts=collections.Counter()
 for s in m['samples']:
  sid=s['sample_id'];qf=qa/'samples'/f'{sid}.json';of=hier/'observed'/f'{sid}.json';assert sha(qf)==s['sha256'];freeze[str(qf.relative_to(root))]=sha(qf);freeze[str(of.relative_to(root))]=sha(of)
  data=read(qf);obs=read(of);rr={n['space_id']:n for n in data['rooms']};gn={n['space_id']:n for n in obs['nodes']};points={k:gn[k]['geometry']['interior_point_px'] for k in rr};adj=collections.defaultdict(set)
  for x,y in data['relations']['frozen_reviewed_direct_access']['access']:adj[x].add(y);adj[y].add(x)
  room_zone=collections.defaultdict(collections.Counter);sample_zone=collections.Counter();region_map=collections.defaultdict(collections.Counter)
  for k,n in rr.items():
   z=n['functional_zone']
   if z in Z:
    sample_zone[z]+=1;room_zone[n['scope']][z]+=1
    for r in n['observed_region_ids']:region_map[r][z]+=1
  output=[]
  for k,n in rr.items():
   z,t,l,sc=n['functional_zone'],n['type'],n['level'],n['scope'];ev=collections.defaultdict(list);scores=collections.Counter();ts=collections.Counter();tev=collections.defaultdict(list)
   background=z=='not_applicable' or t in {'courtyard','landscape'} or l=='landscape'
   if background:
    chosen='not_applicable';ztop=[];zsup='existing_background_not_generated_room';name=n['display_name'];typ=t;ttop=[];tsup='source_background';confidence='source_non_room'
   else:
    if z in Z:
     chosen=z;ztop=[dict(zone=z,score=None,evidence=[dict(basis='frozen_existing_semantic_annotation')])];zsup='existing_source_label';confidence='existing_source_not_new_visual_verification'
    else:
     for e in n['candidate_evidence']:
      w={'name_type_lexical_candidate':9,'source_svg_review_region':12,'historical_reviewed_access_context':4}.get(e['basis'],1)
      add(scores,ev,e['zone'],w,e['basis'],details=e)
     for r in n['observed_region_ids']:add_dist(scores,region_map[r],7,'same_observed_region_known_zone_frequency',ev)
     # local historical evidence; not usable as design input
     nb=collections.Counter(rr[j]['functional_zone'] for j in adj[k] if rr[j]['functional_zone'] in Z and rr[j]['functional_zone']!='Z14' and rr[j]['scope']==sc and sc not in {'unknown','not_applicable'})
     add_dist(scores,nb,3,'reviewed_direct_access_neighbour_zone_frequency',ev)
     near=sorted((math.dist(points[k],points[j]),j) for j in rr if j!=k and rr[j]['functional_zone'] in Z and rr[j]['functional_zone']!='Z14' and (sc=='unknown' or rr[j]['scope']==sc))[:5]
     nearfreq=collections.Counter(rr[j]['functional_zone'] for _,j in near)
     add_dist(scores,nearfreq,1.8,'nearest_observed_annotation_context',ev)
     add_dist(scores,room_zone[sc],2.2 if sc!='unknown' else .8,'same_sample_known_scope_zone_distribution',ev)
     add_dist(scores,sample_zone,.7,'same_sample_zone_distribution',ev)
     add_dist(scores,ztl[(t,l,sc)],2.6,'train_known_type_level_scope_distribution',ev)
     add_dist(scores,zt[t],1.3,'train_known_type_zone_distribution',ev)
     add_dist(scores,zs[sc],1,'train_known_scope_zone_distribution',ev)
     add_dist(scores,zg,.1,'train_global_zone_fallback',ev)
     rz=ranks(scores,Z);assert rz;chosen=rz[0][0];ztop=[dict(zone=a,score=b,evidence=ev[a]) for a,b in rz[:3]]
     zsup='provisional_retroactive_annotation_not_ground_truth'
     strong=any(e['basis'] in {'name_type_lexical_candidate','source_svg_review_region'} for e in ev[chosen])
     confidence='medium_provisional' if strong and (len(rz)==1 or rz[0][1]>=1.4*rz[1][1]) and len(n['candidate_zones'])<=1 else 'low_provisional'
    if t!='unknown':
     typ=t;ttop=[dict(type=t,score=None,evidence=[dict(basis='frozen_existing_semantic_annotation')])];tsup='existing_source_type';name=n['display_name']
    else:
     add_dist(ts,tzl[(chosen,l)],3,'train_zone_level_type_distribution',tev);add_dist(ts,tz[chosen],1.7,'train_zone_type_distribution',tev);add_dist(ts,tl[l],1,'train_level_type_distribution',tev);add_dist(ts,tg,.1,'train_global_type_fallback',tev)
     # Same observed zone nearby type adds only weak support.
     nn=sorted((math.dist(points[k],points[j]),j) for j in rr if j!=k and rr[j]['functional_zone']==chosen and rr[j]['type'] in T and rr[j]['level']==l)[:3];add_dist(ts,collections.Counter(rr[j]['type'] for _,j in nn),.8,'nearest_existing_same_zone_same_level_type_hint',tev)
     rt=ranks(ts,T);assert rt;typ=rt[0][0];ttop=[dict(type=a,score=b,evidence=tev[a]) for a,b in rt[:3]];tsup='low_provisional_generic_type_not_identified';name='疑似'+T[typ]+' · '+k
   assert name.strip()
   output.append(dict(space_id=k,source_name=n['raw_name'],source_type=t,source_zone=z,source_scope=sc,source_level=l,suggested_name=name,suggested_type=typ,suggested_zone=chosen,zone_suggestion_status=zsup,type_suggestion_status=tsup,zone_confidence=confidence,zone_alternatives=ztop,type_alternatives=ttop,use_for_ground_truth=False if zsup.startswith('provisional') or tsup.startswith('low_provisional') else None,design_input_permitted=False,warning='Retrospective inference; not physical verification; no ground truth replacement'))
   counts['rooms']+=1;counts['background']+=background;counts['zone_estimated']+=z not in Z and not background;counts['type_estimated']+=t=='unknown' and not background;counts['zone_medium']+=confidence=='medium_provisional';counts['zone_low']+=confidence=='low_provisional';zone_counts[chosen]+=1;type_counts[typ]+=1
  f=out/f'{sid}.json';write(f,dict(schema='mediplan.annotation_suggestions.v1',sample_id=sid,partition=s['partition'],source_qa_sha256=sha(qf),source_observed_sha256=sha(of),rooms=output,original_labels_unchanged=True,training_eligibility='provisional suggestions may be separate weak supervision only after new validation protocol; held-out suggestions cannot be ground truth'))
  assert all(v['suggested_zone'] in Z or v['suggested_zone']=='not_applicable' for v in output)
  result.append(dict(sample_id=sid,rooms=len(output),estimated_zones=sum(v['zone_suggestion_status']=='provisional_retroactive_annotation_not_ground_truth' for v in output),estimated_types=sum(v['type_suggestion_status']=='low_provisional_generic_type_not_identified' for v in output),hash=sha(f)))
 report=dict(schema='mediplan.annotation_suggestions.v1',samples=result,totals=dict(counts),suggested_zone_counts=dict(zone_counts),suggested_type_counts=dict(type_counts),source_unchanged=all(sha(root/k)==v for k,v in freeze.items()),actual_verified_labels_added=0,actual_verified_edges_added=0,training_global_stats_from_train_only=True,ground_truth_modified=False)
 write(out/'manifest.json',report);write(out/'source-freeze.json',freeze);print(json.dumps({k:v for k,v in report.items() if k!='samples'},ensure_ascii=False))
if __name__=='__main__':main()

