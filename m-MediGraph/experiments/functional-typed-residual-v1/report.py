from pathlib import Path
import json,zipfile,hashlib,math
from statistics import mean
from collections import Counter
from PIL import Image,ImageDraw,ImageFont
import numpy as np
P=Path(__file__).resolve().parent;R=P/'run01';E=P.parent
r=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
s=r(P/'summary.json');m=r(R/'manifest.json');mods=['MatchedMLP','TypedGCN'];names=['匹配MLP（禁传播训练）','功能组团型GCN']
pct=lambda x:f'{x*100:.2f}%'
def v(model,key,metric='micro'):return s['models'][model][key][metric]['mean']
def vv(model,metric):return s['models'][model]['known_threshold'][metric]['mean']
def pp(x):return f'{x*100:+.3f}'
def ci(k,strategy):
 z=s['comparisons'][f'TypedGCN-MatchedMLP-{strategy}-{k}N'];return f"{pp(z['micro_delta'])}个百分点（95%配对来源组区间 [{pp(z['micro_ci95'][0])}, {pp(z['micro_ci95'][1])}]）"
diag=Counter();kind=Counter();old=Counter();maxgroup=0;large_n=0;large_stats=Counter()
for k in range(5):
 assert r(R/f'fold{k}'/'complete.json')['count']==6
 d=r(R/f'fold{k}'/'data.json');assert d['qa']['param_both']==r(R/f'fold{k}'/'results.json')['MatchedMLP_20261207']['parameters']==r(R/f'fold{k}'/'results.json')['TypedGCN_20261207']['parameters']
 for sid,z in d['graph']['test'].items():
  for x in ('rooms','virtual_new','grouped','group_links','named_link','public_links','typed_edges','changed_labels_permutation'):diag[x]+=z[x]
  kind.update(z['group_membership_by_kind'])
  gr=r(R/f'fold{k}'/'graphs'/f'{sid}.json');maxgroup=max(maxgroup,max([len(g['members']) for g in gr['functional_group_nodes']] or [0]))
  n=z['rooms'];large_n+=int(n>=100)
  if n>=100:large_stats.update({x:z[x] for x in ('rooms','grouped','virtual_new','group_links')})
  prior=r(E/'courtyard-corrected-v1/run01'/f'fold{k}'/'graphs'/f'{sid}.json');es=prior['room_edges'];old.update({'rooms':len(prior['rooms']),'room_edges':len(es),'room_active':len(set(x for e in es for x in (e['source'],e['target']))),'zero_room_edge_plans':int(not es),'named_dept':sum(bool(x.get('department_literal')) for x in prior['rooms'].values())})
assert diag['rooms']==old['rooms']==10356 and sum(kind.values())==diag['grouped']
ab=[]
for seed in m['seeds']:
 p=0;h={'on':0.,'off_same_weight':0.,'shuffled_same_weight':0.,'off_retrained':0.}
 for k in range(5):
  z=r(R/f'fold{k}'/'results.json');g=z[f'TypedGCN_{seed}'];b=z[f'MatchedMLP_{seed}']
  aa={'on':g['outer']['overall'],'off_same_weight':g['same_weight_message_off']['overall'],'shuffled_same_weight':g['same_weight_relation_shuffled']['overall'],'off_retrained':b['outer']['overall']}
  assert len({x['positive'] for x in aa.values()})==1;p+=aa['on']['positive']
  for mode,x in aa.items():h[mode]+=x['hits']
 assert p==10475;ab.append({'seed':seed,**{a:v/p for a,v in h.items()}})
replay=r(R/'fold0/readback.json');assert len(replay)==2 and all(x['sample']=='30' and x['delta']<=1e-6 for x in replay.values())
(P/'diagnostic_ablation.json').write_text(json.dumps({'graph':dict(diag),'base_graph':dict(old),'new_grouped_by_kind':dict(kind),'large_ge100':dict(large_stats),'large_plan_count':large_n,'max_subgroup_size':maxgroup,'ablations':ab,'readback':replay},ensure_ascii=False,indent=2),encoding='utf8')
out=['# MediGraph 功能组团与关系型残差传播：独立增益试验','',
'## 1. 病灶诊断与修复位置',
f"原H先验在110图中仅{old['room_edges']:,}条房间级语义边、{old['room_active']:,}/{old['rooms']:,}个空间接入（{pct(old['room_active']/old['rooms'])}），{old['zero_room_edge_plans']}张图没有房间边；具有明确字面科室名称的空间仅{old['named_dept']}个。上一局部GCN叠加小门控及高度数衰减，使消息与自身表示极为接近。新实验针对先验图分层组织、局部关系表达、传播机制及预算集中度；不改MediPlan Layout，也不把目标成品的真实门边作为先验。",
f"新图增加{diag['virtual_new']:,}个功能角色组团节点，{diag['grouped']:,}/{diag['rooms']:,}室可基于设计语义归入组团（{pct(diag['grouped']/diag['rooms'])}）：明确科室组{kind.get('department',0):,}、功能分区组{kind.get('zone',0):,}、共享公共组{kind.get('shared',0):,}。新组团间服务意图关系{diag['group_links']:,}条（{diag['named_link']:,}条明确科室内部；{diag['public_links']:,}条共享公共与科室组接口）。这些边均非真实通行边；未明确命名科室不凭空恢复物理组团。最大组团{maxgroup}室，仍有大型功能聚合，不能冒称每个真实科室均已识别。",
'改动仅存在独立实验目录。group_key/build_groups：按名称、类型、作用域与已有分区形成房间→功能子组→科室/分区/共享节点层级；augmented：增加相同角色、分组、功能协作及公共接口等12维对称候选对特征、节点局部组团组成；RelBlock：关系条件对角变换与共享线性变换、按接收节点×关系独立归一、弱度数衰减相对归一、残差门初始0.5；MatchedNet：自身表示与消息表示双通路，候选边可显式比较。禁传播匹配MLP使用同网络、同参数、同关系专家及所有相同局部结构输入，但只变换接收节点自身，不传入邻居状态。','',
'## 2. 公平性与训练',
f"110图、10,356空间、10,475已确认直接通行、10,843已复核非直接通行、914,943全部候选、893,625未判定。源组105、5折每轮66/22/22、固定3种子，隐藏层64、15轮、Adam .001、按验证1N召回最早最优轮。两模型节点{m['node_dims']}维、边{m['pair_bits']}维、严格同{r(R/'fold0/data.json')['qa']['param_both']:,}个参数，全部30次真实训练落盘。目标成品坐标、原真实边和事后组团不可作为模型输入；每折源组互斥、历史仅训练来源，每折一验证样本检查目标几何/真实标签扰动全特征路径不变，所有外折完整候选标签与已冻结修正版逐项相同。相同种子初始权重一致、消息关闭与匹配模型预测相同、端点互换不变。第30图实际权重重读预测复现。本轮沿用已见外折，为探索性比较而非独立盲测。",
'','## 3. 全候选正边召回与已判定关系指标（3种子均值）',
'| 模型 | 1N Recall | 2N | 4N | 8N | 4N类型RRF | 4N-RRF节点覆盖 |',
'|---|---:|---:|---:|---:|---:|---:|']
for a,n in zip(mods,names):out.append('| '+n+' | '+' | '.join(pct(v(a,k)) for k in ('global_1N','global_2N','global_4N','global_8N','typed_RRF_4N'))+' | '+pct(v(a,'typed_RRF_4N','node_coverage'))+' |')
out+=['','N为每图空间数；固定完整候选预算，全局同分处理为期望命中；4N类型RRF为共同后处理。以下指标只针对已复核关系，未判定空间对不作为负例，不能与上表召回混用。',
'| 模型 | AP | 阈值0.5 Recall | Precision | F1 | 1N完整候选未判定占比 |','|---|---:|---:|---:|---:|---:|']
for a,n in zip(mods,names):out.append('| '+n+' | '+' | '.join(pct(vv(a,k)) for k in ('average_precision','threshold_recall','threshold_precision','threshold_f1'))+' | '+pct(v(a,'global_1N','unknown_share'))+' |')
out+=['','## 4. 独立增益及消融',f"GCN－匹配MLP 1N配对微召回差：{ci(1,'global')}；4N类型RRF差：{ci(4,'typed_RRF')}。2000次按来源组重采样（105来源），三种子结果配对。"]
for key,lab in [('on','GCN正常消息'),('off_same_weight','同权重禁消息'),('shuffled_same_weight','同权重关系类型打乱（保持邻接和房间/虚拟端点方向）'),('off_retrained','禁消息匹配MLP重新训练')]:
 out.append(f'- {lab}：{pct(mean(x[key] for x in ab))}。')
out+=['关系打乱只做诊断，不代表可设计先验；同权重消融与重新训练的匹配MLP分别回答模型依赖和能力增益。','',
f'## 5. 大平面专项（≥100空间，{large_n}张图）',
f"新增有效语义组团覆盖{large_stats['grouped']:,}/{large_stats['rooms']:,}个空间（{pct(large_stats['grouped']/large_stats['rooms'])}）。",
'| 模型与预算 | 已知正边召回 | 所有房间覆盖 | 已判定候选查准率 | 未判定候选占比 | 端点前10%占用边端点预算 |',
'|---|---:|---:|---:|---:|---:|']
for a,n in zip(mods,names):
 for st,name in [('global_1N','1N全局'),('typed_RRF_4N','4N RRF')]:
  d=s['models'][a][st]['large_ge100'];out.append('| '+n+' '+name+' | '+' | '.join(pct(d[k]['mean']) for k in ('micro','node_coverage','known_precision','unknown_share','top10_endpoint_share'))+' |')
out+=['端点集中度采用固定可复现同分排序，统计每图连接最多10%端点占比后平均；RRF按相同预算规则，不是模型本身精度。','',
'## 6. 本轮结论与后续边界']
d=s['comparisons']['TypedGCN-MatchedMLP-global-1N']
if d['micro_ci95'][0]>0:out.append('在本探索性分组数据上，GCN相对参数严格匹配且同特征的MLP的1N配对区间为正，可作为后续真正独立任务检验的候选；仍不能证明真实建筑输出更好。')
elif d['micro_ci95'][1]<0:out.append('本轮1N完整候选指标上GCN显著低于匹配MLP，不应将仅强化消息传播当作模型突破。')
else:out.append('本轮1N完整候选的GCN–匹配MLP配对区间跨零，尚未证明独立传播优势。')
out+=['新增功能组团先验能否带来好处仍需在相同真实设计前任务条件下检验；已标注房间名称通常从成品归档转写，回顾性代理不等价于真实设计任务书。缺少明确科室或功能组织的真实任务不能靠现有名称规则凭空补齐。建议继续验证真实设计阶段的分组/共享空间组织，而不是继续堆训练轮次。生产权重、论文及原数据均未修改；不得直接把实验版GCN当作上线后的默认模型。',
'','复现文件：manifest/代码/协议、五折6权重与完整候选NPZ、候选功能组团图谱、summary.json、diagnostic_ablation.json。']
(P/'功能组团关系传播独立增益报告.md').write_text('\n'.join(out),encoding='utf8')
f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
im=Image.new('RGB',(1500,1100),'white');d=ImageDraw.Draw(im);black='#333333';red='#B23A3F';gray='#777777'
d.text((45,27),'功能组团型 GCN｜传播独立增益检验',font=f(42),fill=black);d.text((45,86),'110张平面 · 10356空间 · 五折×三种子 · 参数完全相同 · 同候选预算',font=f(25),fill=gray)
# Absolute recall curve (left) + ablation 1N bars (right)
x0=105;y0=675;w=660;h=480
for y in range(0,61,10):
 yy=y0-y/60*h;d.line((x0,yy,x0+w,yy),fill='#E6E6E6',width=2);d.text((x0-12,yy),f'{y}%',font=f(20),anchor='rm',fill=gray)
d.text((110,147),'完整候选微召回',font=f(28),fill=black)
for k,j in zip((1,2,4,8),range(4)):
 x=x0+26+j*(w-52)/3;d.text((x,y0+20),f'{k}N',font=f(22),anchor='mt',fill=black)
for a,c in zip(mods,[gray,red]):
 pts=[(x0+26+j*(w-52)/3,y0-v(a,f'global_{k}N')*100/60*h) for j,k in enumerate((1,2,4,8))]
 d.line(pts,fill=c,width=5)
 for x,y in pts:d.ellipse((x-6,y-6,x+6,y+6),fill=c)
d.text((840,147),'1N传播消融（微召回）',font=f(28),fill=black)
for j,(k,lab) in enumerate([('on','正常消息'),('off_same_weight','同权重禁消息'),('shuffled_same_weight','关系标签打乱'),('off_retrained','禁消息重训MLP')]):
 val=mean(x[k] for x in ab)*100;y=205+j*111;d.text((840,y),lab,font=f(24),fill=black);d.rectangle((840,y+42,840+int(val*37),y+69),fill=red if j==0 else '#AAAAAA');d.text((850+int(val*37),y+38),f'{val:.2f}%',font=f(24),fill=black)
for j,(a,label,c) in enumerate(zip(mods,names,[gray,red])):
 y=780+j*53;d.line((45,y+12,105,y+12),fill=c,width=6);d.text((120,y),f"{label}：1N {pct(v(a,'global_1N'))} / 4N-RRF {pct(v(a,'typed_RRF_4N'))} / 8N {pct(v(a,'global_8N'))}",font=f(25),fill=black)
d.text((45,910),f"1N GCN－MLP：{ci(1,'global')}",font=f(24),fill=black)
d.text((45,963),f"新功能分组覆盖：{diag['grouped']:,}/{diag['rooms']:,} ＝ {pct(diag['grouped']/diag['rooms'])}（语义组织，非物理连通）",font=f(24),fill=black)
d.text((45,1037),'未判定关系不作负例；源组配对探索性结果，非独立盲测。',font=f(23),fill=gray)
im.save(P/'功能组团GCN独立增益.png')
with zipfile.ZipFile(P/'功能组团GCN完整复现.zip','x',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
 for q in [P/'experiment.py',P/'aggregate.py',P/'report.py',P/'PROTOCOL.md',P/'summary.json',P/'diagnostic_ablation.json',P/'group_figure.py',P/'09号实际功能组团语义图.png',P/'功能组团关系传播独立增益报告.md',P/'功能组团GCN独立增益.png']+sorted(R.rglob('*')):
  if q.is_file():z.write(q,str(q.relative_to(P)).replace('\\','/'))
print('\n'.join(out),flush=True)


