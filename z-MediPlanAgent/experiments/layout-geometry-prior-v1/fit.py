"""Fit only original observed geometry from 66 train plans; no target geometry or access."""
import pathlib,json,collections,statistics,hashlib,math
from shapely.geometry import Polygon
P=pathlib.Path(__file__).resolve().parent;Z=P.parents[1];ROOT=Z.parent;D=ROOT/'p-平面标注与数据处理'
def read(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def write(f,x):f.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def key(t,n):
 if t=='hall':
  if any(a in n for a in ('候诊','等候','候药','等候区','Waiting','waiting')):return 'hall/waiting'
  if any(a in n for a in ('入口','门厅','大厅','接待','lobby','Lobby','entrance')):return 'hall/arrival'
 return t
def median(v):return statistics.median(v)
def fit():
 ar=read(Z/'experiments/local-prior-v12/inference.json'); ids=ar['training_ids'];assert len(ids)==66
 rows=collections.defaultdict(lambda:collections.defaultdict(list));group_data=collections.defaultdict(list);prov=[]
 for sid in ids:
  f=D/'geometry-v1-20261225'/'full'/sid/'geometry.json';ef=D/'organization-eligibility-v1-20261225'/'full'/sid/'training-view.json';g=read(f);e=read(ef);assert e['outer_fold'] not in (0,1)
  ids0=set(e['views']['expanded_complete_candidate']['space_ids']); gg=[r for r in g['spaces'] if r['id'] in ids0];total=sum(r['polygon_area_px2'] for r in gg);anchors=[r['polygon_area_px2'] for r in gg if r['type']=='consultation'];anchor=median(anchors) if anchors else None
  rec={x['space_id']:x for x in e['records']};pergroup=collections.defaultdict(list)
  for r in gg:
   typ=r['type'];a=r['polygon_area_px2'];rat=r['oriented_aspect_ratio'];poly=Polygon(r['polygon_px']);co=4*math.pi*poly.area/(poly.length**2) if poly.length>0 else None;re=r['rectangularity']
   if not (a>0 and rat and rat>=1 and co and re):continue
   obs=rec[r['id']].get('original_observed_region_ids',[])
   row=dict(aspect=rat,area_anchor_ratio=a/anchor if anchor else None,area_share=a/total,compactness=co,rectangularity=re)
   for t in {typ,key(typ,r['name'])}:rows[t][e['source_group']].append(row)
   # Only explicit observed SVG memberships contribute to group-area context; not inferred groups from target edges.
   if len(obs)==1:pergroup[obs[0]].append((typ,a))
  for group,rr in pergroup.items():
   if len(rr)<2:continue
   at=sum(v for _,v in rr);group_data[e['source_group']].append(dict(members=len(rr),relative_plan_area=at/total,room_shares=[a/at for _,a in rr]))
  prov.append(dict(id=sid,source_group=e['source_group'],geometry_sha=sha(f),mask_sha=sha(ef),consult_anchor_count=len(anchors),source_nodes=len(gg)))
 summary={}
 for t,gr in rows.items():
  dd={}
  for col in ('aspect','area_anchor_ratio','area_share','compactness','rectangularity'):
   sv=[median([r[col] for r in rr if r[col] is not None]) for rr in gr.values() if any(r[col] is not None for r in rr)]
   if len(sv)>=5:
    q=statistics.quantiles(sv,n=4,method='inclusive');dd[col]=dict(sources=len(sv),median=median(sv),q1=q[0],q3=q[2])
  if dd:summary[t]=dd
 assert len(set(x['source_group'] for x in prov))==65
 out=dict(training_ids=ids,source_groups=sorted(set(x['source_group'] for x in prov)),source_provenance=prov,source_profiles=summary,group_context=dict(groups=sum(map(len,group_data.values())),sources=len(group_data),median_relative_plan_area=median([median([r['relative_plan_area'] for r in z]) for z in group_data.values()]),applied_as_objective=False,reason='group inventory/scope varies; no comparable program conditioned group mapping verified'),semantic_mapping='original type plus explicit name role (hall/waiting or hall/arrival); no new taxonomy',units='dimensionless; pixels cancel; programme anchor supplied by current task converts relative area to a soft planning preference, not measured historical metres')
 write(P/'historical_priors.json',out);print('FIT',len(prov),len(out['source_groups']),len(summary),out['group_context'],flush=True)
 return out
def task_priors():
 pri=read(P/'historical_priors.json')['source_profiles']; d=read(Z/'experiments/local-prior-v11/phase1_seed43/contract.json')['compiled']; a=read(Z/'experiments/local-prior-v12/inference.json');types={r['space_id']:key(r['type'],r['name']) for r in a['nodes']}
 types.update({k:('hall/arrival' if k=='arrive' else 'corridor') for k,n in d['graph']['nodes'].items() if k not in types})
 targets=[v['programme_target'] for k,v in d['sizes'].items() if types.get(k)=='consultation'];anchor=median(targets)
 out={}
 for k,t in types.items():
  s=pri.get(t,{});s=s if s else pri.get(t.split('/')[0],{}); r=s.get('aspect',{});area=s.get('area_anchor_ratio',{})
  if not r or not area:continue
  # Only room-level and waiting priors enter objective; public skeleton geometry spans are independently contracted.
  if d['graph']['nodes'][k]['kind']=='traffic':continue
  out[k]=dict(type=t,aspect=r['median'],area_anchor_ratio=area['median'],area_target=area['median']*anchor,support_aspect=r['sources'],support_area=area['sources'],aspect_iqr=[r['q1'],r['q3']],area_iqr=[area['q1'],area['q3']])
 write(P/'task46_priors.json',dict(anchor_programme_target=anchor,nodes=out,used=len(out),reason='No public skeleton widths/shape changed by historical preferences; standalone prior terms are optional; same hard task bounds'))
 print('TASK',len(out),anchor,flush=True)
if __name__=='__main__':fit();task_priors()
