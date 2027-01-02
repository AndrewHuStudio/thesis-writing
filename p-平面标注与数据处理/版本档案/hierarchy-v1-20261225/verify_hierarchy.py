import pathlib,json,hashlib,collections,argparse
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(root,out):
 m=read(out/'manifest.json');assert len(m['samples'])==110 and m['partition_counts']=={'train':88,'val':10,'test':12}
 assert all(sha(root/f)==h for f,h in read(out/'source-freeze.json').items())
 counts=collections.Counter()
 for s in m['samples']:
  sid=s['sample_id'];o=out/'observed'/f'{sid}.json';p=out/'design_proxy'/f'{sid}.json'
  assert sha(o)==s['files']['observed'] and sha(p)==s['files']['design_proxy']
  o,p=read(o),read(p)
  assert o['schema']=='mediplan.hierarchy.observed.v1' and p['schema']=='mediplan.hierarchy.design_proxy.v1'
  ids={n['space_id'] for n in o['nodes']};assert ids=={n['space_id'] for n in p['nodes']}
  assert all(n['department_instance_id'] is None for n in p['nodes'])
  assert all(set(n)=={'space_id','name','type','level','known','scope','functional_zone','department_instance_id','group_key','derivation_evidence'} for n in p['nodes'])
  assert all(e['source'] in ids and e['target'] in ids and e['source']!=e['target'] and e['kind']=='design_prior' for e in p['edges'])
  assert not set(p)&{'floor','regions','raw_typed_relations','frozen_reviewed_direct_access','frozen_supervision_scope','source_group'}
  assert o['floor']['building_envelope'] is None and o['floor']['organization_mode'] is None and o['floor']['metric_scale'] is None
  memberships={r['region_id']:set(r['member_space_ids']) for r in o['regions']}
  assert all(set(n['observed_region_ids'])=={k for k,v in memberships.items() if n['space_id'] in v} for n in o['nodes'])
  assert all(r['region_id'].startswith('obs:svg:') and r['source_region_id']!=r['region_id'] for r in o['regions'])
  counts['nodes']+=len(ids);counts['region_samples']+=bool(o['regions']);counts['regions']+=len(o['regions']);counts['region_members']+=sum(bool(n['observed_region_ids']) for n in o['nodes']);counts['prior_edges']+=len(p['edges'])
  counts['raw_relations']+=len(o['raw_typed_relations']);counts['reviewed_positives']+=len(o['frozen_reviewed_direct_access']['access'])
 assert counts=={'nodes':10523,'region_samples':44,'regions':352,'region_members':2991,'prior_edges':683,'raw_relations':12304,'reviewed_positives':10494},counts
 print('PASS: source hashes / 110 pairs / membership / design schema / frozen totals',dict(counts))
def preview(out,sid):
 o=read(out/'observed'/f'{sid}.json');p=read(out/'design_proxy'/f'{sid}.json')
 plt.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei','DejaVu Sans'];plt.rcParams['axes.unicode_minus']=False
 fig=plt.figure(figsize=(10,12),facecolor='white');gs=fig.add_gridspec(4,1,height_ratios=[.7,4.5,.75,2.0])
 a=fig.add_subplot(gs[0]);a.axis('off');a.text(0,.83,f'{sid} | 分层数据：历史观察 / 设计代理',fontsize=20,weight='bold',color='#25343a');a.text(0,.16,'真实观测与设计前信息严格隔离；复用原 taxonomy 0.4.0',fontsize=12,color='#62686c')
 a=fig.add_subplot(gs[1]);a.set_title('01  历史观测：房间与原SVG实际标记片区',loc='left',fontsize=14,weight='bold')
 x,y,X,Y=o['floor']['observed_coverage_bounds_px'];m=max(X-x,Y-y)*.04
 for n in o['nodes']:
  a.add_patch(Polygon(n['geometry']['polygon_px'],facecolor='#efefed',edgecolor='#777',linewidth=.35))
 for r in o['regions']:
  for q in r.get('outline_px') or []:a.add_patch(Polygon(q,fill=False,edgecolor='#a35959',linewidth=1.3))
 a.set_xlim(x-m,X+m);a.set_ylim(Y+m,y-m);a.set_aspect('equal');a.axis('off')
 a=fig.add_subplot(gs[2]);a.axis('off');n=len(o['nodes']);k=sum(bool(x['observed_region_ids']) for x in o['nodes']);s=f'房间 {n}   |   原标记片区 {len(o["regions"])}   |   可对应片区的房间 {k}'
 a.text(0,.78,s,fontsize=13,color='#25343a',weight='bold');a.text(0,.2,'红色轮廓来自原SVG，不是统一分区编号，也不代表已核实科室实例。' if o['regions'] else '原图未标记片区：未知，不推测建筑分区。',fontsize=10,color='#777')
 a=fig.add_subplot(gs[3]);a.set_title('02  设计代理：只用名称、用途、层级',loc='left',fontsize=14,weight='bold');a.axis('off');scope=sum(x['scope']!='unknown' for x in p['nodes']);zone=sum(x['functional_zone']!='unknown' for x in p['nodes'])
 for i,(label,q) in enumerate([('业务归属非未知',scope),('功能分区非未知',zone)]):
  yy=.76-i*.25;a.add_patch(plt.Rectangle((.35,yy),.6,.115,facecolor='#eee',transform=a.transAxes));a.add_patch(plt.Rectangle((.35,yy),.6*q/n,.115,facecolor='#a35959',transform=a.transAxes));a.text(0,yy+.057,label,va='center',fontsize=12);a.text(.97,yy+.057,f'{q}/{n}',va='center',fontsize=11)
 a.text(0,.26,f'既有规则先验边：{len(p["edges"])} 条    明确科室实例：0（无真实任务书）',fontsize=12,color='#25343a')
 a.text(0,.07,'设计代理不是实际任务书；无坐标、原图区域ID、真实通行或形制。',fontsize=10,color='#777')
 fig.subplots_adjust(left=.07,right=.90,top=.96,bottom=.05,hspace=.32);fig.savefig(out.parent/f'hierarchy-preview-{sid}.png',dpi=145);plt.close(fig)
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--root',type=pathlib.Path,required=True);a.add_argument('--output',type=pathlib.Path,required=True);a.add_argument('--previews',nargs='*',default=[]);args=a.parse_args();check(args.root,args.output)
 for sid in args.previews:preview(args.output,sid)

