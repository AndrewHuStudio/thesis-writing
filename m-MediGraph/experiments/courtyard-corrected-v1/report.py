from pathlib import Path
import json,hashlib,zipfile,math
from statistics import mean
from PIL import Image,ImageDraw,ImageFont
import numpy as np
P=Path(__file__).resolve().parent;R=P/'run01'
r=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
s=r(P/'summary.json');m=r(R/'manifest.json');f=r(R/'frozen_case30.json');mods=['Frequency','LocalMLP','LocalGCN'];labels=['Frequency（局部统计）','MLP（局部结构）','GCN（局部图传播）']
def pct(v):return f'{v*100:.2f}%'
def v(model,key,k='micro'):return s['models'][model][key][k]['mean']
def vv(model,k):return s['models'][model]['known_threshold'][k]['mean']
def ci(a,b,key,k):
 d=s['comparisons'][f'{a}-{b}-{key}-{k}N'];return f"{100*d['micro_delta']:+.3f}个百分点（95%配对来源组区间 [{100*d['micro_ci95'][0]:+.3f}, {100*d['micro_ci95'][1]:+.3f}]）"
ab=[];cases=[]
for seed in m['seeds']:
 on=off=pos=0
 for k in range(5):
  z=r(R/f'fold{k}'/'results.json')[f'LocalGCN_{seed}'];a=z['outer']['overall'];b=z['empty_graph_control']['overall'];assert a['positive']==b['positive'];on+=a['hits'];off+=b['hits'];pos+=a['positive']
  for name in mods:
   q=R/f'fold{k}'/f'{name}_{seed}.npz'
   with np.load(q,allow_pickle=False) as arc:
    if '30_ids' not in arc.files:continue
    ids=list(arc['30_ids']);ij=arc['30_pairs'];target=tuple(sorted((ids.index('S016'),ids.index('S071'))))
    j=np.where(np.all(ij==target,axis=1))[0];assert len(j)==1 and arc['30_labels'][j[0]]==1
    sc=arc['30_scores'];i=int(j[0]);cases.append(dict(model=name,seed=seed,rank_min=int((sc>sc[i]).sum())+1,rank_max=int((sc>=sc[i]).sum()),positive=True,score=float(sc[i]),n=len(ids),candidates=len(sc)))
 assert pos==10475
 ab.append(dict(seed=seed,on=on/pos,off=off/pos,positive=pos))
rm=r(R/'fold0/readback.json')
assert len(rm)==3 and all(x['sample']=='30' and x['max_delta']<=1e-6 for x in rm.values())
(P/'ablation_readback.json').write_text(json.dumps(dict(ablation=ab,case30=cases,checkpoint_readback=rm),indent=2,ensure_ascii=False),encoding='utf8')
assert all(r(R/f'fold{k}'/'complete.json')['count']==9 for k in range(5))
out=['# MediGraph 室内庭院／平台数据修正后的三方法重新训练','',
'## 1. 真实数据修正及冻结','已重新从110张原始案例、既有关系审核及分层视图构建数据。新视图10356空间、10475直接通行正边、10843已复核非直接通行、914943完整候选、893625未判定。旧10355节点实验独立保留；仅恢复第30张图S071亲水景观平台及原已审定的S016–S071通行边，其余90对仍未判定。第30图原始用途landscape、原始公共服务标注与图上“亲水景观平台”均保留；候选采用已有service/open_space/shared_public_service/Z01分类、known=unknown，屋顶状态未验证，不冒称精确建筑尺度。其他围合庭院作为建筑组织几何继续保留，本轮只恢复这一项人员使用平台。','',
'## 2. 实验方法','沿用5个来源分组外折（105来源组，66训练/22验证/22测试），3种子20261207/08/09。H165节点＋47维对称局部结构关系特征统一；Frequency使用47维联合统计签名（不同于旧20维Frequency），匹配MLP/局部残差GCN接收完全相同特征，隐藏层64，Adam .001，15轮，验证1N召回最早最佳轮锁定。仅GCN引入消息传播。15次实际Frequency统计拟合（固定种子结果应相同）＋15次MLP＋15次GCN训练，全部45个权重与预测归档校验通过。历史形态与组织统计每折从训练来源重新拟合、训练留来源；目标图仅使用设计时语义，不输入成品坐标、完整真实门边或目标组团标签。每折端点顺序、空图退化、禁止目标信息扰动验收；第30案例三种模型实际权重重新读回预测与归档一致。所有外折已用于旧探索，本轮不是独立盲测。','',
'## 3. 完整候选固定预算结果（3种子均值）',
'| 方法 | 1N召回 | 2N召回 | 4N召回 | 8N召回 | 4N类型RRF召回 | 4N类型RRF房间覆盖 |',
'|---|---:|---:|---:|---:|---:|---:|']
for name,label in zip(mods,labels):
 out.append('| '+label+' | '+' | '.join(pct(v(name,key)) for key in ['global_1N','global_2N','global_4N','global_8N','typed_RRF_4N'])+' | '+pct(v(name,'typed_RRF_4N','node_coverage'))+' |')
out+=['','N为每张图的空间数量；同N倍预算在全部候选排名；全局同分采用期望命中处理。RRF为同预算的逐端点融合并分类型保留候选，不是模型重训。房间覆盖率不是正边召回。','',
'| 方法 | 已复核范围AP | 阈值0.5查准 | 阈值0.5召回 | 阈值0.5 F1 | 1N未判定候选占比 |',
'|---|---:|---:|---:|---:|---:|']
for name,label in zip(mods,labels):out.append('| '+label+' | '+' | '.join(pct(vv(name,k)) for k in ['average_precision','threshold_precision','threshold_recall','threshold_f1'])+' | '+pct(v(name,'global_1N','unknown_share'))+' |')
out+=['','**已复核范围分类指标不能代替完整未知图的候选召回。**未判定关系没有充当负例。','',
'## 4. 图传播的独立贡献',f"匹配GCN–MLP在1N的配对差为 {ci('LocalGCN','LocalMLP','global',1)}；4N类型RRF差为 {ci('LocalGCN','LocalMLP','typed_RRF',4)}。",f"GCN同权重切断消息传播、保留局部结构输入的1N召回：启用 {pct(mean(x['on'] for x in ab))}；切断 {pct(mean(x['off'] for x in ab))}。该消融只比较固定权重，不是另训模型。",'',
'100个及以上空间的建筑平面（完整候选4N类型RRF）：']
for name,label in zip(mods,labels):
 d=s['models'][name]['typed_RRF_4N']['large_ge100'];out.append(f"- {label}：正边微召回 {pct(d['micro']['mean'])}，房间覆盖 {pct(d['node_coverage']['mean'])}。")
out+=['','## 5. 判定与使用边界']
d=s['comparisons']['LocalGCN-LocalMLP-global-1N'];best=max(mods,key=lambda a:v(a,'global_1N'))
out.append(f"完整候选1N均值最高为{labels[mods.index(best)]}。")
if d['micro_ci95'][0]>0:out.append('GCN对匹配MLP的配对区间在本探索性数据上为正，但仍需独立案例和实际智能体对照。')
else:out.append('GCN对匹配MLP的1N区间未证明显著独立增益，不能因使用GCN而声称优于MLP。')
out+=['本轮仅验证恢复节点后的三类模型真实训练，旧版本与新版本候选域不同不直接比较；MediPlan正式路线尚未改变，不能把研究权重当成已经接入真实智能体。下一步应固定同一可交付的Layout版本和任务预算，比较三种先验及无先验，并记录实际拓扑和完整建筑结果。','',
'审计文件：run01/manifest.json、frozen_case30.json；五折各9组训练权重、完整候选NPZ、data.json及results.json；summary.json；ablation_readback.json。']
(P/'庭院修正三模型训练报告.md').write_text('\n'.join(out),encoding='utf8')
fnt=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
im=Image.new('RGB',(1450,1000),'white');d=ImageDraw.Draw(im);black='#333333';gray='#777777';red='#B23A3F';colors=['#9A9A9A','#4E4E4E',red]
d.text((45,30),'室内庭院修正｜三种关系预测方法',font=fnt(42),fill=black);d.text((45,91),'110张平面 · 10,356空间 · 五折来源分组 × 三种子 · 同完整候选预算',font=fnt(24),fill=gray)
x0=140;y0=710;w=1130;h=510;maxv=60
for y in range(0,maxv+1,10):
 yy=y0-y/maxv*h;d.line((x0,yy,x0+w,yy),fill='#E8E8E8',width=2);d.text((x0-15,yy),f'{y}%',font=fnt(21),anchor='rm',fill=gray)
for j,k in enumerate([1,2,4,8]):
 xx=x0+45+j*(w-90)/3;d.text((xx,y0+23),f'{k}N',font=fnt(25),anchor='mt',fill=black)
for a,label,c in zip(mods,labels,colors):
 pts=[(x0+45+j*(w-90)/3,y0-v(a,f'global_{k}N')*100/maxv*h) for j,k in enumerate([1,2,4,8])]
 d.line(pts,fill=c,width=6)
 for x,y in pts:d.ellipse((x-6,y-6,x+6,y+6),fill=c)
for j,(a,label,c) in enumerate(zip(mods,labels,colors)):
 yy=786+j*45;d.line((60,yy+12,105,yy+12),fill=c,width=6);d.text((125,yy),f"{label}：1N {pct(v(a,'global_1N'))}  /  4N-RRF {pct(v(a,'typed_RRF_4N'))}  /  8N {pct(v(a,'global_8N'))}",font=fnt(25),fill=black)
d.text((45,948),'房间覆盖不等于正边召回；未判定关系不作负例；重复外折探索并非独立盲测。',font=fnt(22),fill=gray)
im.save(P/'庭院修正三模型召回.png')
with zipfile.ZipFile(P/'庭院修正训练完整复现附件.zip','x',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
 for fp in [P/'experiment.py',P/'aggregate.py',P/'report.py',P/'PROTOCOL.md',P/'summary.json',P/'ablation_readback.json',P/'庭院修正三模型训练报告.md',P/'庭院修正三模型召回.png']+sorted(R.rglob('*')):
  if fp.is_file():z.write(fp,str(fp.relative_to(P)).replace('\\','/'))
print('\n'.join(out),flush=True)

