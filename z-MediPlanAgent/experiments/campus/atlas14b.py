"""14B. Print only verified data, never a new candidate."""
from . import sheets14 as sh
from .sheets14 import word,mid,line,box,para,sec,dot,I,R,L,S,T,paper,new,render,fitz
from .report14 import mobile
from .frozen14b import *
import html
proof=read(work/'readback.json')
review=[t['diagnosis']['budget_review']for t in proof['history']]
score=read(work/'isolated/proof.json')['balance']
cert=[read(work/f'certificate{j}.json')for j in (1,2)]
assert [len(q['core'])for q in cert]==[20,29]and all(
 q['included'][0]=='INFEASIBLE' and all(s=='OPTIMAL'for s,_ in q['leave_one_out'].values())for q in cert)
assert [x['remainder_before_walls_m2']for x in review]==[-27.88,-16.84]
assert read(work/'width.json')['minimum_dm']==88
assert [x['trial_status']for x in proof['history']]==['INFEASIBLE','UNKNOWN']
assert score['area']['room_bands']==[1862.,2120.,2378.]
invalid=read(work/'raw_single.json')['search'][0]['solver']
state=invalid['coarse']['state']
assert len(invalid['events'])==5 and len(invalid['locals'])==25
marks=['范围','接诊','面积','首版','修订','试排','读回']
def head(n,title,sub):
 word(52,59,'MEDIPLAN    /    14B',21,R,'B');word(1028,59,'离线回放    /    '+marks[n-1]+'    /    0'+str(n),20,I,'B','r')
 line(52,80,1028,80,I,2);word(50,149,title,45,I,'B',width=976);word(52,199,sub,22,S,width=973)
 line(52,1337,1028,1337,I,1.5);word(52,1380,'原图谱冻结    /    本地脚本模拟角色    /    无正式平面',18,R,'B')
 word(1028,1380,'2026.12.24',18,S,'R','r')
def row(y,cols,vals,accent=False):
 line(52,y-36,1028,y-36,L)
 for x,n,t in zip(cols,cols[1:]+[1040],vals):
  word(x,y,t,20,R if accent else I,'B'if accent else'R',width=n-x-12)
def first():
 head(1,'两版预留为何失败','中型综合医院门诊层    /    300 床    /    约 4 万 ㎡    /    80 间房    /    两版真实组织输入    /    本轮新增模型调用 0')
 sec(290,'01','第一版在空间关系层就有冲突')
 para(52,357,'把面积、进深、柱跨及地块尺寸全部拿掉，只保留矩形接触、相对先后、入口来向和留空。护理与采血需接污物侧，药事与外科需接补给侧。主街南侧整边保护时，20 项约束已无法共存。',972,23,39)
 sec(566,'02','第二版受到单间估算上限的影响')
 para(52,630,'简化后的相对关系可以排开。加入尺寸后，换药单元必须同时接公共候诊与污物通道。在一个包含 29 项条件的子模型里，原估算最多 8.3 m，至少一边却要达到 8.8 m。该差距揭示了跨接压力。',970,23,39)
 sec(844,'03','正式调度回放仍无可交付方案')
 para(52,908,'从匿名委托重放 40 次已存动作。用本轮工具产生的新摘要绑定第二版，未调用外部模型。单间复核采用原求解预算余额，加上整层面积检查。首版仍无解，第二版限时未决。',972,23,39)
 box(52,1108,976,153,paper)
 word(78,1163,'建筑判断仍然缺少完整几何。',26,R,'B')
 para(78,1211,'尚不能确认入口、墙柱、功能配对和实际使用路径。不要进入 Rhino 集成。',920,21,33)
 sh.c.showPage()
def capacity():
 head(2,'五间诊室只够当前假设','Analyst    /    同一小时口径    /    以下人数、时长、利用率未经业务数据核实')
 sec(286,'A','09:00 – 10:00    本层独立到诊 22 人，不含陪同')
 para(52,348,'16 人首接，6 人仅检查等，额外回诊 0 次。每次占室分钟含周转，由 60 除以每室小时率反推。最低诊室数为接触次数乘以占室分钟，再除以 60 和利用率，向上取整。',973,22,36)
 cols=[55,255,369,498,619,740,880]
 row(525,cols,['用途','接触','分钟','利用率','现有','最低','再多 1 次'],True)
 for i,(name,a)in enumerate(score['by_activity'].items()):
  row(596+66*i,cols,[name,int(a['contacts']),f"{a['minutes']:.2f}",f"{a['utilization']:.0%}",a['rooms'],a['required'],a['rooms_if_one_extra_contact']])
 para(52,826,'五间合计 16.02 次／小时，恰好覆盖假设的 16 次。任一科单独多 1 次，在原排班下都需多一间。应先核实需求和排班。',976,21,34,S)
 sec(995,'B','所需数据与责任')
 para(52,1060,'早期草案曾假设每小时到诊 170 人，核对未通过。22 人仅是后来通过算术核对的假设。床位数、总量和面积来自委托，不能直接推导门诊量。',967,22,36)
 para(52,1206,'Analyst 需取得分科日到诊、峰时份额、回诊次数和排班。可按本层日独立到诊乘峰时份额复算，缺资料则保留假设标记。',972,21,35,R)
 sh.c.showPage()
def area():
 head(3,'分开核对净面积与楼层预算','楼层策划 1,500–2,500 ㎡    /    任务目标可调整    /    以下采用本轮求解上界 2,500 ㎡')
 sec(287,'A','房表与工位')
 para(52,351,'80 间净面积合计 1,862 至 2,378 ㎡，中值 2,120 ㎡。加 110 ㎡ 门厅后，余量为 270 ㎡。两处工位筛查值超过策划区间。',971,22,36)
 cols=[54,299,512,700,884]
 row(495,cols,['房间','原范围 ㎡','工位假设','筛查 ㎡','超上沿 ㎡'],True)
 for i,t in enumerate(score['area']['conflicts']):
  a,b1=b['problem']['rooms'][t['room']]['range_m2']
  row(560+61*i,cols,[t['room']+'  '+t['activity'],f'{a:g} – {b1:g}',str(t['places'])+' × '+str(t['screening_minimum']/t['places']),t['screening_minimum'],t['difference']])
 para(52,705,'每座或工位用量来自项目内功能筛查，不能声称规范已核实。请 Analyst 核对工位、设备和实际净空。',972,20,33,S)
 sec(866,'B','各房间按中值与筛查下界中的较大值计算')
 cols=[54,245,500,765]
 row(941,cols,['版本','房间加门厅 ㎡','另需交通净面积 ㎡','未扣墙柱余量 ㎡'],True)
 for i,t in enumerate(review):row(1004+i*63,cols,['r'+str(i+1),t['room_targets_screened_and_lobby_m2'],t['auxiliary_min_net_m2'],t['remainder_before_walls_m2']])
 para(52,1160,'新增交通逐段取功能下界、最小短边平方、短边乘轴长下限扣除 0.2 m 后净长三者最大值。该情景已超预算，但下调弹性策划面积仍有空间，不能以此判整题无解。',973,21,36)
 sh.c.showPage()
def topology(j):
 rev=cert[j-1]
 head(3+j, '首版的接口与顺序互斥'if j==1 else'修订版的双侧接入需要跨距',
      '组织 r'+str(j)+'    /    '+str(len(rev['core']))+' 项不可再删的条件组    /    只针对简化模型与当前分组')
 sec(284,'A','公共节点沿东西向的先后顺序')
 for i,(k,t)in enumerate([('CAREH','护理候诊'),('IMH','内科候诊'),('SUH','外科候诊'),('ARR','医技分配')]):
  x=52+254*i;box(x,333,210,83,paper);mid(x+105,368,t,22,I,True);mid(x+105,397,k,17,S)
  if i<3:mid(x+232,383,'→',26,R)
 if j==1:
  txt='三条先后要求同轴不重叠。主街南侧整边留空，医护向北，补给、污物向南且左右次序固定。删去面积、尺寸和柱网后，这些条件与下面列出的必要接触仍然互斥。'
 else:
  txt='保留西侧门厅前场、采血支廊北侧凹口、四门来向、外科候诊南北向整层延伸上限 3 跨、短边与换药单元估算上限。无需加入主街南侧留空、局部进深或特定轴长就能检出冲突。'
 para(52,480,txt,970,21,35)
 sec(667,'B','互斥组合中的原始关系编号')
 ids=rev['core'];es=hist['ground_organization',j]['graph_preview']['graph']['relations']
 edges=sorted([e for e in es if e['id']in ids],key=lambda z:z['id'])
 for i,e in enumerate(edges):
  x=52+497*(i//10);y=727+(i%10)*39
  word(x,y,e['id'],16,R,'B',width=207)
  word(x+220,y,e['a']+'  —  '+e['b'],17,I,width=248)
 if j==1:
  para(52,1161,'Topology 先检查主街两侧可用界面，分开组织换药和采血的污物接入、药事的补给接入。先后顺序可提请调整，留空用途和医护、洁污权限不能由 Layout 自行删除。',972,21,35)
 else:
  para(52,1161,'L57、L58 使换药同时贴护理候诊和污物通道。建议先让两段在换药附近相遇，复核外科翼深是否真要约束整层。单独放开护理与内科的顺序，整层试排仍限时未决。',972,21,35)
 sh.c.showPage()
def guide():
 head(6,'换药单元为何被拉长','仅展示一份被否决的整层粗排    /    无真实房间精排与门表    /    禁止当作设计方案')
 sec(278,'A','原估算与简化模型的必要跨度')
 para(52,339,'单间曾被当作整组，估算净面积上限为 12.16 × 1.6 + 5 = 24.456 ㎡。按估算短边 3 m 与墙线 0.2 m，在分米网格上任一边最多 8.3 m。29 项子集仅改此界，8.7 m 无解，8.8 m 首次可行。',978,21,34)
 sec(536,'B','仅恢复单间规则的负例    /    单元包络')
 xmin,ymin=[min(r[k]for r in state.values())for k in (0,1)]
 xmax,ymax=[max(r[k]for r in state.values())for k in (2,3)]
 scale=min(626/(xmax-xmin),500/(ymax-ymin))
 for k,(x,y,u,t)in state.items():
  special=k=='_CARE_CARE05_0'
  sx=52+(x-xmin)*scale;sy=585+(ymax-t)*scale;dx=(u-x)*scale;dy=(t-y)*scale
  box(sx,sy,dx,dy,'#F5DAD3'if special else '#E3E9E8'if k.startswith('BK_')else paper,R if special else I,1.15)
  if special:mid(sx+dx/2,sy+dy/2,'换药   /   44.8 × 19.2 m',19,R,True,dx-8)
  elif k in ('CAREH','BK_WASTE','MAINW','ARR','HALL','LABG'):mid(sx+dx/2,sy+dy/2+4,k,15,T,True,dx-4)
 word(735,640,'已否决',35,R,'B')
 para(735,710,'仅改用单间规则，换药单元被拉长以跨接两侧。该粗排未经整层面积核验。',280,20,34)
 para(735,951,'25 个单元均有局部候选，5 次联合拼合均未交付。',274,20,34,S)
 para(52,1171,'修复后在原预算内按真实单间尺寸复核，计入公共空间、单间占用及其余房间必要净面积。r2 的复核状态为 UNKNOWN，无法据此认定已无解或已可行。',974,21,35)
 sh.c.showPage()
def outcome():
 head(7,'真实工具回放，未交付平面','MediPlan    /    独立临时库    /    40 次脚本动作    /    0 次外部模型调用')
 sec(280,'A','每个阶段实际走到哪里')
 for i,(a,b1)in enumerate([('Analyst','发布 80 间房。供需算术通过，业务依据仍属假设。'),
 ('Topology','两版图谱与原始输入一致，保留三项 Frequency 软偏好。'),
 ('Layout r1','原估算及单间复核都无解。相对关系冲突可重现。'),
 ('Layout r2','原估算无解，计入总量的单间复核在预算内未决。'),
 ('Lead','独立重开读到两份试排，第一份过期。当前平面版本为零。')]):
  row(361+76*i,[54,285],[a,b1])
 sec(809,'B','权限和版本')
 para(52,872,'第 7 步和第 20 步曾因子任务的失败记录误收窄 Lead 的工具范围。现在只计当前角色与当前任务，委派前再核对权限。独立负例拒绝被隐藏的委派，未创建子任务。',971,21,35)
 sec(1087,'C','证据的边界')
 para(52,1148,'两组冲突均固定节点后逐项撤去一个条件重算。每次都能得到简化模型解，说明这两组各自不可再删。未证明是唯一冲突或全局最小。不能据此断言委托无解，也无法评价完整建筑品质。',974,21,35)
 sh.c.showPage()
def build(directory):
 directory.mkdir()
 pdf=directory/'测试平面图.pdf';phone=directory/'手机报告.html'
 new(pdf);sh.c.setTitle('14B / 预留冲突与需求核算 · 离线')
 first();capacity();area();topology(1);topology(2);guide();outcome()
 sh.c.save()
 with fitz.open(pdf)as doc:
  assert len(doc)==7
  for i,p in enumerate(doc,1):
   assert "14B" in p.get_text()
   p.get_pixmap(matrix=fitz.Matrix(.5,.5)).save(directory/f'page{i}.png')
 notes='<h2>01　为什么首版无法排开</h2><p>护理、内科、外科、医技的相对先后，同时遇到主街南侧留空和三条后台来向。忽略尺寸、柱跨和地块后，20 项条件仍互斥。应由 Topology 复核跨接与分配。</p>'
 notes+='<h2>02　第二版的单间估算</h2><p>换药既接护理候诊，又接污物通道。旧组团包络把每边限制在 8.3 m。只改变上界，简化子集在 8.8 m 首次可行。请先检查公共与污物界面能否在房间附近相遇。这个数字不能直接作为换药房尺寸。</p>'
 for j,rec in enumerate(cert,1):
  notes+=f'<details><summary>r{j}　{len(rec["core"])} 个条件组与逐项反证</summary><p>保留全部条件时无解。以下列出每次单独撤去一项后，简化模型的状态。单项可行不代表整层合法。</p>'
  for k,(s,t)in rec['leave_one_out'].items():
   notes+='<div class="item">'+html.escape(k)+'　<b>'+s+'</b></div>'
  notes+='</details>'
 notes+='<h2>03　客流和面积尚待核实</h2><p>每小时 22 人是模拟假设。内科 9 次、外科 4 次、耳鼻喉 3 次问诊，未计同小时复诊。五间诊室估算产能 16.02 次。任一科单独增加 1 次接触，原排班就不足。</p><p>按功能筛查调整策划中值，加门厅与必要交通，未计墙柱已分别超过楼层上界 27.88 和 16.84 ㎡。这些目标允许调整，不构成无解证明。</p>'
 notes+='<h2>04　离线验证</h2><p>使用保存的动作和新工具回执，在独立库走完四角色流程。未生成可用候选，未发布平面。本轮没有实测模型如何响应新增反馈。</p>'
 mobile(pdf,phone,marks,'<b>14B　离线机制核验，未交付平面。</b><br>点击首版、修订查看冲突。试排页的红色换药单元是已否决的反例。',notes)
 s=phone.read_text('utf8').replace('第 14 专项','第 14B 专项').replace('MEDIPLAN　 /　 14<','MEDIPLAN　 /　 14B<').replace('<span>14</span>','<span>14B</span>').replace('<h1>中型综合医院门诊层</h1>','<h1>预留冲突与需求核算</h1>')
 phone.write_text(s,'utf8')
 print(directory,phone.stat().st_size)
if __name__=='__main__':build(work/sys.argv[1])
