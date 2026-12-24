from .finish14 import *
from pathlib import Path
from html import escape as esc
import shutil

dest=Path('../docs/平面生成/2026-12-24/14-中型门诊真实协同验收')
qa=V/'QA'
labels14=['委托','草案','容量','房表','公共结构','图谱 r1','图谱 r2','先验','试排','交付']
def build(pdf):
 new(pdf)
 word(1026,148,"本次未交付平面   /   两版整层预留均无解",22,R,"B","r")
 sitepage();first();briefpage();register();structure()
 ps={j:graphpage(j)for j in g}
 prior();layoutpage();conclude();sh.c.save()
 return ps
def graphdata(ps):
 out={};roles=dict(patient='患者',staff='医护',logistics='补给',waste='污物')
 for j in g:
  nodes={}
  for k,(x,y) in sorted(ps[j].items()):
   area='组织节点'
   if k in rooms:
    lo,hi=rooms[k]['range_m2'];area=f'策划 {lo:g}–{hi:g} ㎡'
   if k.startswith('@'):area='外部来向'
   nodes[k]=dict(title=nname(k,j)+' '+k,group=rooms[k]['service'] if k in rooms else 'routes',area=area,x=x,y=y,links=[])
  for t in g[j]['relations']:
   a,b1=t['a'],t['b']
   title='  ·  '.join(filter(bool,[kind[t['type']],{'must':'必要','prefer':'偏好'}[t['level']],
    '、'.join(roles[k]for k in t.get('roles',[])),t['id']]))
   nodes[a]['links'].append([b1,title]);nodes[b1]['links'].append([a,title])
  assert len(nodes)==len(g[j]['nodes'])+4 and sum(len(n['links'])for n in nodes.values())==2*len(g[j]['relations'])
  out[4+j]=dict(nodes=nodes)
 return out
def notes():
 def tag(t):return '<h2>'+t+'</h2>'
 s=tag('01　需求是怎样定下来的')
 s+='<p>委托没有给出客流和房间数量。第一次分析缺少护士站，随后两次未能通过客流核对。Lead 再次委派，补全药事需求并复核诊室容量。第 10 次请求发布 12 区、80 间房。</p>'
 s+='<p>模型将 09:00 至 10:00 的本层到诊设为 <b>22 人</b>。其中仅检查等 6 人，内科首接 9 人、外科 4 人、耳鼻喉 3 人，同小时回诊均为 0。五间诊室按周转和利用率折合 16.02 次，余量仅 0.02 次。该假设缺少实测支持。</p>'
 s+='<p>房间净面积中值合计 2,120 ㎡。即使按本层区间上端估算，留给额外公共空间和墙体的面积也只有约 380 ㎡。这提示要复核面积分配，策划值允许调整。</p>'
 s+=tag('02　两版都选了组团式')
 s+='<p>Topology 依据西侧公众、北侧医护、南侧补给和污物来向，选取西门厅加分科候诊的组织。模型担心医院街与单大厅会混合候诊和回流，认为庭廊在本层必要性不高。其他类型未实际求解。</p>'
 s+='<p><b>r1</b>　耳鼻喉由护理候诊接入，主街分配到护理、内外科和医技。<br><b>r2</b>　耳鼻喉改接医技分配，新增护理回科段。医护入口接入由主街改到门厅，补给从外科转入采血支廊。医护、补给与污物仍各有独立后台节点。</p>'
 s+='<p>两次完整图均已交给 Layout。上方切换图谱可保留同一节点，按室名追踪关系。图中门与敞口均为设计要求，尚无实际门表。</p>'
 s+='<p>CT 与 DR 机房分别要求与控制室共墙。护士站与观察要求共墙，输液、配液为邻近偏好。取药等候与取药之间为服务窗，取药与调剂共墙，药库与调剂偏好邻近。这些关系尚不能证明操作净空与可视性。</p>'
 s+=tag('03　先验如何进入试排')
 s+='<p>第 13、21 和 30 次请求各读取 82 条相同候选。两版各取 3 条软偏好，否决 2 条。五条显示分数均为 3.3874。权重随评议顺序分配，无法据此推断先验提升了布局。</p>'
 review={q['id']:q for q in org[2]['intent']['selection']}
 assert {q['id']:(q['disposition'],q['weight'])for q in org[1]['intent']['selection']}=={q['id']:(q['disposition'],q['weight'])for q in review.values()}
 for j in g:
  assert {a['id']:a['frontage_weight']for a in solver[j]['prefer']}=={k:q['weight']for k,q in review.items() if q['weight']}
 s+='<details><summary>查看 82 条 Frequency 候选与采纳状态</summary>'
 for k,(a,b1,l) in candidates.items():
  q=review.get(k);label=('偏好 '+str(q['weight']) if q['weight']else'否决')if q else '无显式评议'
  t='　'.join([k,label,'logit '+str(l)])
  s+='<div class="item"><b>'+esc(t)+'</b><br>'+esc(nname(a,2)+' '+a+' — '+nname(b1,2)+' '+b1)+'</div>'
 s+='</details>'+tag('04　试排回执改变了什么')
 s+='<p>第 27 次请求留下真实无解回执。第 35 次请求以该回执发布第二版。主街从至少六跨改为五跨，护理、影像与采血新增进深参数。第 38 次请求按新版再次试排。两轮都未找到可发布的预留单元位置。</p>'
 s+='<p><b>整层预留模型两次判定无解。</b> 首轮建议检查医护通道、主街、护理候诊，次轮为医护通道、医技分配和主街。两次冲突清单均为空。没有证据把失败归因于人流混杂或某一条通路。</p>'
 s+=tag('05　独立读回与交付边界')
 s+='<p>Lead 在第 40 步报告阻塞。独立重开读到任务书 r1、组织 r2 和试排 r2。<code>delivery.current = false</code>，无当前平面，无法导出。未验证建筑外围、实际入口、房间尺寸或通行。暂不接入 Rhino。</p>'
 s+='<p>唯一一次运行用时约 5 分 06 秒。Tokease 指定 deepseek-v4.1-flash-1214/bd3，共 40 次请求。按公开常规价估算 0.5117812 元，实扣未知。</p>'
 s+='<details><summary>全部 40 次请求与工具状态</summary>'
 for t in trace:
  s+='<div class="item"><b>'+esc(f"{t['n']:02d}　{t['role']}　{t['at']}")+'</b><br>'+esc(t['action']+' · '+t['status'])+'<br><small>'+esc(f"累计估算 {t['cumulative']:.7f} 元　可见工具 "+' / '.join(t['visible']))+'</small></div>'
 return s+'</details><p class="sub">请求 05、18 因工具权限被拒。请求 07、20 的工具清单仅列 finish，实际仍接受了 Lead 委派。需单独核对显示与执行权限。</p>'
def mobile(pdf,out,ps):
 with fitz.open(pdf)as doc:
  assert len(doc)==10
  pages=['data:image/svg+xml;base64,'+base64.b64encode(p.get_svg_image(text_as_path=True).encode()).decode()for p in doc]
  for n,p in enumerate(doc,1):
   assert 'MEDIPLAN' in p.get_text()
   p.get_pixmap(matrix=fitz.Matrix(.39,.39)).save(qa/f'p{n}.png')
 tpl=(V/'mobile.html.in').read_text('utf8')
 tpl=tpl.replace('</style>','#links .item{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:6px 0}#mark{position:absolute;pointer-events:none;transform:translate(-50%,-50%);width:7.5%;height:2.5%;outline:3px solid #ac2b20;box-shadow:0 0 0 4px white}#picker .bar{flex-wrap:nowrap}#picker #group{flex:0 0 33%}#picker select{font-size:16px;padding-inline:4px}#picker{padding-top:1px}#caption{min-height:40px;margin:0}#links{max-height:320px;overflow:auto}.sheet{cursor:pointer}</style>')
 tpl=tpl.replace('<div class="bar"><button id="less"',(V/'picker14.in').read_text('utf8')+'<div class="bar"><button id="less"')
 tpl=tpl.replace('id="image">','id="image"><div id="mark" hidden></div>').replace('<p class="sub">点击加号','<div id="links" hidden></div><p class="sub">点击加号')
 tpl=tpl.replace('pane.scrollTop=0\n}', 'pane.scrollTop=0;sync()\n}').replace('show(0);',(V/'picker14.js').read_text('utf8')+'\nshow(0);')
 assert 'pane.scrollTop=0;sync()' in tpl
 tpl=tpl.replace('__STATUS__','<b>真实运行结束，未交付平面。</b><br>80 间房已形成两版图谱。两次整层预留均判无解。点击图谱可逐间查看。').replace('__NOTES__',notes())
 for key,value in [('__GRAPH__',graphdata(ps)),('__GROUPS__',dict(**groups,routes='公共与后台')),('__LABELS__',labels14),('__PAGES__',pages)]:
  tpl=tpl.replace(key,json.dumps(value,ensure_ascii=False).replace('<',r'\u003c'))
 with out.open('x',encoding='utf8')as f:f.write(tpl)
if __name__=='__main__' and sys.argv[1:]==['draft']:
 qa.mkdir(exist_ok=True)
 pdf=qa/'checked.pdf'
 ps=build(pdf)
 mobile(pdf,qa/'checked.html',ps)
 print(pdf.stat().st_size,(qa/'checked.html').stat().st_size)
