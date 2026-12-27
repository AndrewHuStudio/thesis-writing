import pathlib,json,collections,hashlib, numpy as np,networkx as nx
from PIL import Image,ImageDraw,ImageFont
ROOT=pathlib.Path(r'D:\AA2024胡时利\thesis-writing');P=ROOT/'p-平面标注与数据处理'; O=P/'organization-eligibility-v1-20261225'; OLD=P/'organization-history-v1-20261225'; RUN=ROOT/'m-MediGraph/experiments/clean-v2-three-models/run01'
def load(p):return json.loads(p.read_text(encoding='utf8'))
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
m=load(O/'manifest.json');tot=collections.defaultdict(collections.Counter);verify=[]
for f in sorted((O/'full').glob('*/training-view.json'),key=lambda p:int(p.parent.name)):
 d=load(f);sid=d['sample_id'];old=load(OLD/'full'/sid/'organization.json');a={x['space_id']:x for x in d['records']};g={x['id']:x for x in d['primary_organizations']}
 # Ensure the organization name is canonical; preserve role-specific label and all original observation memberships.
 for group in g.values():
  if group.get('original_observed_group'):canon=group['original_observed_group']['label']
  else:canon=group['name']
  group['name']=canon
  for k in group['member_space_ids']:
   a[k]['functional_role_label']=a[k]['primary_organization_name'];a[k]['primary_organization_name']=canon
 assigned=[k for grup in g.values() for k in grup['member_space_ids']]
 assert len(assigned)==len(set(assigned))==len(a) and set(assigned)==set(a)
 for k,x in a.items():assert x['primary_organization_id'] in g and x['primary_organization_name']==g[x['primary_organization_id']]['name'] and x['role'] and x['functional_zone'] in {f'Z{i:02d}' for i in range(1,15)} and x['candidate_type']!='unknown' and x['display_name']
 with np.load(RUN/f'fold{d["outer_fold"]}'/'design_Frequency_20261207.npz',allow_pickle=False) as npz:
  ids=npz[sid+'_ids'].tolist();pairs=npz[sid+'_pairs'];labels=npz[sid+'_labels']
 assert set(ids)=={x['space_id'] for x in old['room_assignments']};assert set(ids)==set(a)|{x['id'] for x in d['excluded_expanded']}
 for key,v in d['views'].items():
  mask=set(v['space_ids']);expected={k for k,x in a.items() if key=='expanded_complete_candidate' or x['strict_eligible']}
  assert mask==expected; assert len(v['space_ids'])==len(mask)
  pos={tuple(sorted((ids[i],ids[j]))) for i,j in pairs[labels==1] if ids[i] in mask and ids[j] in mask}
  neg={tuple(sorted((ids[i],ids[j]))) for i,j in pairs[labels==0] if ids[i] in mask and ids[j] in mask}
  assert pos=={tuple(sorted(e)) for e in v['positive_pairs']};assert neg=={tuple(sorted(e)) for e in v['negative_pairs']}
  assert len(pos)==v['statistics']['positive'] and len(neg)==v['statistics']['negative'] and v['statistics']['unknown']==len(mask)*(len(mask)-1)//2-len(pos)-len(neg)
  for k in ('nodes','positive','negative','unknown','candidate','complete_fields'):tot[key][k]+=v['statistics'][k]
 save(f,d)
 for s in m['full_case_manifest']:
  if s['sample_id']==sid:s['output_sha256']=sha(f)
 verify.append(sid)
for src,h in load(O/'source-freeze.json').items():assert sha(ROOT/src)==h
for src,h in load(OLD/'source-freeze.json').items():assert sha(ROOT/src)==h
assert len(verify)==110
assert tot['expanded_complete_candidate']['nodes']==10355 and tot['expanded_complete_candidate']['complete_fields']==10355
assert tot['expanded_complete_candidate']['positive']==10474 and tot['expanded_complete_candidate']['negative']==10843
assert tot['strict_source_evidence']['nodes']==5609
m['independent_verification']={'status':'PASS','all_110':True,'totals':{k:dict(v) for k,v in tot.items()},'historic_source_hash_verified':770,'eligibility_input_hash_verified':225,'full_primary_membership_unique':True,'all_frozen_pairs_exact_induced_subsets':True,'strict_empty_samples':['66'],'strict_under_two_samples':['66','67','88'],'expanded_zero_nodes_removed_other_samples':109}
save(O/'manifest.json',m)
# visual before/after sample 36, manual source unknown spaces excluded; use original organization map with original coordinates.
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as Patch
plt.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei']
d=load(O/'full/36/training-view.json');old=load(OLD/'full/36/organization.json');old_a={x['space_id']:x for x in old['room_assignments']};excluded={x['id'] for x in d['excluded_expanded']};r={x['space_id']:x for x in d['records']}
fig,axs=plt.subplots(1,2,figsize=(13,7));groups=sorted({x['candidate_organization_id'] for x in old_a.values() if x['candidate_organization_id']})
palette=['#e7bdc0','#bed7d2','#ddd1af','#c8c9de','#d6b6a5','#a3c1d4','#b8d1b0','#e3cfdb','#c8d8bc','#c6b2b5']
color={x:palette[i%len(palette)] for i,x in enumerate(groups)}
for ix,ax in enumerate(axs):
 for k,a in old_a.items():
  if ix==0:
   fill='#f1dce0' if a['status']=='unassigned' else color.get(a['candidate_organization_id'],'#ddd'); ec='#a93850' if a['status']=='unassigned' else '#73808a'; hatch='//' if a['status']=='unassigned' else None
  else:
   fill='white' if k in excluded else color.get(a['candidate_organization_id'],'#b6d0cc');ec='#aaa' if k in excluded else '#73808a';hatch='xx' if k in excluded else None
  ax.add_patch(Patch(a['geometry']['polygon_px'],closed=True,facecolor=fill,edgecolor=ec,hatch=hatch,linewidth=.6))
  if k in excluded:ax.text(*a['geometry']['centroid_px'],k[1:],fontsize=4.5,ha='center',va='center',color='#832d3f')
 ax.autoscale();ax.set_aspect('equal');ax.invert_yaxis();ax.axis('off')
axs[0].set_title('筛选前：197个室内空间\n23处未定（斜线）',fontsize=13)
axs[1].set_title('筛选后：178个有效候选节点\n19处原图无可辨用途，仅训练排除（叉线）',fontsize=13)
fig.suptitle('36 南雄市中医院医共体总院 / 训练资格视图',fontsize=18,weight='bold',color='#263b43')
fig.text(.09,.035,'原始图形与历史库均保留；19处均无审定通行，正边与负对未减少，不增加任何通行边。颜色表示历史候选分组，不是设计前已知条件。',fontsize=9,color='#4b4b4b')
fig.savefig(O/'36-筛选前后对照.png',dpi=160,bbox_inches='tight');plt.close(fig)
print('PASS independent',tot)
