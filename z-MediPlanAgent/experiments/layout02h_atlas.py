"""Vector review plates for the archived H5 experiment, in screenshot orientation."""
import sys
from textwrap import wrap

import pymupdf as pdf
from shapely import Polygon, box, union_all, get_parts, LineString
from shapely.geometry import shape
from shapely.affinity import scale
from experiments.layout02g_atlas import txt, color, INK, TEAL, GREY, LINE, RED, scene, draw
from experiments.layout02h_boundary import ACCEPTANCE, read, features
from experiments.layout02h_review import local, inverse

GREEN=color('c8eadb')
PURPLE=color('bba5d9')
WARM=color('f6e3d2')


def page(doc,title,caption):
    p=doc.new_page(width=1191,height=842)
    txt(p,40,34,'MEDIPLAN    /    LAYOUT  02H-A      +      2026.12.13',10,TEAL)
    txt(p,1110,34,f'{p.number+1:02d}',11,TEAL)
    p.draw_line((40,48),(1151,48),color=TEAL,width=1)
    txt(p,39,86,title,24)
    txt(p,40,113,caption,11,GREY)
    p.draw_line((40,785),(1151,785),color=LINE)
    txt(p,40,810,'离线研究    /    真实截图为读图依据，标注待人工核定。生成图尺寸为均匀缩放后的测试值。',10,GREY)
    txt(p,987,810,'不用于施工或报审',10,RED)
    return p


def paragraph(p,x,y,title,body,width=31):
    txt(p,x,y,title,15,TEAL)
    for j,s in enumerate(wrap(body,width=width)):
        txt(p,x,y+26+j*19,s,12)


def transform(bounds,area,z=None):
    a,b,c,d=bounds
    x,y,w,h=area
    z=z or min((w-20)/(c-a),(h-20)/(d-b))
    return lambda q:(x+w/2+(q[0]-(a+c)/2)*z,y+h/2+(q[1]-(b+d)/2)*z)


def original(p,root,r,area,overlay):
    w,h=r['pixels']
    xy=transform((0,0,w,h),area)
    p.insert_image(pdf.Rect(*xy((0,0)),*xy((w,h))),filename=str(root/r['source']))
    if overlay:
        for name,pts,col in features(r):
            c=color(col[1:])
            p.draw_polyline(list(map(xy,pts)),color=c,fill=c if name!='shell' else None,
                            fill_opacity=.26,closePath=True,width=1.6)
        for entry in r['entries']:
            p.draw_line(*map(xy,entry['span']),color=color('0059cb'),width=4)


def sources(doc,root):
    for i in range(1,6):
        r=read(root/f'boundary/H{i}.json')
        p=page(doc,f"H{i}    /    {r['title']}",'未见项目名称     ·     '+r['level']+'     ·     原截图与同尺度叠加     ·     红为外沿，绿为庭院，紫为局部核心，橙为存疑区，蓝为入口候选')
        for j in range(2):
            original(p,root,r,(34+561*j,130,559,446),j)
        p.draw_line((40,588),(1151,588),color=LINE)
        paragraph(p,42,618,'空间组织',r['reading'],29)
        paragraph(p,423,618,'取界方法',r['note'],28)
        paragraph(p,797,618,'需要核对',r['unknown'],28)
        txt(p,42,763,f"原图 {r['pixels'][0]} × {r['pixels'][1]} px     /     内孔 {len(r['courts'])}     /     局部保留 {len(r['cores'])}     /     建筑外沿与用地边界分开，未推断真实红线。",10,GREY)


def geometry(root,arm):
    folder=root/arm
    m=read(root/('C' if arm=='A' else arm)/'mask.json')
    layout=local(read(folder/'floor_layout.json'),m)
    info={s['id']:s for s in read(folder/'audit.json')['spaces']}
    names={k:s['name'] for k,s in info.items()}
    for k in names:
        if k.split(':')[1] in ('exam','sample','treatment'):
            names[k]+=k[-1]
    names.update({'topology:arrival:1':'到达','topology:patient_link:1':'患者通道',
                  'topology:work_link:1':'受控工作通道'})
    polys={s['id']:Polygon(s['polygon']['exterior']) for s in layout['spaces']}
    d=scene(polys,names,{k:s['type'] for k,s in info.items()},
            [dict(o,b=o['to_id']) for o in layout['openings']])
    def metric(obj):
        return scale(shape(obj),.001,.001,origin=(0,0))
    shell=metric(m['shell'])
    return d,m,shell,metric(m['court']),[metric(c) for c in m['cores']]


def fill(p,xy,g,col,border=GREY,opacity=1):
    for poly in get_parts(g):
        if not poly.is_empty and poly.geom_type=='Polygon':
            p.draw_polyline(list(map(xy,poly.exterior.coords)),color=border,fill=col,fill_opacity=opacity,
                            width=.7,closePath=True)


def plan(p,root,arm,area,mode='plan',ratio=None,detail=False):
    d,m,shell,court,cores=geometry(root,arm)
    if arm!='A' or mode=='replay':
        d['bounds']=union_all([shell,*d['p'].values()]).bounds
    xy=transform(d['bounds'],area,ratio)
    if arm!='A' or mode=='mask':
        fill(p,xy,shell,WARM)
        fill(p,xy,court,GREEN,TEAL)
        for c in cores:
            fill(p,xy,c,PURPLE)
        txt(p,*xy(court.centroid.coords[0]),'中庭保留',11,TEAL,True)
    if mode=='mask':
        return
    if mode=='seats':
        d['items']=[]
        for r in read(root/arm/'usage.json')['rooms'].values():
            for x,y,u,v in (r['witness'] or {}).get('seats',[]):
                d['items'].append([q/1000 for pt in [(u,y),(x,v)] for q in inverse(pt,m)])
    draw(p,d,area,ratio,detail=detail)
    for door in d['doors']:
        if door['b']:
            p.draw_line(*map(xy,door['segment']),color=TEAL,width=.85)
    if mode=='replay':
        occupied=union_all(list(d['p'].values()))
        fill(p,xy,shell,None,RED)
        for g in [court,*cores]:
            fill(p,xy,g,None,RED)
        fill(p,xy,occupied-shell,RED,RED,.55)
        for g in [court,*cores]:
            fill(p,xy,occupied & g,RED,RED,.55)
    if mode=='route':
        for leg in read(root/arm/'routes.json')['segments']:
            col={'patient':'b22738','staff':'004f99','clean_supply':'00845f'}[leg['kind']]
            pts=[xy([v/1000 for v in inverse(q,m)]) for q in leg['points']]
            p.draw_polyline(pts,color=color(col),width=1.1,closePath=False)


def opening(doc,root):
    p=page(doc,'一处中庭，三条交通带，十七个空间','固定外轮廓实验    /    H5 门诊    ·    保留 22 条直通和 9 条分隔    ·    生成图沿用截图方向，图上方不代表北方')
    plan(p,root,'C',(43,133,598,620),detail=True)
    txt(p,678,186,'在已标注的边界内可生成',24,TEAL)
    txt(p,678,227,'房间使用条件仍有缺口',24)
    paragraph(p,678,288,'01    几何结果','全部空间避开中庭和四处保留区。22 个内部开口和 1 个外门均落在相应边界，21 条指定路线未报告阻断。',34)
    paragraph(p,678,414,'02    代价','与原规则搜索相比，交通增加约 32 平方米，候诊试排少 9 席。转向复测后，仍有 4 间未通过使用检查。',34)
    paragraph(p,678,545,'03    成立条件','H5 没有比例尺。采用每像素 33.55 毫米的统一试验尺度，墙厚、柱网和外部接近条件未知。',34)
    txt(p,678,698,'图例   绿为中庭，紫为核心，浅褐为余量。',11,GREY)
    txt(p,678,723,'绿线断口为内门，红三角标示测试外门。',11,GREY)


def comparison(doc,root):
    p=page(doc,'A 与 C    /    同一任务书下的两种组织','左为 02G 原始规则搜索结果，右为 C 固定边界结果。图面同向、同尺度，各自居中。两组的搜索域不同。')
    for i,(arm,label,note) in enumerate([('A','A    规则搜索区域','交通 83.00 ㎡    /    候诊 26 席    /    组团连续 5 组'),
            ('C','C    固定中庭与核心','交通 115.05 ㎡    /    候诊 17 席    /    组团连续 4 组')]):
        x=40+563*i
        txt(p,x,157,label,16,TEAL)
        plan(p,root,arm,(x,179,547,535),ratio=20)
        txt(p,x,751,note,11)
    p=page(doc,'B    /    在同一轮廓内锁定原直排模型','左图是将 A 按固定接驳坐标叠回 H5 的冲突诊断。右图是 B 的输入域。B 没有可供绘制的生成平面。')
    plan(p,root,'A',(40,135,540,496),'replay')
    plan(p,root,'C',(608,135,540,496),'mask')
    paragraph(p,43,664,'A 直接叠回会占满中庭','红色为冲突区。外越 4.87 ㎡，占庭 62.83 ㎡，压核心 3.03 ㎡。这里没有搜索 A 的其他刚体位置。',40)
    paragraph(p,604,664,'B 得到不可行回执','500 毫米格网保留 1552 格。直排模型在此域内无解。格网收缩和排布假设均可能排除解，不能外推至其他模型。',41)
    p=page(doc,'C    /    中庭边界分配给候诊和患者通道','黄为患者交通与候诊，青为工作通道，蓝为诊疗。白色小矩形为候诊座位试排范围。')
    plan(p,root,'C',(38,128,630,643),'seats',detail=True)
    paragraph(p,692,192,'内圈与外圈','图上侧三间诊室与左侧两间处置室夹在两条交通带之间。患者从中庭侧进入，工作人员从靠外侧的受控带进入。',34)
    paragraph(p,692,334,'候诊的两段界面','公共候诊沿庭院约 9.65 米，检查候诊沿庭院约 8.58 米。检查候诊围绕转角展开，长窄段压低了座位容量。',34)
    paragraph(p,692,476,'未利用的五块余量','浅褐区域共 17.79 ㎡，最大一块 8.13 ㎡。尚未证明能容纳构造、设备或通行。门窗采光也未核实。',34)
    paragraph(p,692,618,'相对原图','保留中庭与折角，但重新分配了接待与医技。原图含给食、影像等多种功能，试验任务书不覆盖这些功能。',34)
    p=page(doc,'交通    /    三类路径在入口附近仍有交集','红为患者，蓝为医护，绿为洁物。叠线取自交通空间内两道实际开口之间的通行校验，颜色重叠处可能相互遮挡。')
    plan(p,root,'C',(40,131,624,635),'route')
    paragraph(p,688,184,'按指定路线复核','检查有前后门段的穿越空间，净通行试探直径为 1.20 米。首末端无完整门对的段沿用既有量测。未进行人群仿真。',34)
    txt(p,690,341,'平均路线长度（米）',15,TEAL)
    for j,row in enumerate([('类别','A','C'),('患者 10 条','14.73','21.74'),('医护 6 条','13.75','18.89'),('洁物 5 条','10.80','14.31')]):
        for x,v in zip([690,892,1012],row):
            txt(p,x,384+40*j,v,13)
        p.draw_line((690,397+j*40),(1119,397+j*40),color=LINE)
    paragraph(p,690,582,'绕庭的代价','长度含任务书的假设接驳段。固定边界后的三类均值均升高。两个交通带在到达区相接，不能判定为全程分流。',34)



def arrival(doc,root):
    p=page(doc,'局部三    /    入口、挂号与三条交通带的交接','放大左下翼。红为患者路径，蓝为医护路径，绿为洁物路径。截断线随局部范围裁切，图框不等于建筑边界。')
    d,m,_,_,cores=geometry(root,'C')
    clip=box(-.1,12,9.3,24.4)
    xy=transform(clip.bounds,(52,135,531,623))
    for c in cores:
        fill(p,xy,c & clip,PURPLE)
    for k,g in d['p'].items():
        col={'arrival':'f8cd83','patient_link':'faddac','work_link':'99d7d2',
             'wait':'ffedc3','entry':'fac5a9'}.get(k.split(':')[1],'dfecf4')
        fill(p,xy,clip & g,color(col))
    for o in d['doors']:
        wall=LineString(o['segment'])
        if clip.covers(wall):
            p.draw_line(*map(xy,wall.coords),color=(1,1,1),width=4)
            if not o['to_id']:
                p.draw_line(*map(xy,wall.coords),color=RED,width=2)
    for r in read(root/'C/routes.json')['segments']:
        line=LineString([[v/1000 for v in inverse(q,m)] for q in r['points']])
        for g in get_parts(line & clip):
            if g.geom_type=='LineString' and not g.is_empty:
                c={'patient':'b22738','staff':'004f99','clean_supply':'00845f'}[r['kind']]
                p.draw_polyline(list(map(xy,g.coords)),color=color(c),width=1.4,closePath=False)
    for x,y,label in [(2.7,22.5,'患者主入口'),(2.7,19.1,'挂号咨询台'),(3.8,13.4,'处置室 2'),
                       (7.89,19.7,'公共候诊'),(4.3,16.65,'到达区'),(2,16.8,'保留')]:
        txt(p,*xy((x,y)),label,11,INK,True)
    paragraph(p,642,206,'入口与挂号分别向到达区开门','底边红线是试验外门。患者需经右侧到达区进入挂号或候诊。原图下足室旁的线条不足以确认外门，未作为固定开口。',36)
    paragraph(p,642,361,'左上窄口连接受控工作通道','到达区与工作通道的共墙由早期的 1.28 米调至 1.30 米，才容下 1.20 米开口及两端各 0.05 米的试验余量。',36)
    paragraph(p,642,516,'下一步应减少折返','到达区绕保留楼梯转折，右侧短边同时衔接候诊和患者通道。路径能够通过，但患者和医护仍需在局部共享交通。',36)


def details(doc,root):
    p=page(doc,'局部一    /    双门诊室的实际门位与使用区','保持 6 个开口不动，仅将导出图恢复到截图方向。三间诊室均得到同类布置，原始检测结果单独保留。')
    d=geometry(root,'C')[0]
    fits=read(root/'C/review.json')['rotation_fits']
    xy=transform(union_all([d['p'][k] for k in fits]).bounds,(43,201,700,468))
    for k,trial in fits.items():
        fill(p,xy,d['p'][k],color('edf5fa'),INK)
        for group,label,col in [('lane','通行','ffe1a8'),('bed','检查床区','acd6f2'),('desk','问诊区','b1c8f0'),
                                ('washing','操作','a8dfd6'),('basin','盆','91b0aa')]:
            g=box(*trial[group])
            fill(p,xy,g,color(col))
            txt(p,*xy(g.centroid.coords[0]),label,11,INK,True)
        for segment in trial['openings'].values():
            p.draw_line(*map(xy,segment),color=TEAL,width=5)
    txt(p,263,184,'受控工作通道     /     每间上侧各一门',12,TEAL)
    txt(p,263,700,'患者分流通道     /     每间下侧各一门',12,TEAL)
    paragraph(p,780,217,'每间 2.90 × 5.517 米','深绿线为实际 1.20 米门段。通行带贯穿两门，检查床、问诊、洗手和操作区不重叠。',26)
    paragraph(p,780,394,'原检测的方向限制','原双门检测只处理水平门段。复测读取导出文件并逆旋转，禁止移动门位。原始通过 5 间，补测后合计 8 间。',26)
    paragraph(p,780,577,'仍需专业复核','活动区能放下，不代表开门扇、患者隐私、采光或设备接口已解决。',26)
    p=page(doc,'局部二    /    共墙够长，门前仍可能走不通','同一检查候诊与两间采样室。红线为失败门位，绿线为改选门位。小圆表示同侧 1.20 米直径通行试探。')
    for j,arm in enumerate(['Cdoor','C']):
        d=geometry(root,arm)[0]
        rooms={k:g for k,g in d['p'].items() if k.startswith(('brief:diagnostic_wait','brief:sample'))}
        x=55+555*j
        xy=transform(union_all(list(rooms.values())).bounds,(x,182,505,431))
        txt(p,x,159,['Cdoor    门外余隙过窄','C    转到另一段共墙'][j],16,TEAL)
        for k,g in rooms.items():
            fill(p,xy,g,color('ffe1a8' if 'wait' in k else 'bfdef3'))
            txt(p,*xy(g.representative_point().coords[0]),d['names'][k],10,INK,True)
        for o in d['doors']:
            if o['from_id'] not in rooms:
                continue
            seg=o['segment']
            p.draw_line(*map(xy,seg),color=(1,1,1),width=3)
            if o['id']=='opening_003':
                c=[RED,TEAL][j]
                p.draw_line(*map(xy,seg),color=c,width=4)
                mid=LineString(seg).centroid
                center=xy((mid.x-.602*(1-j),mid.y-.602*j))
                p.draw_circle(center,abs(xy((.6,0))[0]-xy((0,0))[0]),color=c,width=1.2)
        paragraph(p,x,655,['未通过    /    采样流线','通过    /    仅调整第 003 号门'][j],
                  ['门朝向折回的狭缝，检查候诊侧没有足够的回转范围。原位虽然落在共墙上，采样路径依然被阻断。',
                   '检查共墙两侧的净空，优先选择可通行的长边。原有房间和直通关系全部保留。右侧采样室宽度仍差 60 毫米。'][j],39)
    arrival(doc,root)
    p=page(doc,'验收边界    /    几何成立，使用条件部分成立','同一份 17 实例输入。B 没有平面，各项保持空缺。C 的生成区域为暂定楼板，未核定墙厚。')
    rows=[('检查项','A  原搜索区域','B  限定直排','C  绕庭布置'),
        ('状态','最优解（该模型）','不可行','12 个可选几何'),
        ('内部直通及外门','22 + 1','—','22 + 1'),
        ('面积误差在百分之一内','9 / 14','—','14 / 14'),
        ('交通面积（平方米）','83.00','—','115.05'),
        ('按百分之十预留估算总量','400.83','—','436.73'),
        ('候诊试排座位','26','—','17'),
        ('原使用检查','10 / 12','—','5 / 12'),
        ('含定门位转向复测','10 / 12','—','8 / 12')]
    for j,row in enumerate(rows):
        y=165+42*j
        for x,v in zip([43,404,682,894],row):
            txt(p,x,y,v,13,TEAL if not j else INK)
        p.draw_line((40,y+12),(1145,y+12),color=LINE)
    paragraph(p,43,576,'两间处置室','原试摆要求相邻双门和至少 6.15 × 3.50 米。仅矩形下限就超过每间 20 平方米的任务书目标。',28)
    paragraph(p,424,576,'洁物间与采样室','洁物间为折形，原矩形试摆未确认。采样室 1 短边 2.74 米，试摆需要 2.80 米。其余五处没有专用试摆。',28)
    paragraph(p,803,576,'不能直接用于实施','边界内缩 100 毫米后未找到候选。优先核实墙线和核心尺寸，再研究净楼板与房间的联合分配。',27)
    txt(p,42,752,'所有试摆阈值来自既有实验。任务书总量目标为 420 平方米，C 加计构造余量后超出约 16.73 平方米。',11,RED)


def build(root):
    assert len(read(root/'C/review.json')['remaining'])==4
    assert len(read(root/'A/review.json')['remaining'])==2
    assert read(root/'Bmain/result.json')['status']=='infeasible'
    assert read(root/'Cdoor/routes.json')['blocked']==[['f_sample','brief:diagnostic_wait:1']]
    doc=pdf.open()
    opening(doc,root)
    sources(doc,root)
    comparison(doc,root)
    details(doc,root)
    doc.set_toc([[1,name,k+1] for k,name in enumerate(['实验结论','H1','H2','H3','H4','H5',
        '同尺度比较','冲突与无解','中庭与组团','交通路径','双门诊室','采样门调整','入口与交通','验收边界'])])
    doc.save(root/'Layout02H-A.pdf',deflate=True,garbage=4)
    doc.close()


if __name__=='__main__':
    build(ACCEPTANCE/sys.argv[1])
