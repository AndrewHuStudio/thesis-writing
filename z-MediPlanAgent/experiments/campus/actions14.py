"""Read only this run's role actions and store."""
from .sheets14 import *
from . import sheets14 as sh
from contextlib import closing
with closing(sqlite3.connect((RUN/'project.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as conn:
 hist={(k,n):json.loads(raw) for k,n,raw in conn.execute('select key,revision,value from artifact_revisions order by revision')}
def latest(k):
 a=[x for (name,i),x in hist.items()if name==k];return a[-1] if a else {}
b=latest('design_brief');o=latest('ground_organization');st=latest('ground_study');floor=latest('floor_layout')
ev=rows("events");dec=rows("decisions");meter=rows("meter")
def args(n):return json.loads(dec[n-1]['actions'][0]['arguments'])
err=[(x['n'],x.get('receipt',{}).get('error'))for x in ev if x.get('receipt',{}).get('error')]
def pic(fn,k,msg):
 path=V/'previews'/f'round{k:02d}.pdf'
 log(msg)
 new(path);fn();sh.c.save()
 render(path,0,path.with_suffix('.png'))
def first():
 assert [q.get('code')for n,q in err[:4]]==['schedule','capacity','capacity','permission_denied']
 page(2,'需求策划   /   第一次委派','客流与诊室容量没有对齐','真实请求 02 至 06     /     以下均为草案     /     未发布到任务书','真实模型    /    退回记录    /    170 人是本轮模型假设')
 sec(282,'A','三次校验和一次未获授权的调用')
 for i,(no,cause,summary)in enumerate([
  (2,'基本功能不全','第一份草案共 52 间，缺少护理所需的护士站。'),
  (3,'独立人数不合','补齐护士站后共 53 间。首接 29 人加仅检查 36 人，合计 65 人，未覆盖假定的 170 人。'),
  (4,'诊室容量不足','将三科首接增至 134 人，加入 4 次同小时回诊。七间诊室只能承接 37.8 次。'),
  (5,'工具权限收窄','此前累计三次失败，当前只开放结束工具。模型仍试图提交，权限检查拒绝，未作新容量验算。')]):
  y=355+i*131;word(52,y,f'{no:02d}',22,R,'B');word(130,y,cause,24,I,'B')
  para(130,y+40,summary,875,20,32,S)
 sec(912,'B','请求 04 的供需差异   /   同一高峰小时')
 q=args(4);counts={t.split()[0]:int(t.split()[1]) for t in q['rows']}
 for i,row in enumerate(q['capacity']['demand']):
  y=982+i*81;name=row['activity'];demand=row['first']+row['returns']
  supply=counts[name]*row['per_room_hour']*row['utilization']
  word(52,y,name,21,I,'B')
  box(250,y-21,8*demand,14,'#D5DBDA');box(250,y,8*supply,14,R)
  word(1002,y+6,f'{demand:g}  /  {supply:.1f}',22,I,'B','r')
 word(52,1223,'灰色为问诊需求，朱红为估算产能。每室每小时 6 次，利用率 90%。',20,S)
 word(52,1280,'请求 06 结束首次分析，Lead 在请求 07 发起新的分析委派。',22,R,'B')
 sh.c.showPage()
if __name__=='__main__' and sys.argv[1:]==['first']:
 pic(first,3,'22:03:49 补充授权已核验，唯一运行 22:05:40 启动。首次分析因护士站缺项与两次容量错误未发布。请求 07 重新委派分析，详见 round03。')
