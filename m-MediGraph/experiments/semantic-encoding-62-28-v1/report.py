from pathlib import Path
import json,zipfile,hashlib
from collections import Counter
from statistics import mean,median
import numpy as np
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;R=P/'run01';BASE=P.parent/'courtyard-corrected-v1/run01'
r=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
s=r(P/'summary.json');m=r(R/'manifest.json')
names={'Frequency':'Frequency固定统计','Onehot74MLP':'74独热 MLP','Onehot74GCN':'74独热 GCN','Onehot62MLP':'62独热 MLP','Onehot62GCN':'62独热 GCN','Embed28MLP':'28嵌入 MLP','Embed28GCN':'28嵌入 GCN','Cap28MLP':'28嵌入宽度66 MLP','Cap28GCN':'28嵌入宽度66 GCN'}
main=['Frequency','Onehot74MLP','Onehot62MLP','Embed28MLP','Onehot74GCN','Onehot62GCN','Embed28GCN'];sens=['Cap28MLP','Cap28GCN']
pct=lambda x:f'{x*100:.2f}%';pp=lambda x:f'{x*100:+.3f}'
def v(a,k,metric='micro'):return s['models'][a][k][metric]['mean']
def vv(a,k):return s['models'][a]['known_threshold'][k]['mean']
def ci(a,b,k,strategy):
 d=s['comparisons'][f'{a}-{b}-{strategy}-{k}N'];return f'{pp(d["micro_delta"])} pp [{pp(d["micro_ci95"][0])}, {pp(d["micro_ci95"][1])}]'
def direct(a,k):return s['models'][a][k]['micro']['values'][0]
dims={a:((74,165) if a.startswith('Onehot74') else (62,153) if a.startswith('Onehot62') else (28,119) if a!='Frequency' else (74,165)) for a in main+sens}
conv={};audit=Counter()
for k in range(5):
 assert r(R/f'fold{k}'/'complete.json')['count']==14
 q=r(R/f'fold{k}'/'data.json')['qa'];audit.update(q['scope_and_known_residual_evidence']['test'])
 assert all(x['max_delta']==0 for x in q['baseline_74_readback'].values())
 for a in main+sens:
  rr=BASE if a in ('Frequency','Onehot74MLP','Onehot74GCN') else R;prefix={'Onehot74MLP':'LocalMLP','Onehot74GCN':'LocalGCN'}.get(a,a);seed=m['seeds'][:1] if a in sens else m['seeds']
  d=r(rr/f'fold{k}'/'results.json')
  for sd in seed:
   z=d[f'{prefix}_{sd}'];conv.setdefault(a,[]).append({'epoch':z['best_epoch'],'seconds':z['seconds'],'parameters':z['parameters']})
assert audit['real']==10356
records={a:{'runs':len(v),'param':v[0]['parameters'],'epochs_mean':mean(x['epoch'] for x in v) if v[0]['epoch'] is not None else None,'epochs_median':median(x['epoch'] for x in v) if v[0]['epoch'] is not None else None,'seconds_mean':mean(x['seconds'] for x in v)} for a,v in conv.items()}
assert all(len({x['parameters'] for x in v})==1 for v in conv.values())
replay=r(R/'fold0/readback.json');assert len(replay)==6 and all(x['sample']=='30' and x['delta']<=1e-6 and x['label_mutation_invariant'] for x in replay.values())
weight=r(P/'embedding_weight_check.json');assert weight['runs']==40 and weight['all_embedding_tables_updated']
(P/'encoding_qa_summary.json').write_text(json.dumps({'convergence':records,'direct_semantic_and_virtual_bits':dict(audit),'readback':replay,'embedding_weight_check':weight},indent=2,ensure_ascii=False),encoding='utf8')
out=['# MediGraph 空间语义编码：62维独热与28维学习嵌入对照','',
'## 1. 研究对象与公平比较',
'采用最新冻结数据：110张医疗平面、10,356个空间、10,475条确认直接通行关系、10,843组已复核非直接通行关系；完整候选914,943。105来源组互斥五折，每轮66张训练、22张验证、22张测试，3种固定随机种子，15轮、Adam .001、以验证集1N召回最早最佳轮选模。同一候选集、同一先验图、同一局部结构及历史特征，仅替换基础节点语义表示。','',
'| 编码 | 用途 | 空间组织形式 | 功能分区 | 基础语义维数 | 冻结其他特征 | 模型总节点输入 |',
'|---|---:|---:|---:|---:|---:|---:|',
'| 原74维 | 42 | 6 | 15含不适用 | 74（另含1确认状态、10作用域） | 91 | 165 |',
'| 62维独热 | 42 | 6 | 14 | 62 | 91 | 153 |',
'| 28维学习嵌入 | 16 | 4 | 8 | 28 | 91 | 119 |',
'42用途、6组织形式、14功能分区的类目均延用原分类，不改变房间含义。类别未明确或不适用均以全零表示；28维的三个矩阵分别42×16、6×4、14×8，合计808个训练参数。单热节点等价于类别向量查表，虚拟组团的多热属性以已激活向量求和；两种编码共享同样原始类别信息。三大功能板块由十四类映射，科室/组团关系仍作为先验图，不能凭空增加房间标签。','',
f"预测输入审计（设计语义代理，与成品标注的十四类候选归属统计不同）：10,356真实节点中用途未知{audit['unknown_type']:,}、空间组织形式未知{audit['unknown_level']:,}、功能区未知或不适用{audit['zone_unknown_or_na']:,}；虚拟节点{audit['virtual']:,}个，其中{audit['virtual_multihot_type']:,}个有多用途激活。所有新编码未知块均为严格零向量，训练后40组嵌入矩阵均发生实际更新，非PCA或静态随机向量。第30样本6组新权重重新读回，预测最大差0.0；删除真值标签不改变预测；5折原74模型的权重分别在实际样本复现，误差为0。",'',
f"重要范围：这里仅做**基础节点语义编码**消融。冻结47维对特征仍存在作用域信息（全候选中同作用域标志{audit['scope_pair_same']:,}对、双方作用域已知标志{audit['scope_pair_both']:,}对），原先验图规则与训练来源语义完善也可能受scope/known影响。62与28共同保留这些冻结信息；不能将本研究表述为完整系统移除了scope/known。目标成品坐标和真实通行边仍不作为预测输入。已使用的回顾性外折是探索结果，不是独立盲测。",'',
'## 2. 完整候选预测结果（主比较，5折×3种子）',
'| 模型 | 参数量 | 1N召回 | 4N召回 | 8N召回 | 4N类型RRF召回 | 4N-RRF节点覆盖 |',
'|---|---:|---:|---:|---:|---:|---:|']
for a in main:
 par='统计表' if a=='Frequency' else f"{records[a]['param']:,}";out.append('| '+names[a]+' | '+par+' | '+' | '.join(pct(v(a,k)) for k in ('global_1N','global_4N','global_8N','typed_RRF_4N'))+' | '+pct(v(a,'typed_RRF_4N','node_coverage'))+' |')
out+=['N=每张图空间数；完整候选召回是固定同预算下命中的已确认通行关系比例；RRF是共同候选排序后处理；节点覆盖率不可与召回互换。Frequency与74版MLP/GCN为同冻结数据的已完成归档，按权重及NPZ哈希重新核验，并非本轮重复拟合；60组新主训练真实完成。Frequency依赖固定统计签名，其用途不等同可学习嵌入，不作为62/28因果编码比较。','',
'## 3. 仅在已复核候选范围上的分类指标',
'| 模型 | AP | Precision@0.5 | Recall@0.5 | F1@0.5 | 1N完整候选未判定占比 |',
'|---|---:|---:|---:|---:|---:|']
for a in main:out.append('| '+names[a]+' | '+' | '.join(pct(vv(a,k)) for k in ('average_precision','threshold_precision','threshold_recall','threshold_f1'))+' | '+pct(v(a,'global_1N','unknown_share'))+' |')
out+=['以上阈值分类与AP仅在已判定范围评估；未判定关系没有被视作负例，不代表完整候选的真实推荐精度。','',
'## 4. 配对比较与置信区间',
'同一来源组、同一随机种子配对；2000次来源组bootstrap；差值为前者减后者。pp表示百分点。']
for model in ('MLP','GCN'):
 out.append(f"- {model} 28嵌入－62独热：1N {ci('Embed28'+model,'Onehot62'+model,1,'global')}；4N {ci('Embed28'+model,'Onehot62'+model,4,'global')}；8N {ci('Embed28'+model,'Onehot62'+model,8,'global')}；4N-RRF {ci('Embed28'+model,'Onehot62'+model,4,'typed_RRF')}。")
 out.append(f"- {model} 62独热－74原编码：1N {ci('Onehot62'+model,'Onehot74'+model,1,'global')}；4N-RRF {ci('Onehot62'+model,'Onehot74'+model,4,'typed_RRF')}。")
out+=['','### 参数规模敏感性（预先固定同种子，独立于主比较）','保留隐藏层64是相同模型结构主比较；嵌入矩阵及较窄输入使参数数目下降约5.4%。额外将28版隐藏层固定为66（比62版参数差约1%），同第一种子五折共10次新训练，不参与挑选最优模型；不能直接与三种子平均比。单种子近参数GCN结果为正仅提示值得另行验证，不能替代三种子主对照或宣称已证明嵌入优势。','| 模型 | 62参数 | 28宽度66参数 | 62同种子1N | 28宽度66同种子1N | 配对差及95%区间 |','|---|---:|---:|---:|---:|---|']
for b in ('MLP','GCN'):
 a='Cap28'+b;c='Onehot62'+b;out.append(f"| {b} | {records[c]['param']:,} | {records[a]['param']:,} | {pct(direct(c,'global_1N'))} | {pct(direct(a,'global_1N'))} | {ci(a,c,1,'global')} |")
out+=['','## 5. 大平面子组（≥100空间，39张平面）','| 模型 | 1N召回 | 4N-RRF召回 | 4N-RRF房间覆盖 | 4N-RRF未判定占比 |','|---|---:|---:|---:|---:|']
for a in main:
 st=s['models'][a];x=st['global_1N']['large_ge100'];y=st['typed_RRF_4N']['large_ge100'];out.append('| '+names[a]+' | '+pct(x['micro']['mean'])+' | '+' | '.join(pct(y[k]['mean']) for k in ('micro','node_coverage','unknown_share'))+' |')
out+=['','## 6. 收敛与实现规模','| 模型 | 实际训练/拟合数 | 最优轮中位数 | 每次平均秒（含预测评分） | 参数 |','|---|---:|---:|---:|---:|']
for a in main+sens:
 z=records[a];epoch='不适用' if z['epochs_median'] is None else f"{z['epochs_median']:.0f}";par='统计表' if a=='Frequency' else f"{z['param']:,}";out.append(f"| {names[a]} | {z['runs']} | {epoch} | {z['seconds_mean']:.2f} | {par} |")
out+=['归档74/Frequency和本轮运行在不同时间，机器同时运行任务条件不同，秒数只作实际记录，不作严谨速度优势结论。','',
'## 7. 判定与论文/工程建议']
for model in ('MLP','GCN'):
 a='Embed28'+model;b='Onehot62'+model;d=s['comparisons'][f'{a}-{b}-global-1N'];winner=names[a] if d['micro_delta']>0 else names[b];out.append(f"固定完整候选1N均值，{winner}较高。"+('配对95%区间为正，支持本探索数据中28嵌入提高1N召回。' if d['micro_ci95'][0]>0 else '配对95%区间为负，支持本探索数据中62独热提高1N召回。' if d['micro_ci95'][1]<0 else '配对95%区间跨零，尚不能声称一种编码在总体完整候选召回方面优于另一种。'))
best=max([a for a in main if a!='Frequency'],key=lambda a:v(a,'global_1N'));out.append(f"全部主比较1N均值较高的模型为{names[best]}，但不以单一预算和已见外折选择上线权重。论文可先据清晰可复现的62维作为方法基线，把28维作为实际对照，报告差值/区间及参数缩减，不强行写28更有效。")
out.append('本实验不改变任何原始房间分类、真实关系、模型生产路由或论文文件；尚无真实MediPlan总体建筑生成的编码对照，不能据此宣称平面生成质量提高。')
(P/'空间语义编码对照实验报告.md').write_text('\n'.join(out),encoding='utf8')
f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
im=Image.new('RGB',(1550,1060),'white');d=ImageDraw.Draw(im);black='#333333';gray='#777777';colors=['#B7B7B7','#484848','#B23A3F']
d.text((40,25),'62维独热与28维学习嵌入｜实际预测对照',font=f(42),fill=black);d.text((40,86),'110张平面 · 10,356空间 · 同一先验/候选/历史特征 · 5来源外折×3种子',font=f(25),fill=gray)
for col,model in enumerate(('MLP','GCN')):
 x0=100+col*760;y0=690;w=630;h=490
 d.text((x0,145),model+' 完整候选召回',font=f(30),fill=black)
 for val in range(0,61,10):
  yy=y0-val*h/60;d.line((x0,yy,x0+w,yy),fill='#E7E7E7',width=2);d.text((x0-10,yy),f'{val}%',font=f(20),anchor='rm',fill=gray)
 for j,k in enumerate((1,2,4,8)):
  xx=x0+30+j*(w-60)/3;d.text((xx,y0+22),f'{k}N',font=f(23),anchor='mt',fill=black)
 for prefix,label,color in zip(('Onehot74','Onehot62','Embed28'),('74原独热','62独热','28嵌入'),colors):
  a=prefix+model;pts=[(x0+30+j*(w-60)/3,y0-v(a,f'global_{k}N')*100/60*h) for j,k in enumerate((1,2,4,8))]
  d.line(pts,fill=color,width=6)
  for xx,yy in pts:d.ellipse((xx-5,yy-5,xx+5,yy+5),fill=color)
 for j,(prefix,label,color) in enumerate(zip(('Onehot74','Onehot62','Embed28'),('74原独热','62独热','28学习嵌入'),colors)):
  a=prefix+model;y=765+j*50;d.line((x0-45,y+12,x0-3,y+12),fill=color,width=6);d.text((x0+10,y),f"{label}：1N {pct(v(a,'global_1N'))} / 4N-RRF {pct(v(a,'typed_RRF_4N'))}",font=f(24),fill=black)
 d.text((x0-45,930),f"1N 28−62：{ci('Embed28'+model,'Onehot62'+model,1,'global')}",font=f(22),fill=black)
d.text((40,1008),'区间为95%配对来源组区间；未判定关系不作负例；28是基础语义维数，非模型总输入119维；非独立盲测。',font=f(21),fill=gray)
im.save(P/'空间语义编码预测对照.png')
with zipfile.ZipFile(P/'空间语义编码对照完整复现.zip','w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
 for q in [P/'experiment.py',P/'aggregate.py',P/'report.py',P/'weight_check.py',P/'PROTOCOL.md',P/'summary.json',P/'embedding_weight_check.json',P/'encoding_qa_summary.json',P/'encoding_figure.py',P/'空间语义编码结构示意.png',P/'空间语义编码对照实验报告.md',P/'空间语义编码预测对照.png']+sorted(R.rglob('*')):
  if q.is_file():z.write(q,str(q.relative_to(P)).replace('\\','/'))
print('\n'.join(out),flush=True)



