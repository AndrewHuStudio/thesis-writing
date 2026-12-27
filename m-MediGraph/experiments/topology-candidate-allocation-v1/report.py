from pathlib import Path
import json,zipfile,hashlib,math
from collections import Counter,defaultdict
import numpy as np
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;E=P.parent
read=lambda p:json.loads(p.read_text(encoding='utf8'))
s=read(P/'summary.json');models=s['models'];m='QueryPath'
names={'QueryPath':'\u6e90\u6761\u4ef6\u8def\u5f84\u5377\u79ef','PathMLP':'\u8def\u5f84\u7279\u5f81MLP','Onehot62MLP':'\u539f62\u7ef4MLP','Onehot62GCN':'\u539f62\u7ef4GCN'}
stnames={'global':'\u5168\u5c40Top-K','typed_RRF':'\u65e2\u6709\u5206\u578bRRF','covered_quota':'\u8986\u76d6\u914d\u989d\uff0b\u9ad8\u5206\u6838\u5fc3'}
pct=lambda v:f'{100*v:.2f}%'
def ci(q,key):
 v=q[key+'_delta'];a,b=q[key+'_ci'];return f'{100*v:+.2f}pp [{100*a:+.2f}, {100*b:+.2f}]'
out=['# MediGraph\uff5c\u9762\u5411Topology\u7684\u5019\u9009\u56fe\u8c31\u9884\u7b97\u5206\u914d','## \u76ee\u6807\u4e0e\u5b9e\u9a8c\u8fb9\u754c',
'\u672c\u8f6e\u4e0d\u91cd\u8bad\uff0c\u4e0d\u66f4\u6539\u6a21\u578b\u5206\u6570\u6216\u5019\u9009\u5168\u96c6\u3002\u5c06\u5df2\u8bad\u7ec3\u768462\u7ef4\u8bed\u4e49\u53ca\u7a7a\u95f4\u7ec4\u7ec7\u3001\u5386\u53f2\u51e0\u4f55\u3001\u56fe\u7ed3\u6784\u5b66\u4e60\u6240\u5f97\u5206\u6570\uff0c\u8f6c\u6210Topology\u53ef\u6d88\u8d39\u7684\u5019\u9009\u56fe\u8c31\u3002\u7528\u51bb\u7ed35\u6298\u00d73\u79cd\u5b50\u7684110\u5f20\u3001105\u4e2a\u6765\u6e90\u7ec4\u771f\u5b9e\u6848\u4f8b\u9884\u6d4b\u5206\u6570\u8fdb\u884c\u4e00\u6b21\u9884\u767b\u8bb0\u63a2\u7d22\u6027\u91cd\u653e\u3002\u56db\u6a21\u578b\u4e09\u7b56\u7565\u4e09\u9884\u7b97\u517111,880\u7ec4\u6392\u5e8f\u7ed3\u679c\uff1b\u8bc4\u4ef7\u5bf9\u8c61\u662f\u5019\u9009\u5173\u7cfb\uff0c\u4e0d\u662f\u5b9e\u9645\u5df2\u5efa\u95e8\u6216\u6700\u7ec8\u5e73\u9762\u3002',
'\u65b0\u5206\u914d\u89c4\u5219\u9884\u5148\u56fa\u5b9a\uff1a40%\u9884\u7b97\u4fdd\u7559\u539f\u9884\u6d4b\u5168\u5c40\u9ad8\u5206\u6838\u5fc3\uff1b\u81f3\u591a40%\u5148\u8986\u76d6\u539f\u672c\u672a\u6d89\u53ca\u623f\u95f4\uff08\u4f18\u5148\u540c\u65f6\u8986\u76d6\u4e24\u4e2a\u8282\u70b9\uff0c\u518d\u586b\u5355\u4e2a\uff09\uff0c\u540c\u5177\u540d\u79d1\u5ba4\u3001\u516c\u5171\u63a5\u53e3\u3001\u4e1a\u52a1\u5148\u9a8c\u5173\u7cfb\u4e09\u4e2a\u5206\u578b\u54045%\u4e0b\u9650\uff08\u53ef\u7528\u65f6\uff09\uff0c\u5176\u4f59\u6309\u5168\u5c40\u9ad8\u5206\u8865\u9f50\u3002\u4e0e\u5168\u5c40Top-K\u53ca\u65e2\u6709typed RRF\u7528\u540c\u6837\u7684N/4N/8N\u8fb9\u6570\u3002\u672a\u5224\u5b9a\u7a7a\u95f4\u5bf9\u4e0d\u4f5c\u8d1f\u4f8b\uff0c\u5019\u9009\u5206\u6570\u662f\u672a\u6821\u51c6logit/\u987a\u5e8f\uff0c\u4e0d\u662f\u6982\u7387\u6216\u5df2\u9a8c\u8bc1\u95e8\uff0c\u516c\u5171\u9ad8\u9636\u67a2\u7ebd\u4e0d\u8bbe\u7edd\u5bf9\u786c\u5ea6\u6570\u4e0a\u9650\u3002',
'## \u5168\u90e8\u771f\u5b9e\u6848\u4f8b\uff1a4N\u9884\u7b97','| \u6a21\u578b | \u5206\u914d | \u53ec\u56de | \u8282\u70b9\u8986\u76d6 | \u5b64\u7acb\u7387 | Top10%\u8282\u70b9\u5ea6\u6570\u5360\u6bd4 |','|---|---|---:|---:|---:|---:|']
for a in names:
 for st in stnames:
  q=models[a][st]['4'];out.append('| '+names[a]+' | '+stnames[st]+' | '+' | '.join(pct(q[k]) for k in ['micro','node_coverage','isolation_rate','hub_share'])+' |')
out+=['','## \u6e90\u6761\u4ef6\u8def\u5f84\u5377\u79ef\uff1a\u4e09\u4e2a\u5019\u9009\u9884\u7b97','| \u9884\u7b97 | \u7b56\u7565 | \u53ec\u56de | \u8282\u70b9\u8986\u76d6 | \u5b64\u7acb\u7387 | \u67a2\u7ebd\u5360\u6bd4 | \u5df2\u786e\u8ba4\u57df\u7cbe\u786e\u7387 | \u672a\u5224\u5b9a\u5360\u6bd4 |','|---|---|---:|---:|---:|---:|---:|---:|']
for k in ('1','4','8'):
 for st in stnames:
  q=models[m][st][k];out.append('| '+k+'N | '+stnames[st]+' | '+' | '.join(pct(q[z]) for z in ['micro','node_coverage','isolation_rate','hub_share','known_precision','unknown_share'])+' |')
out+=['','## \u914d\u5bf9\u6765\u6e90\u7ec4\u7f6e\u4fe1\u533a\u95f4\uff08\u65b0\u89c4\u5219\u51cf\u57fa\u51c6\uff0c\u6e90\u6761\u4ef6\u6a21\u578b\uff09','| \u9884\u7b97 | \u57fa\u51c6 | \u53ec\u56de\u5dee | \u8282\u70b9\u8986\u76d6\u5dee |','|---|---|---|---|']
for k in ('1','4','8'):
 for st in ('global','typed_RRF'):
  q=s['comparisons'][f'{m}_{st}_{k}N'];out.append(f'| {k}N | {stnames[st]} | {ci(q,"recall")} | {ci(q,"coverage")} |')
out+=['','\u533a\u95f4\u6309105\u6765\u6e90\u7ec4\u914d\u5bf92000\u6b21\u91cd\u91c7\u6837\u3002\u6570\u636e\u5df2\u7ecf\u7528\u4e8e\u591a\u8f6e\u5b9e\u9a8c\uff0c\u672c\u8f6e\u6ca1\u6709\u65b0\u72ec\u7acb\u672a\u89c1\u6d4b\u8bd5\u96c6\u3002\u5168\u5c40\u6392\u5e8f\u4f7f\u7528\u56fa\u5b9a\u79cd\u5b50\u5b9e\u9645\u6253\u7834\u540c\u5206\uff0c\u53ef\u80fd\u4e0e\u65e7\u62a5\u544a\u7684\u540c\u5206\u671f\u671b\u6307\u6807\u5b58\u5728\u5fae\u5c0f\u5dee\u5f02\u3002','## 39\u5f20100+\u7a7a\u95f4\u6848\u4f8b\uff08\u6e90\u6761\u4ef6\u6a21\u578b\uff09','| \u9884\u7b97 | \u7b56\u7565 | \u53ec\u56de | \u8282\u70b9\u8986\u76d6 | \u67a2\u7ebd\u5360\u6bd4 |','|---|---|---:|---:|---:|']
for k in ('1','4','8'):
 for st in stnames:
  q=models[m][st][k]['large'];out.append('| '+k+'N | '+stnames[st]+' | '+' | '.join(pct(q[z]) for z in ['micro','node_coverage','hub_share'])+' |')
out+=['','## 4N\u5019\u9009\u5206\u5e03\u4e0e\u5206\u914d\u8017\u65f6\uff08\u6e90\u6761\u4ef6\u6a21\u578b\uff09','| \u7b56\u7565 | \u5176\u4ed6 | \u540c\u5177\u540d\u79d1\u5ba4 | \u516c\u5171\u63a5\u53e3 | \u4e1a\u52a1\u5148\u9a8c | \u6700\u5927\u5ea6\u6570 | \u5404\u56fe\u5ea6\u6570p95\u5747\u503c | \u5206\u914d\u8017\u65f6\u4e2d\u4f4d / p95(ms) |','|---|---:|---:|---:|---:|---:|---:|---|']
for st in stnames:
 q=models[m][st]['4'];out.append('| '+stnames[st]+' | '+' | '.join(pct(z['candidates']/q['budget']) for z in q['categories'])+f" | {q['max_degree']} | {q['degree_p95']:.2f} | {q['selection_p50']:.3f} / {q['selection_p95']:.3f} |")
q=models[m]['covered_quota']['4'];out+=[f"\u5171\u4eab\u6392\u540d\u9884\u5904\u7406\uff08\u4e00\u6b21\u751f\u6210\u5168\u5c40\u3001RRF\u53ca\u5206\u7c7b\u6392\u540d\uff09\u4e2d\u4f4d {q['ranking_p50']:.2f}ms\uff0cp95 {q['ranking_p95']:.2f}ms\uff1b\u5206\u914d\u8017\u65f6\u4ec5\u4e3a\u5df2\u6392\u540d\u5206\u6570\u7684\u672c\u673a\u5904\u7406\u65f6\u95f4\uff0c\u4e0d\u8ba1\u795e\u7ecf\u7f51\u7edc\u63a8\u7406\u3001\u5386\u53f2\u6570\u636e\u6784\u9020\u3001Topology\u5927\u6a21\u578b\u6216Layout\u6c42\u89e3\u3002\u6548\u7387\u8bc4\u4ef7\u4ec5\u6307\u5728\u56fa\u5b9a\u5019\u9009\u9884\u7b97\u548c\u5904\u7406\u65f6\u95f4\u4e0b\u7684\u5019\u9009\u8d28\u91cf\uff0c\u4e0d\u5ba3\u79f0\u63d0\u5347\u5b8c\u6574\u5e73\u9762\u751f\u6210\u901f\u5ea6\u3002"]
out+=['','## \u53ef\u6d88\u8d39\u7684\u5019\u9009\u56fe\u8c31\u63a5\u53e3','Topology-case-30.json\uff0892\u7a7a\u95f4\u3001368\u6761\u5019\u9009\uff09\u548cTopology-case-34.json\uff08131\u7a7a\u95f4\u3001524\u6761\u5019\u9009\uff09\u5747\u6765\u81ea\u9884\u5148\u9009\u5b9a\u771f\u5b9e\u5f52\u6863\u6d4b\u8bd5\u6848\u4f8b\u3002\u6bcf\u6761\u5019\u9009\u542bsource/target\u3001\u5019\u9009\u987a\u5e8f\u3001\u5168\u5c40\u5206\u6570\u987a\u5e8f\u3001\u672a\u6821\u51c6logit\u3001\u6392\u5e8f\u767e\u5206\u4f4d\u3001\u5206\u578b\u548c\u4fdd\u7559\u539f\u56e0\uff1b\u623f\u95f4\u9644\u539f\u8bbe\u8ba1\u524d\u540d\u79f0\u3001\u7528\u9014\u3001\u89d2\u8272\u3001\u5206\u533a\u4e0e\u8bed\u4e49\u63a8\u65ad\u6eaf\u6e90\uff1b\u53e6\u4fdd\u7559\u7ec4\u7ec7\u865a\u8282\u70b9\u3001\u5148\u9a8c\u623f\u95f4\u5173\u7cfb\u53ca\u5c42\u7ea7\u5173\u7cfb\uff0c\u4e0d\u5c06\u5176\u89e3\u91ca\u4e3a\u76f4\u63a5\u95e8\u3002\u8bb0\u5f55\u6a21\u578b\u7248\u672c\u3001\u6298\u3001\u79cd\u5b50\u3001\u6743\u91cd/\u9884\u6d4b/\u5148\u9a8c\u56fe\u6458\u8981\u3002\u9700\u6c42\u4efb\u52a1\u4e66\u6ca1\u6709\u8f93\u5165\u786c\u7ea6\u675f\u65f6\u660e\u786e\u7559\u7a7a\uff0c\u4f9bTopology\u53e6\u884c\u5904\u7406\u3002\u672a\u9009\u62e9\u5019\u9009\u5bf9\u8868\u793a\u672c\u9884\u7b97\u4e0b\u672a\u7528\u4e8e\u5ba1\u6838\uff0c\u4e0d\u4ee3\u8868\u65e0\u5173\u7cfb\uff1b\u5019\u9009\u4e0d\u80fd\u76f4\u63a5\u4f20\u4e3aLayout\u786c\u8fde\u901a\u547d\u4ee4\u3002\u56fe\u793a\u7684\u8282\u70b9\u4f4d\u7f6e\u7531\u8bed\u4e49\u5206\u7ec4\u548c\u623f\u95f4\u7f16\u53f7\u751f\u6210\uff0c\u4e0d\u662f\u88ab\u9884\u6d4b\u5bf9\u8c61\u7684\u771f\u5b9e\u51e0\u4f55\u3002']
qa=[]
for sid,ex in s['examples'].items():
 obj=read(P/f'Topology-case-{sid}.json');nodes={z['node_id'] for z in obj['nodes']};virtual={z['id'] for z in obj['organization_virtual_nodes']}
 assert len(nodes)==obj['room_count'] and not nodes&virtual
 assert obj['actual_access_labels_included'] is False and obj['actual_geometry_included'] is False
 assert len(obj['candidate_edges'])==min(4*len(nodes),obj['full_candidate_count']) and obj['hard_constraints']['provided'] is False
 keyset={('source','target')}
 seen=set()
 for i,e in enumerate(obj['candidate_edges'],1):
  assert e['candidate_rank']==i and e['source'] in nodes and e['target'] in nodes and e['source']!=e['target']
  assert 'label' not in e and e['status']=='unconfirmed_candidate_not_a_door'
  key=tuple(sorted([e['source'],e['target']]));assert key not in seen;seen.add(key)
  assert 1<=e['global_score_rank']<=obj['full_candidate_count'] and math.isfinite(e['ranking_logit'])
 expected={tuple(sorted((ex['nodes'][a],ex['nodes'][b]))) for a,b in ex['candidate_edges']['covered_quota']['edges']};assert expected==seen
 assert all(e['source'] in nodes|virtual and e['target'] in nodes|virtual for e in obj['design_prior_hierarchy_relations'])
 assert all(e['source'] in nodes and e['target'] in nodes for e in obj['design_prior_room_relations'])
 # Reference contract consumer: build adjacency for review only; not production solver.
 review=defaultdict(list)
 for e in obj['candidate_edges']:
  review[e['source']].append(e['target']);review[e['target']].append(e['source'])
 assert sum(map(len,review.values()))==2*len(seen)
 qa.append({'case':sid,'rooms':len(nodes),'candidates':len(seen),'nodes_with_candidate':len(review),'reference_contract_readback':True,'actual_geometry_or_access_label_in_candidate':False,'same_selected_pairs_as_replay':True,'production_integrated':False})
 q=ex['candidate_edges']['covered_quota']['metrics'];g=ex['candidate_edges']['global']['metrics'];out.append(f"\u6848\u4f8b{sid}\uff1a{len(nodes)}\u7a7a\u95f4\uff0c\u65b0\u7b56\u7565{len(review)}\u4e2a\u8282\u70b9\u83b7\u5f97\u5019\u9009\uff0c\u5df2\u77e5\u771f\u8fb9\u547d\u4e2d{q['tp']}/{q['positive']}\uff0c\u5168\u5c40\u7b56\u7565{g['tp']}/{g['positive']}\u3002\u5728\u63a5\u53e3\u793a\u4f8b\u4e2d\u4e0d\u8f93\u51fa\u8fd9\u4e9b\u771f\u5b9e\u6807\u7b7e\uff1b\u8bc4\u4ef7\u62a5\u544a\u72ec\u7acb\u8bb0\u5f55\u3002")
out+=['','\u4e24\u4efdJSON\u5747\u901a\u8fc7\u72ec\u7acb\u8bfb\u53d6\u3001\u623f\u95f4\u4e0e\u865a\u8282\u70b9ID\u3001\u5019\u9009\u8fb9\u552f\u4e00\u6027\u3001\u987a\u5e8f\u3001\u5019\u9009\u9884\u7b97\u3001\u4e0e\u91cd\u653e\u5b9e\u9645\u9009\u62e9\u4e00\u81f4\u3001\u5019\u9009\u56fe\u53c2\u8003\u6d88\u8d39\u8005\u53cd\u5411\u8ba1\u6570\u7b49\u6821\u9a8c\u3002\u6b63\u5f0fTopology\u63a5\u53e3\u6ca1\u6709\u4fee\u6539\u6216\u5728\u7ebf\u63a5\u5165\uff1b\u4e0d\u80fd\u628a\u79bb\u7ebf\u5951\u7ea6\u8bfb\u56de\u58f0\u79f0\u4e3a\u751f\u4ea7\u9a8c\u6536\u3002']
q=models[m]['covered_quota']['4'];base=models[m]['global']['4'];old=models[m]['typed_RRF']['4']
out+=['','## \u7ed3\u8bba',f"\u6e90\u6761\u4ef6\u6a21\u578b4N\u65b0\u7b56\u7565\u53ec\u56de{pct(q['micro'])}\uff0c\u5168\u5c40{pct(base['micro'])}\uff0c\u539f\u5206\u578bRRF{pct(old['micro'])}\uff1b\u8282\u70b9\u8986\u76d6\u5206\u522b{pct(q['node_coverage'])}\u3001{pct(base['node_coverage'])}\u3001{pct(old['node_coverage'])}\u3002\u8fd9\u662f\u5019\u9009\u5206\u914d\u5c42\u7684\u53d6\u820d\uff0c\u4e0d\u662f\u65b0GCN\u8bad\u7ec3\u6548\u679c\u3002\u4e0d\u540c\u9884\u7b97/\u5206\u914d\u9700\u540c\u65f6\u6743\u8861\u5019\u9009\u53ec\u56de\u3001\u8986\u76d6\u53ca\u6838\u9a8c\u8d1f\u62c5\u3002"]
out.append('\u63a8\u8350\u5148\u5c064N\u8986\u76d6\u914d\u989d\u5305\u7528\u4e8eTopology\u7684\u5019\u9009\u5ba1\u6838\u548c\u7ec4\u7ec7\u6784\u601d\uff0c\u82e5\u9700\u8981\u66f4\u9ad8\u53ec\u56de\u518d\u6269\u5927\u81f38N\u30021N\u5f3a\u6c42\u8986\u76d6\u4f1a\u660e\u663e\u635f\u5931\u53ec\u56de\uff0c\u4e0d\u5efa\u8bae\u30024N\u65b0\u7b56\u7565\u7684\u5019\u9009\u4ecd\u670989.01%\u5c5e\u4e8e\u516c\u5171\u63a5\u53e3\u5206\u7c7b\uff0c\u8bf4\u660e\u65e2\u6709\u6a21\u578b\u504f\u5411\u516c\u5171\u4ea4\u901a\u67a2\u7ebd\uff0c\u65e0\u6cd5\u628a\u5168\u90e8\u5019\u9009\u5f53\u6210\u771f\u5b9e\u8fde\u63a5\u56fe\u3002\u96f6\u5019\u9009\u5b64\u7acb\u4e0d\u7b49\u4e8e\u771f\u5b9e\u5168\u56fe\u8fde\u901a\uff0c\u4e5f\u4e0d\u4ee3\u8868\u79d1\u5ba4\u7ec4\u7ec7\u5408\u7406\u6216\u5df2\u7ecf\u5f62\u6210\u53ef\u4ea4\u4ed8\u5e73\u9762\u3002')
(P/'Topology-candidate-report.md').write_text('\n'.join(out),encoding='utf8');(P/'contract-readback.json').write_text(json.dumps(qa,indent=2,ensure_ascii=False),encoding='utf8')
font=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n);black='#222222';gray='#666666';red='#AD4048'
zone_label={'Z01':'\u516c\u5171\u5019\u8bca','Z02':'\u95e8\u8bca\u8bca\u5bdf','Z03':'\u68c0\u67e5\u533b\u6280','Z04':'\u6cbb\u7597\u5eb7\u590d','Z05':'\u836f\u4e8b','Z06':'\u6025\u8bca','Z07':'\u611f\u67d3','Z08':'\u5065\u5eb7\u4fdd\u5065','Z09':'\u4f4f\u9662','Z10':'\u624b\u672f','Z11':'\u533b\u62a4\u529e\u516c','Z12':'\u8f85\u52a9\u540e\u52e4','Z13':'\u8bbe\u5907','Z14':'\u4ea4\u901a','unknown':'\u672a\u5b9a\u5206\u533a','not_applicable':'\u672a\u5206\u533a'}
colors=['#879EB2','#70998F','#B6A384','#A8849D','#C28F77','#AC777D','#9C966C','#90AD80','#86A7AE','#B392B0','#8F96A8','#B8AF9F','#9E9FA3','#B5BCC4']
for sid,ex in s['examples'].items():
 ids=ex['nodes'];rooms=ex['rooms'];n=len(ids);groups=defaultdict(list)
 for i,id in enumerate(ids):groups[rooms[id].get('functional_zone','unknown')].append(i)
 keys=sorted(groups,key=lambda z:(not z.startswith('Z'),z));order=[];sector={}
 for z in keys:
  a=len(order);order+=sorted(groups[z],key=lambda i:(rooms[ids[i]].get('department_literal') or '',ids[i]));sector[z]=(a,len(order))
 im=Image.new('RGB',(2000,1250),'white');d=ImageDraw.Draw(im)
 d.text((55,30),f'\u6848\u4f8b {sid} \uff5c{n}\u4e2a\u7a7a\u95f4\u7684Topology\u5019\u9009\u56fe\u8c31',font=font(48),fill=black)
 d.text((55,100),'4N\u76f8\u540c\u9884\u7b97 \u00b7 \u5019\u9009\u8fb9\u4e0d\u662f\u5b9e\u9645\u901a\u884c\u95e8 \u00b7 \u8282\u70b9\u4f4d\u7f6e\u7531\u529f\u80fd\u5206\u7c7b\u548c\u7f16\u53f7\u751f\u6210',font=font(26),fill=gray)
 for j,st in enumerate(('global','covered_quota')):
  cx=520+j*970;cy=640;radius=350;pts={}
  for k,i in enumerate(order):
   a=-math.pi/2+2*math.pi*(k+.5)/n;pts[i]=(cx+radius*math.cos(a),cy+radius*math.sin(a))
  ov=Image.new('RGBA',im.size,(255,255,255,0));od=ImageDraw.Draw(ov)
  data=ex['candidate_edges'][st];deg=np.bincount(np.array(data['edges']).ravel(),minlength=n)
  for (u,v),c in zip(data['edges'],data['categories']):
   color=(173,64,72,70) if c==2 else (105,111,117,43) if c==0 else (70,100,115,76)
   od.line((pts[u],pts[v]),fill=color,width=2)
  im=Image.alpha_composite(im.convert('RGBA'),ov).convert('RGB');d=ImageDraw.Draw(im)
  for z,(a,b) in sector.items():
   clr=colors[int(z[1:])-1] if z in zone_label and z.startswith('Z') else '#B8B8B8'
   start=-90+360*a/n;end=-90+360*b/n
   box=(cx-radius-17,cy-radius-17,cx+radius+17,cy+radius+17)
   d.arc(box,start+1,end-1,fill=clr,width=12)
   ang=math.radians((start+end)/2);tx=cx+(radius+66)*math.cos(ang);ty=max(265,cy+(radius+66)*math.sin(ang))
   label=zone_label.get(z,z)
   if len(groups[z])>=4:d.text((tx,ty),label+' '+str(len(groups[z])),font=font(18),fill=black,anchor='mm')
   for i in groups[z]:
    x,y=pts[i];r=6 if deg[i] else 5;d.ellipse((x-r,y-r,x+r,y+r),fill=clr if deg[i] else 'white',outline=black,width=2)
  d.text((cx,175),stnames[st],font=font(34),fill=black,anchor='mm')
  q=data['metrics'];d.text((cx,220),f"{q['budget']}\u5019\u9009 \uff5c \u8986\u76d6 {q['covered']}/{n} \uff5c \u5b64\u7acb {q['isolated']}",font=font(24),fill=gray,anchor='mm')
  d.text((cx,1100),f"\u5df2\u786e\u8ba4\u76f4\u63a5\u8fb9\u547d\u4e2d {q['tp']}/{q['positive']} \uff5c \u67a2\u7ebd\u96c6\u4e2d {pct(q['hub_share'])}",font=font(25),fill=black,anchor='mm')
 d.text((55,1180),'\u5f69\u8272\u73af = \u529f\u80fd\u5206\u533a\uff1b\u7070/\u84dd\u7070/\u7ea2\u8fde\u7ebf = \u4e0d\u540c\u5019\u9009\u5173\u7cfb\u7c7b\u578b\uff1b\u7a7a\u5fc3\u8282\u70b9 = \u65e0\u5019\u9009\u3002\u771f\u5b9e\u901a\u884c\u8fb9\u4e0d\u7ed8\u5165\u9884\u6d4b\u56fe\u3002',font=font(24),fill=gray)
 im.save(P/f'Prediction-graph-case-{sid}.png')
# Concise performance chart
im=Image.new('RGB',(1550,1050),'white');d=ImageDraw.Draw(im)
d.text((45,25),'\u5019\u9009\u56fe\u8c31\u5206\u914d\uff1a\u540c\u9884\u7b97\u771f\u5b9e\u5bf9\u7167',font=font(42),fill=black);d.text((45,90),'\u6e90\u6761\u4ef6\u8def\u5f84\u5377\u79ef \u00b7 110\u5f20\u5e73\u9762 \u00b7 3\u4e2a\u5019\u9009\u9884\u7b97 \u00b7 \u4e0d\u91cd\u65b0\u8bad\u7ec3',font=font(25),fill=gray)
for col,(metric,title) in enumerate([('micro','\u786e\u8ba4\u76f4\u63a5\u8fb9\u53ec\u56de'),('node_coverage','\u8282\u70b9\u8986\u76d6'),('hub_share','Top10%\u8282\u70b9\u5ea6\u6570\u5360\u6bd4')]):
 x=60+col*510;d.text((x,160),title,font=font(28),fill=black)
 for i,k in enumerate(('1','4','8')):
  y=220+i*235;d.text((x,y),k+'N',font=font(23),fill=gray)
  for j,st in enumerate(stnames):
   q=models[m][st][k];v=q[metric];c=['#9A9A9A','#65798A',red][j];yy=y+43+j*48;d.rectangle((x,yy,x+v*355,yy+26),fill=c);d.text((x+v*355+7,yy-1),pct(v),font=font(20),fill=black)
for j,st in enumerate(stnames):
 x=55+j*420;d.rectangle((x,940,x+35,963),fill=['#9A9A9A','#65798A',red][j]);d.text((x+48,934),stnames[st],font=font(24),fill=black)
d.text((45,1005),'\u540c\u5019\u9009\u6570\u3002\u8282\u70b9\u8986\u76d6\u4e0d\u662f\u53ec\u56de\uff1b\u67a2\u7ebd\u96c6\u4e2d\u662f\u5ea6\u6570\u5206\u5e03\u63cf\u8ff0\uff0c\u4e0d\u4ee3\u8868\u533b\u7597\u6d41\u7ebf\u5408\u7406\u6027\u3002',font=font(22),fill=gray)
im.save(P/'Candidate-allocation-results.png')
with zipfile.ZipFile(P/'Topology-candidate-evidence.zip','w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
 for q in sorted(P.rglob('*')):
  if q.is_file() and q.suffix!='.zip' and '__pycache__' not in q.parts:z.write(q,str(q.relative_to(P)).replace('\\','/'))
print('\n'.join(out))

