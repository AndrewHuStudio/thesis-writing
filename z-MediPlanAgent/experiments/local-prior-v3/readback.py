import json,sys,math
from pathlib import Path
from collections import defaultdict
from itertools import combinations
from statistics import mean,pstdev
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from shapely import box,union_all
from layout_engine.boundaries import enclosure,column_audit
from layout_engine.validation import measure,fingerprint
from layout_engine.journeys import journeys
from layout_engine.relations import link_report
from layout_engine.openings import common
from PIL import Image,ImageDraw,ImageFont
read=lambda p:json.loads(p.read_text(encoding='utf8'))
BASE=P.parent/'local-prior-v2';p=read(BASE/'caseB_input.json')['problem']
def metric(r,baseline):
 if 'readback' not in r:return dict(errors=r.get('errors'))
 t=r['study']['trials'][0];pl=t['plan'];o=r['topology']['intent'];q=measure(p,o,pl);paths,err=journeys(p,o,pl);rel=link_report(o,pl);e=enclosure(pl)
 assert not q['errors'] and not err and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
 assert o==baseline['topology']['intent'] and q==r['readback']['check']
 bp=baseline['study']['trials'][0]['plan'];assert bp['access']==pl['access']
 dp=lambda z:sorted((tuple(sorted([d['a'],d['b']])),d['kind']) for d in z['doors'] if d['kind']!='entry')
 assert dp(bp)==dp(pl)
 R=p['rooms'];groups=defaultdict(list)
 for k,b in pl['boxes'].items():
  if k in pl['groups']:groups[pl['groups'][k]].append(box(*b))
 unions={g:union_all(v) for g,v in groups.items()}
 inter=[]
 for a,b in combinations(unions,2):
  v=unions[a].envelope.intersection(unions[b].envelope).area
  if v>.0001:inter.append(dict(a=a,b=b,bbox_overlap_m2=round(v,3),occupied_overlap_m2=round(unions[a].intersection(unions[b]).area,5)))
 # Group envelopes may interlock with public spaces, measure separately.
 pub={k:box(*v) for k,v in pl['boxes'].items() if k not in pl['groups']}
 cross=[]
 for a,g in unions.items():
  for k,z in pub.items():
   v=g.envelope.intersection(z).area
   if v>.0001:cross.append(dict(group=a,public=k,envelope_overlap_m2=round(v,3),occupied_overlap_m2=round(g.intersection(z).area,5)))
 dims={k:[round(v[2]-v[0],3),round(v[3]-v[1],3)] for k,v in pl['boxes'].items() if k in R}
 # Identify per-group perpendicular depth variation by actual common waiting wall axis.
 depth={}
 for k,h in pl['access'].items():
  w=common(pl['boxes'][k],pl['boxes'][h]);assert w
  depth[k]=dims[k][w[0]]
 bygroup={g:dict(depths=sorted(set(depth[k] for k in depth if pl['groups'][k]==g)),area=[round(min(q['clear'][k] for k in R if pl['groups'].get(k)==g),2),round(max(q['clear'][k] for k in R if pl['groups'].get(k)==g),2)]) for g in groups}
 ratio={k:round(max(v)/min(v),3) for k,v in dims.items()}
 spacing=[[round(b-a,3) for a,b in zip(axis,axis[1:])] for axis in pl['grid']]
 # Same reference phase for all comparisons, independent from selected solver grid.
 grid_phase=2.4;pitch=7.5
 dists=[min((v-grid_phase)%pitch,pitch-((v-grid_phase)%pitch)) for k,vs in pl['boxes'].items() for v in vs]
 u=t['usage'];attempt=next((z for row in t.get('trace',[]) for z in row.get('tested',[]) if z.get('plan_id')==q['plan_id']),{})
 return dict(geometry=q['plan_id'],net=q['net'],footprint=q['footprint'],traffic=q['traffic_ratio'],unassigned_recess=e['unassigned_m2'],holes=e['axis_holes'],wall_cavities=e['wall_cavities_m2'],voids=e['voids'],other_recesses=e['other_recesses'],short_steps=len(e['short_steps']),shared_wall_m=e['shared_m'],columns=len(pl['columns']),column_conflicts=column_audit(pl),actual_grid_spacing=spacing,uniform_grid=all(abs(x-7.5)<.0001 for a in spacing for x in a),mean_face_to_fixed_grid=round(mean(dists),3),within_0_3_grid=sum(d<=.300001 for d in dists)/len(dists),room_dimensions=dims,aspect_mean=mean(ratio.values()),aspect_max=max(ratio.values()),group_depths=bygroup,group_envelope_interlocks=inter,group_public_envelope_interlocks=cross,occupied_overlap=round(sum(box(*v).area for v in pl['boxes'].values())-union_all([box(*v) for v in pl['boxes'].values()]).area,5),patient=u['journeys']['patient']['mean'],staff=u['journeys']['staff']['mean'],wait_max=u['journeys']['from_wait']['max'],entries=pl['entries'],warnings=u['warnings'],public_graph=r.get('readback',{}).get('relation',rel),selected_variants=attempt.get('alternatives'),requested_paths=len(paths),same_access=True,same_nonentry_openings=True,target_gap_m=r.get('readback',{}).get('target_gap_m'))
summary={}
for n in ['chain','ring']:
 b=read(BASE/f'caseB_{n}_prior.json');rs={'archive':b}
 for path in P.glob(n+'_*.json'):rs[path.stem.removeprefix(n+'_')]=read(path)
 summary[n]={k:metric(r,b) for k,r in rs.items()}
print({n:{k:{kk:v for kk,v in r.items() if kk in ['unassigned_recess','uniform_grid','mean_face_to_fixed_grid','group_envelope_interlocks','group_public_envelope_interlocks','group_depths','selected_variants','errors','patient','staff','target_gap_m']} for k,r in rows.items()} for n,rows in summary.items()},flush=True)
(P/'readback.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')

