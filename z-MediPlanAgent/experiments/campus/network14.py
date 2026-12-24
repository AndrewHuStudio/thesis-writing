"""Only graph relationships from stored tool publications. Display positions never feed Layout."""
from .brief14 import *
import networkx as nx
import math
from hashlib import sha256
from layout_engine.validation import fingerprint
org={j:hist['ground_organization',j]for j in [1,2]}
study={j:hist['ground_study',j]for j in [1,2]}
g={j:org[j]['graph_preview']['graph']for j in org}
solver={j:study[j]['search'][0]['solver']for j in study}
pool=[x['receipt']['data']for x in ev if x.get('receipt',{}).get('tool')=='consult_access']
assert len(pool)==3 and all(p['model']=='Frequency' and p['candidates']==pool[0]['candidates']for p in pool)
candidates=pool[0]['candidates']
assert args(35)['feedback']['receipt']==fingerprint(study[1]['response'])==org[2]['intent']['respond_to']['receipt']
assert all(solver[j]['compiled']==g[j] and study[j]['sources']['ground_organization']==j and
           study[j]['intent']['binding']==org[j]['intent']['binding'] and not solver[j]['events']
           and set(rooms)<=set(g[j]['nodes'])for j in g)
assert all([candidates[q['id']][:2]==q['endpoints'] for j in org for q in org[j]['intent']['selection']])
assert [len(g[j]['relations']) for j in g]==[139,141]
labels={'HALL':'西入口门厅','MAINW':'门诊主街','CAREH':'护理候诊','IMH':'内科候诊廊','SUH':'外科候诊廊','ARR':'医技分配','LABG':'采血支廊','DXG':'影像支廊','WRX':'药事区','VERT':'候梯厅','ENTB':'耳鼻喉小厅','BK_STAFF':'医护通道','BK_LOG':'后勤补给','BK_WASTE':'污物通道','RET_CARE':'护理回科','@main':'公众来向','@staff':'医护来向','@logistics':'补给来向','@waste':'污物来向'}
kind={'open':'公共敞口','door':'通行门','interface':'外部接口','window':'服务窗','wall':'共墙','reachable':'可达','near':'邻近偏好'}
style={'open':(R,3.5,()),'door':('#747D80',1.4,()),'interface':(I,2,(4,2)),'window':(T,2.6,()),'wall':('#9F722E',2.6,(6,2)),'reachable':('#4D86A6',1.4,(4,3)),'near':('#A1669A',1.5,(2,3))}
def nname(k,j):
 return labels.get(k,g[j]['nodes'].get(k,{}).get('name',k))
def skeleton(j,y):
 sites={'HALL':(130,129),'MAINW':(321,129),'CAREH':(510,26),'IMH':(510,102),'SUH':(510,184),'ARR':(687,211),
        'LABG':(923,280),'DXG':(923,207),'WRX':(923,137),'VERT':(130,266),'ENTB':(923,61),'RET_CARE':(687,26)}
 if j==1:sites['ENTB']=(730,26)
 for a,b1 in org[j]['intent']['building']['structure']['routes']:
  x,u=sites[a];m,t=sites[b1]
  if (a,b1)==('MAINW','ARR'):
   line(x,y+u,x,y+275,S,3);line(x,y+275,m,y+275,S,3);line(m,y+275,m,y+t,S,3)
   continue
  line(x,y+u,m,y+t,R if 'RET_CARE' in (a,b1) or 'ENTB' in (a,b1) else S,3)
 for k,(x,u)in sites.items():
  if k not in g[j]['nodes']:continue
  b1=k in ['ENTB','RET_CARE']
  box(x-71,y+u-25,142,50,'#F7E6E1'if b1 else paper,R if b1 else S,1)
  mid(x,y+u-2,labels[k],18,R if b1 else I,True,136);mid(x,y+u+17,k,13,S)
def structure():
 page(5,'Topology   /   公共结构','分科接入与护理回科的变化','两版均选组团式，主街连接多个服务节点。下图只表示公共网络，无方位与距离含义。','正式发布图谱    /    关系图，未生成建筑几何')
 sec(277,'r1','主街分配到护理、内科、外科和医技')
 skeleton(1,317)
 para(52,693,'耳鼻喉经护理进入。员工接主街，补给接外科，污物接采血支廊。后场只允许受控接入，未并入上图公共网。',975,21,33)
 sec(843,'r2','耳鼻喉改接医技分配，增加护理回科段')
 skeleton(2,883)
 para(52,1246,'医技分配与护理间新增回科通路。员工接入改到门厅，补给与污物分别接采血支廊。两条后台通道虽独立，接口集中带来的冲突仍待核验。',972,21,34)
 sh.c.showPage()
def positions(j):
 graph=nx.Graph()
 for edge in g[j]['relations']:
  graph.add_edge(edge['a'],edge['b'],weight={'near':.18,'reachable':.3}.get(edge['type'],1.0))
 pos=nx.spring_layout(graph,seed=14,iterations=200)
 nd=sorted(pos,key=lambda k:-graph.degree[k])
 lo=[min(p[a] for p in pos.values()) for a in range(2)]
 hi=[max(p[a] for p in pos.values()) for a in range(2)]
 result={}
 for k in nd:
  x,y=[round((pos[k][a]-lo[a])/(hi[a]-lo[a])*900) for a in range(2)]
  choices=[]
  for i in range(30):
   for dx in range(-i,i+1):
    for dy in ((-i,i) if dx not in (-i,i)else range(-i,i+1)):
     tx=x+dx*12;ty=y+dy*6
     if not 0<=tx<=900 or not 0<=ty<=900:continue
     if any(abs(tx-u)<86 and abs(ty-w)<39 for u,w in result.values()):continue
     choices.append(((tx-x)**2+2*(ty-y)**2,tx,ty))
   if choices:break
  _,u,w=min(choices);result[k]=(u,w)
 return {k:(90+x,334+y)for k,(x,y)in result.items()}
def graphpage(j):
 graph=g[j];p=positions(j)
 page(j+5,'Topology   /   房间图谱 r'+str(j),f"{len(graph['nodes'])} 个节点，{len(graph['relations'])} 条关系",
        '全部 80 间功能房均已进入图谱，四个外部来向另计。连线表示设计关系，位置仅用于阅读。','真实已发布图谱    /    公共分配节点用朱红标出    /    未生成门表')
 count=Counter(a['type'] for a in graph['relations'])
 for i,(key,(col,sw,dash))in enumerate(style.items()):
  x=52+141*i;line(x,253,x+28,253,col,sw,dash);word(x+34,259,kind[key]+' '+str(count[key]),15.5,width=104)
 for t in ['reachable','near','door','window','wall','interface','open']:
  for a in graph['relations']:
   if a['type']==t:line(*p[a['a']],*p[a['b']],*style[t])
 for k,(x,y)in p.items():
  group=graph['nodes'].get(k,{}).get('group')
  clr=R if group=='public' else T if group=='back' else I
  fill=tint[rooms[k]['service']]if k in rooms else '#F9EDE8' if clr==R else '#F6F6F3'
  box(x-39,y-16,78,32,fill,clr,1.6 if k not in rooms else .65)
  mid(x,y-1,nname(k,j),12.6,clr,True,74);mid(x,y+12,k,10.6,S,False,73)
 word(52,1301,'图中交叉线不表示连接。窗口仅用于交接，虚线可达关系不直接开门。手机页可按编号查阅每条关系。',17,S,width=973)
 sh.c.showPage()
 return p
def prior():
 page(8,'Topology   /   Frequency','候选如何进入设计','三次 consult_access 读取同一任务书的 82 条候选，两版评议相同 5 项，下列理由摘自 r2。','统计先验仅供接面偏好参考    /    未得到几何，不能认定共墙或开门')
 sec(280,'A','两版均采纳 3 项偏好、否决 2 项')
 for i,q in enumerate(org[2]['intent']['selection']):
  y=369+140*i;a,b=q['endpoints'];approved=q['disposition']=='selected'
  word(52,y,q['id'],24,R,'B')
  word(145,y,rooms[a]['name']+'  /  '+rooms[b]['name'],24,I,'B',width=456)
  word(1028,y,'偏好  '+str(q['weight']) if approved else '否决',21,R if approved else S,'B','r')
  word(146,y+35,f"{a}  —  {b}     ·     logit   {q['score']:.4f}",17,S)
  word(146,y+77,('取药等候靠近综合候诊，沿药事区与医技分配衔接，不新增主干门。'if q['id']=='P43' else q['reason']),19,I,width=875)
  line(52,y+104,1028,y+104,L)
 sec(1118,'B','分数、排序与几何是三件事')
 para(52,1172,'五项显示分数均为 3.3874。180、170、160 来自评议排序后的权重分配，不能解释为统计置信度差异。',967,22,36)
 para(52,1266,'两版都未进入房间精排，软接面没有实际共墙证据。没有进行关闭先验的对照。',970,20,34,S)
 sh.c.showPage()
if __name__=='__main__':
 pic(structure,6,'两轮真实发布成功。首轮请求 24，第二轮请求 35 绑定 Layout r1 回执，增加回科段，见 round06。')
 for j in [1,2]:pic(lambda:graphpage(j),6+j,f'导出 r{j} 全量图谱，已核对 Layout 实际编译版本与发布图一致。')
 pic(prior,9,'三次真实读取的 82 项 Frequency 候选相同。两版评议与选择的 5 项见 round09。')
 save(V/'graph-proof.json',dict(candidates=candidates,receipt=args(35)['feedback'],versions=[dict(revision=j,
  graph=g[j],hash=fingerprint(g[j]),selected=org[j]['intent']['selection'],binding=org[j]['intent']['binding'],
  verified_compilation=solver[j]['compiled']==g[j])for j in org]))
