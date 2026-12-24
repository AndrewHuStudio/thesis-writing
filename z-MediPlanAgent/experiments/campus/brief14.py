from .actions14 import *
from collections import Counter
brief=hist['design_brief',1]
rooms=brief['problem']['rooms']
groups={'PUB':'门诊公服','IM':'内科','SU':'外科','ENT':'耳鼻喉科','CARE':'护理治疗','DX':'影像检查','LAB':'采血检验','RX':'药事','TEAM':'医护','OPS':'后勤','MEP':'设备','CORE':'交通核'}
colors=['#EAE7DB','#DCE6EE','#DAE7DB','#E9E2EB','#EFDCD5','#CDE3E4','#D6EAE6','#EFE5CB','#DEE1E3','#DEE2DD','#E5E5E5','#DFE1E5']
tint=dict(zip(groups,colors))
def briefpage():
 q=brief['problem']['brief']['consultation']
 assert len(rooms)==80 and q['patients']==22 and q['capacity']==16.02 and q['contacts']==16
 page(3,'Analyst   /   任务书 r1','从独立到诊人数核对分科容量','请求 10 发布    /    80 间功能房    /    5 间诊室    /    12 个功能分区','真实模型分析    /    以下客流与设备选择为模拟假设，未经实地核实')
 sec(282,'A','本层模拟高峰   09:00 – 10:00')
 for i,(k,t)in enumerate([('22 人','本层独立到诊'),('6 人','仅检查等不问诊'),('16 次','首接，另计回诊 0 次'),('16.02 次','分科产能合计')]):
  x=54+247*i;word(x,373,k,37,R,'B');word(x,416,t,19,S)
 for j,s in enumerate(['用途','诊室','首接','回诊','每室每小时','利用率','产能 / 小时']):word([54,237,337,438,542,727,873][j],508,s,19,S)
 for i,d in enumerate(q['assumptions']['demand']):
  a=q['by_activity'][d['activity']];y=568+60*i
  line(52,y-40,1028,y-40,L,1)
  for j,s in enumerate([d['activity'],a['rooms'],d['first'],d['returns'],d['per_room_hour'],f"{d['utilization']:.0%}",f"{a['capacity']:.2f}"]):word([54,237,337,438,542,727,873][j],y,s,22,R if j==6 else I)
 para(52,764,'人数与接诊次数通过算术校验。外科和耳鼻喉科的推定需求恰好用足产能，内科仅余 0.02 次。未计同小时回诊，任务书尚无实测数据支撑。',970,22,36)
 sec(912,'B','房间分配   /   不含后来生成的公共骨架')
 count=Counter(n['service'] for n in rooms.values())
 for i,k in enumerate(groups):
  x=52+246*(i%4);y=950+74*(i//4)
  box(x,y,231,59,tint[k]);word(x+12,y+38,groups[k],21);word(x+213,y+38,str(count[k]),23,I,'B','r')
 para(52,1228,'80 间房的策划净面积中值合计 2,120 ㎡，尚未计入主厅、通道与墙体。模型另列 CT 和 DR，是否应在本层设置须复核。',972,22,36,S)
 sh.c.showPage()
def register():
 ordered=[(k,x)for grp in groups for k,x in sorted(rooms.items()) if x['service']==grp]
 assert len(ordered)==80
 page(4,'Analyst   /   80 间房','任务书的全部房间实例','按功能分区列出房间编号、用途及策划净面积范围（㎡）。放大查看。','任务书 r1    /    面积为策划偏好，尚无几何含义')
 for j in range(2):
  x=52+j*496
  for i,h in enumerate(['编号','名称','策划范围']):word(x+[10,134,362][i],251,h,18,S)
  for i,(key,n)in enumerate(ordered[j*40:j*40+40]):
   y=266+i*26
   box(x,y,474,24,tint[n['service']]);word(x+10,y+18,key,15,I,'B')
   word(x+134,y+18,n['name'],16,width=220)
   lo,hi=n['range_m2'];word(x+363,y+18,f'{lo:g}–{hi:g}',15)
 sh.c.showPage()
if __name__=='__main__':
 pic(briefpage,4,'Analyst 请求 10 发布 r1。22 人中 16 人问诊，5 间诊室合计 16.02 次，几乎无余量。原始假设和算术核验分列。')
 pic(register,5,'共 80 间房。真实房间实例与策划区间见 round05。Topology 请求 13 读取 Frequency。')
