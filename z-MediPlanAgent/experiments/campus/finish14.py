"""Report engine. Reads only the verified task, never invokes MediPlan or a network service."""
from .network14 import *
proof=read(V/'verify/proof.json')
assert not floor and not proof['delivery']['current'] and not proof['pending'] and proof['status']=='blocked'
assert proof['initial']==proof['after']==sha256((RUN/'project.sqlite3').read_bytes()).hexdigest()
assert all(solver[j]['feedback']['structure']==dict(stage='macro',status='INFEASIBLE',errors=['macro','INFEASIBLE'],conflicts=[])for j in g)
co={j:solver[j]['coarse']for j in g}
res=[x for x in meter if x['stage']=='reserved']
fees=[x for x in meter if x['stage']=='usage']
acts=[x for x in ev if x['kind']=='model_finished']
deleg={x['n']:x['specialist']for x in ev if x['kind']=='delegated'}
errors=dict(err)
assert len(acts)==len(dec)==len(res)==len(fees)==proof['attempts']==40
assert len(set(a['digest']for a in res))==40
results={10:'任务书 r1 发布',13:'82 条候选',21:'82 条候选',24:'组织 r1 发布',27:'试排 r1 整层无解',30:'82 条候选',35:'组织 r2 发布',38:'试排 r2 整层无解',40:'blocked，未交付'}
trace=[]
for i,(x,y,u,d) in enumerate(zip(acts,res,fees,dec),1):
 assert i==x['n']==y['n']==u['n']==d['n'] and y['privacy']=='checked'
 action=d['actions'][0]['name']
 status=errors[i]['code'] if i in errors else '委派 '+deleg[i] if i in deleg else results.get(i,'角色返回')
 trace.append(dict(n=i,at=u['at'][11:19],role=x['agent'],visible=y['tools'],before=y['versions'],messages=y['messages'],projection=y['digest'],
   action=action,status=status,usage=u['usage'],estimate=u['estimate_nano']/1e9,cumulative=u['total_nano']/1e9))
assert [t['n']for t in trace if t['action']not in t['visible']]==[5,7,18,20]
def layoutpage():
 page(9,'Layout   /   两次试排','两版均止于整层预留','25 个预留单元、公共主干和受控通道需在可建域内共同排布。没有可展示的房间坐标。','真实求解    /    INFEASIBLE    /    未进入房间精排')
 sec(278,'A','两次交给求解器的建筑条件')
 for i,(h,a,b1)in enumerate([('委派试排','r1    /    请求 27','r2    /    请求 38'),('主街轴线下限','6 跨    ·    48 m','5 跨    ·    40 m'),
 ('门厅轴线下限','2 跨    ·    16 m','2 跨    ·    16 m'),('进深参数','未指定分区进深','护理、影像、采血 1 至 3 跨'),('护理回科','经主街','增加 3.6 m 通路'),
 ('求解种子',*[str(a['seed'])for a in co.values()]),('预留阶段用时',*[f"{a['seconds']:.3f} 秒"for a in co.values()]),
 ('分支数    /    冲突数',*[f"{a['phases'][0]['branches']:,}    /    {a['phases'][0]['conflicts']:,}"for a in co.values()]),
 ('整层预留',*[a['status']for a in co.values()])]):
  y=348+53*i
  if i==8:box(52,y-35,976,52,'#FAEEEA')
  line(52,y-35,1028,y-35,L,.8)
  word(62,y,h,19,S)
  for j,t in enumerate([a,b1]):word(350+325*j,y,t,21,R if i==8 else I,'B'if i in [0,8]else'R',width=319)
 para(52,851,'两版均采用 8 m 柱跨，西入口门厅预留 12 m 前场，主街侧保护 4 m，采血支廊侧留 6 m 凹口。以上都是求解输入，不能当成现场尺度或已建成的空间。',970,21,34)
 sec(1018,'B','反馈给出了检查对象，未给出矛盾组合')
 para(52,1082,'首轮提示医护通道、门诊主街、护理候诊，次轮改为医护通道、医技分配、门诊主街。两次具体冲突清单均为空。表内冲突数是求解器搜索统计。',970,21,34)
 para(52,1206,'两次都在第一阶段判定当前预留模型无解，未超时。结构、尺寸和种子同时变化，不能据此把失败归给某条边、走廊长度、总面积或任务本身。',970,21,34,S)
 sh.c.showPage()
def conclude():
 page(10,'Lead   /   独立读回','无可选平面，任务已终止','2026.12.24    22:05:40 – 22:10:46    /    一次真实冷启动    /    无待续节点','正式读回    /    blocked    /    delivery.current = false')
 for i,(n,role,t)in enumerate([('01–11','Analyst','Lead 两次委派。第 10 次请求发布 80 间房和容量假设。'),
 ('12–25','Topology','两次读取先验。修正节点重名、字段和必要开口后发布 r1。'),
 ('26–28','Layout','发布 r1 试排失败回执。没有组团预排坐标。'),
 ('29–36','Topology','再次读取先验，用首轮回执修订接入，发布 r2。'),
 ('37–39','Layout','按新版重新编译、试排。仍在整层预留判无解。'),
 ('40','Lead','报告阻塞。没有候选可选，未发布 floor_layout。')]):
  y=295+i*72
  if i<5:line(184,y-8,184,y+64,L,2)
  dot(184,y-8,6,R if i in (2,4,5)else I)
  word(52,y,n,21,S);word(215,y,role,22,I,'B');word(374,y,t,20,R if i==5 else I,width=650)
 sec(797,'A','独立进程复核')
 para(52,856,'inspect 读到任务书 r1、组织 r2 和试排 r2。handoff 退出码为 2，缺少当前平面。前后库文件指纹一致。入口门位、功能配对、墙柱、房间形体及实际通行均未能核验。',970,21,34)
 sec(1026,'B','请求与计费')
 para(52,1086,'40 / 68 步，40 / 68 次请求。输入 476,104 tokens，输出 63,753 tokens。按每百万输入 0.70 元、输出 2.80 元估算为 0.5117812 元。缓存按普通输入，账户倍率与实扣未知。',970,21,34)
 word(52,1230,'Tokease    /    deepseek-v4.1-flash-1214/bd3',21,S)
 word(52,1282,'下一步先离线定位相互排斥的预留条件。暂不接入 Rhino。',22,R,'B')
 sh.c.showPage()
if __name__=='__main__' and sys.argv[1:]==['stages']:
 pic(layoutpage,10,'Layout 两次实际预留均 INFEASIBLE，具体冲突列表为空。无预排或房间坐标。')
 pic(conclude,11,'正式 inspect 返回 blocked，handoff 退出 2。库读回前后 SHA-256 一致。22:03:49 明确补充授权后唯一启动，40 次逐笔 usage 见 trace.json，未追加测试。')
 save(V/'trace.json',trace)
