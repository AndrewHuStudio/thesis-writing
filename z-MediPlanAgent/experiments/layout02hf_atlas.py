"""A3 atlas. Coordinates in the drawing layer match the original upright SVG group."""
from itertools import pairwise
import sys

from shapely.geometry import shape
from shapely import box, Point, maximum_inscribed_circle
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader

from experiments.layout02hb_draw import Book, frame, H, TEAL, RED, MUTED, RULE, INK, PAPER, WHITE
from experiments.layout02hc_atlas import chart_at
from experiments.layout02hf_audit import ARCHIVE, read, ACCEPTANCE

VIOLET = '#774F91'
GOLD = '#9C630B'
BLUE = '#1267A7'
PALETTE = {'诊疗':'#BFDDF1','公共交通':'#F9EBCB','核心':'#B8ACC9','候诊':'#F7CE86',
           '门厅':'#A2D6CE','服务':'#DBE5EC','入口':'#F4B1A3','未分配':'#F0F1ED'}


def tone(s):
    t = s['type']
    if t=='vertical_core':
        return '核心'
    if t in ('treatment','consultation','resuscitation','laboratory','examination'):
        return '诊疗'
    if t in ('corridor','vestibule'):
        return '公共交通'
    if t=='hall':
        return '候诊' if '候' in s['name'] else '门厅'
    if t=='entrance':
        return '入口'
    return '服务'


class Atlas(Book):
    def __init__(self,root):
        super().__init__(root,'02H-F','真实医疗建筑平面盲测与多形态泛化验证')
        folder, = ARCHIVE.glob('20_*')
        self.image = ImageReader(str(next(folder.glob('*.jpg'))))
        self.site = read(root/'blind/site.json')
        self.info = {v['id']:v for v in read(root/'blind/brief.json')['instances']}
        self.shell = shape(self.site['shell'])
        self.unit = self.site['mm_px']/1000
        self.result = read(root/'evaluation.json')

    def start(self,tag,title,desc):
        if self.i:
            self.c.showPage()
        self.i += 1
        self.c.bookmarkPage(str(self.i))
        self.c.addOutlineEntry(title,str(self.i))
        self.text(38,33,'MEDIPLAN    /    LAYOUT  02H-F',11,TEAL,True)
        self.text(305,33,tag,11,MUTED)
        self.text(1152,33,f'2026.12.14     /     {self.i:02}',11,TEAL,True,'right')
        self.line((38,47),(1152,47),TEAL,1.3)
        self.text(38,84,title,24,INK,True,limit=1100)
        self.text(39,111,desc,12,MUTED,limit=1110)
        self.line((38,783),(1152,783))
        for i,(s,c) in enumerate(PALETTE.items()):
            x = 39+i*92
            self.rect(x,801,15,10,c)
            self.text(x+19,811,s,10)
        self.text(1150,812,'20 号   /   图面尺度估算    ·    离线研究，非施工图',10,MUTED,False,'right')

    def clip(self,area):
        x,y,w,h = area
        self.c.saveState()
        p = self.c.beginPath()
        p.rect(x,H-y-h,w,h)
        self.c.clipPath(p,stroke=0)

    def photo(self,area,bounds,rotate=True):
        self.clip(area)
        xy,z = frame(bounds,area,0)
        x,y = xy((0,0))
        self.c.translate(x,H-y)
        if rotate:
            self.c.translate(3260*z,-2444*z)
            self.c.rotate(90)
        else:
            self.c.translate(0,-3260*z)
        self.c.drawImage(self.image,0,0,2444*z,3260*z)
        self.c.restoreState()
        return xy

    def circle(self,p,rad,col):
        self.c.setFillColor(HexColor(col))
        self.c.circle(p[0],H-p[1],rad,stroke=0,fill=1)

    def scale_bar(self,x,y,z):
        length = 10*z/self.unit
        self.line((x,y),(x+length,y),INK,1.5)
        for j in range(3):
            self.line((x+j*length/2,y-4),(x+j*length/2,y+4),INK,1)
        self.text(x,y+14,'0',9)
        self.text(x+length,y+14,'10 m',9,INK,False,'center')

    def paint(self,name,area,bounds=None,labels='id',flows=False,trial=False,details=False,theme=False):
        folder = self.root/name
        plan = read(folder/'floor.json')
        cells = {k:shape(v) for k,v in plan['rooms_px'].items()}
        rect = bounds or self.shell.bounds
        xy,z = frame(rect,area,7)
        def point(q):
            return xy((q[0]/self.unit,q[1]/self.unit))
        def fill(g,col,border=INK,lw=.48):
            self.polygon(list(map(xy,g.exterior.coords)),col,border,lw)
        def metric(t,c):
            self.polygon(list(map(point,box(*t).exterior.coords)),c,TEAL,.45)
        self.clip(area)
        fill(self.shell,PALETTE['未分配'],INK,1.1)
        use = read(folder/'usage.json')
        routes = read(folder/'routes.json')
        for k,g in cells.items():
            col = PALETTE[tone(self.info[k])]
            if theme:
                col = {True:'#76C7B4',False:'#EB9F86',None:'#DFE5EA'}[use[k]['passed']]
            fill(g,col,lw=min(.8,z*.9))
        for t in self.site['structure']:
            fill(shape(t),INK,INK)
        if trial:
            for k,u in use.items():
                if not u['witness']:
                    continue
                w = u['witness']
                if u['trial']=='single_row':
                    for seat in w:
                        metric(seat,'#24766E')
                else:
                    for t in w.get('zones',{}).values():
                        metric(t,'#DFEFEC')
                    for t in w.get('items',{}).values():
                        metric(t,'#517B9C')
                    if w.get('block'):
                        metric(w['block'],'#759BAC')
        if flows:
            for trip in routes['scenarios']:
                if not trip['verified']:
                    continue
                hue = GOLD if trip['kind']=='patient' else VIOLET
                for leg in trip['parts']:
                    for a,c in pairwise(leg['points_m']):
                        self.line(point(a),point(c),hue,.9)
        if labels:
            x,y,w,h = area
            for k,g in cells.items():
                if name=='A':
                    for t in self.site['structure']:
                        g = g-shape(t)
                q = maximum_inscribed_circle(g,tolerance=.15).coords[0] if not g.equals(g.envelope) else g.centroid.coords[0]
                u,v = xy(q)
                if not (x+10<u<x+w-10 and y+6<v<y+h-6):
                    continue
                span = 2*g.boundary.distance(Point(q))*z
                text = k if labels=='id' else k+' '+self.info[k]['name']
                width = min(2*(u-x)-3,2*(x+w-u)-3,span*1.08)
                if labels!='id' and width<5*len(text):
                    text = k
                if width>10:
                    self.text(u,v+2.4,text,8.3 if labels=='id' else 10,INK,True,'center',width)
        for r in plan['relations']:
            for witness in r['witnesses']:
                if name=='A':
                    self.circle(xy(witness['observed_px']),2.6 if r['kind']=='entrance' else 1.7,RED)
                    continue
                a,c = map(point,witness['segment_m'])
                kind = witness['purpose']
                if kind in ('continuous','service'):
                    self.line(a,c,VIOLET if kind=='service' else TEAL,2 if details else 1.25)
                elif kind=='exterior':
                    self.line(a,c,RED,3.3)
                    self.circle(((a[0]+c[0])/2,(a[1]+c[1])/2),2.4,RED)
                else:
                    self.line(a,c,WHITE,2.4)
                    if details:
                        self.circle(a,1.2,INK)
                        self.circle(c,1.2,INK)
        self.c.restoreState()
        return xy,z


def introduction(b):
    b.start('盲测结论    /    哈尔滨医科大学附属第一医院门诊保健大楼','100 个空间完成重排，两组入选方案相同',
            '原图只用于审计、边界、核心和面积提取。生成时隐藏可移动空间轮廓和室内开口坐标，保留功能、关系、入口与开口证据数量。')
    for j,(k,title,caption) in enumerate([('A','A   /   原图标注','红点是位置证据，没有实测宽度。'),
                                       ('C5','B5  =  C5   /   生成平面','保留 10 个核心，90 个非核心轮廓均有变化。')]):
        x = 39+j*565
        b.paint(k,(x,143,550,349),labels=False)
        b.text(x+6,523,title,16,INK,True)
        b.text(x+6,547,caption,12,MUTED)
    for i,(s,t) in enumerate([('每组有效候选','4 / 6'),('可达关系','98 / 98'),('门位点对应几何开口','92 / 92'),('试摆通过','8 / 28')]):
        x = 39+i*284
        b.rect(x,590,260,82,PAPER)
        b.text(x+14,615,s,12,MUTED)
        b.text(x+14,657,t,26,TEAL if i!=3 else RED,True)
    b.text(40,727,'主要限制',14,RED,True)
    b.text(132,727,'20 项使用检查未通过，另有 72 个空间未测。几何和推导通行可行，尚不足以作为可采用的医疗平面。',13,INK)


def source(b):
    b.start('F0   /   取界','原图与独立外廓、入口和固定障碍核对',
            '按 SVG 方向显示。红线为封闭主体，紫色为标注交通核心，深色为中央扶梯与可辨柱。台阶、雨篷、坡道和室外平台不计入室内。')
    xy = b.photo((38,139,836,584),(155,425,2985,2200))
    b.polygon([xy(p) for p in b.shell.exterior.coords],None,RED,1.45)
    for key,rec in b.site['cores'].items():
        b.polygon(list(map(xy,shape(rec).exterior.coords)),VIOLET,VIOLET,.9,.28)
    for rec in b.site['structure']:
        b.polygon(list(map(xy,shape(rec).exterior.coords)),INK,TEAL,1,.5)
    for r in b.site['anchors']:
        a = xy(r['wall'])
        b.circle(a,3.2,RED)
        b.text(a[0]+6,a[1]-7,r['id'],10,RED,True)
    chart_at(b,884,170,['入口','接入','偏移 px'],[[r['id'],r['target'],str(round(r['offset_px']))] for r in b.site['anchors']],[75,88,103])
    b.note(885,564,'原点与投影均保留',[
        'E07 偏移 34 px，约 1.59 m。',
        '按门斗所在立面法向投影。',
        '未把挑檐延伸成室内空间。',
        '入口通行仅查到建筑外墙。'],263)
    b.text(40,753,'室内取界约 6296.05 ㎡   /   10 个核心 821.30 ㎡   /   额外保留障碍 43.74 ㎡   /   未识别出封闭庭院',12,INK)


def scale_page(b):
    b.start('F0   /   尺寸链','横向与纵向的尺度差约 1.54%',
            '上图为原始像素 X 方向 F、G、H、K 轴，下图为原始像素 Y 向转正的尺寸链。尺寸按 mm 读数。所有面积是图面估算。')
    b.photo((40,142,1094,146),(870,10,1500,113),False)
    b.photo((40,314,540,124),(420,320,854,438))
    b.photo((598,314,550,124),(1890,320,2480,438))
    info = read(b.root/'audit/calibration.json')
    chart_at(b,39,474,['轴段','标注 mm','像素长','mm / px','长度残差'],
             [[t['axis'],t['mm'],f"{t['px']:.2f}",f"{t['mm_px']:.3f}",f"{100*t['relative_error']:+.2f}%"]
              for t in info['observations']],[103,119,120,130,135])
    b.note(702,505,'采用 46.814 mm / px',[
        '横向均值 47.176，纵向均值 46.453，按方向等权。',
        '最大单段残差 1.43%，保留图面变形，不分别拉伸。',
        '房间目标取原多边形像素面积乘以尺度平方。',
        'area_ratio 仅用于校核相对面积。',
        '概念图和尺寸链无法消除墙厚与拍摄误差。'],442)


def full(b,k,title,desc):
    b.start('完整平面   /   '+k,title,desc)
    _,z = b.paint(k,(36,124,1118,648),details=True)
    b.scale_bar(420,199,z)
    b.text(420,238,'S 编号见第 16 页',10,MUTED)
    b.text(420,259,'图面估算',10,MUTED)


def contact_sheet(b):
    b.start('F4   /   预算与失败','十二次尝试全部保留，失败占用名额',
            '相邻两图为固定参数下的一对实验。B 固定沿翼布置，C 在两种策略间分配预算。深红标题表示未通过。浅灰为未分配区域。')
    for i,k in enumerate([f'{a}{j}' for j in range(1,7) for a in 'BC']):
        x,y = 39+i%4*281,141+i//4*209
        r = b.result[k]
        b.text(x+5,y+13,f"{k}    {'沿翼' if r['mode']=='frontage' else '转向'}    {r['n']} 个    "+('排除' if r['hard'] else '通过'),
               12,RED if r['hard'] else TEAL,True)
        b.paint(k,(x,y+21,271,176),labels=False)


def compare(b):
    b.start('F4   /   同预算对照','B5 与 C5 共用同一平面，C6 缩短了推导行程',
            '长度按米。A 保留点位，只作对照。原图试摆用假定门宽，无法与生成结果直接排名。失败方案只报告已算出的指标。')
    rows = []
    def fmt(v):
        return '—' if v is None else f'{v:.2f}'
    for k,r in b.result.items():
        ref = k=='A'
        choice = '原图' if ref else '沿翼' if r['mode']=='frontage' else '转向'
        rows.append([k,choice,r['n'],r['doors'],r['entries'],fmt(r['ratio']),f"{r['passed']} / {r['tested']}",
                     r['seats'] or '—',fmt(r['patient_m']),fmt(r['public_service_m']),
                     '参照' if ref else '排除' if r['hard'] else '入选' if k in ('B5','C5') else '可行'])
    chart_at(b,39,141,['组别','策略','空间','开口','外门','均长宽比','试摆','席位','患者推导','服务推导','结果'],
             rows,[77,81,80,87,78,119,105,86,132,130,98])
    b.note(40,664,'使用与席位优先的代价',[
        'B6 与 B5 同有 8 项通过。少 1 席，患者推导平均行程短 3.01 m。',
        'C6 比 C5 少 2 席、少 1 项通过，患者推导平均行程短 3.48 m。'],532)
    b.note(614,664,'保留非支配候选',[
        'B4、B5、B6 和 C3、C4、C5、C6 分别位于两组前沿。',
        '选择顺序是实验偏好，不能证明自主选策优于人工指定。'],526)


def details(b):
    b.start('C5   /   翼部组织','连续诊疗带按核心位置和交通接口分段',
            '局部范围分别放大。白口为 1.20 m 试验门段，端点以深色点标出。绿色短线为连续空间的核验位置，不设门。')
    b.paint('C5',(37,142,615,562),(235,520,1130,1545),labels=True,details=True)
    b.paint('C5',(689,142,460,562),(2320,510,2875,1515),labels=True,details=True)
    b.text(45,740,'左翼   /   S003 接入诊疗带，S041 连接两处候诊分支。',12,INK,True)
    b.text(689,740,'右翼   /   S048 按核心与入口切分可用墙段。',12,INK,True)

    b.start('C5   /   中央大厅','大厅沿固定核心、斜边和候药区展开',
            '固定障碍以深色绘制。核心保持标注形状。大厅接入不同方向的组团，未另增通道实例。')
    b.paint('C5',(33,140,801,614),(1050,880,2450,1990),labels=True,details=True)
    b.note(858,205,'S097   /   中央大厅',[
        '图面面积约 1237.21 ㎡。',
        '形状保留斜边和六处内部扣除。',
        '扶梯及五处柱列入不可占用范围。'],290)
    b.note(858,388,'19 个交通节点相连',[
        '含 11 个开放空间及 8 个入口或门斗。',
        '局部 11 个组团均保持内部连接。',
        '其余 9 个孤立节点未补造通行关系。'],292)
    b.note(858,575,'剩余面积需复核',[
        '约 549.52 ㎡ 未分配，',
        '最大连续余块约 103.43 ㎡。',
        '含周边缝隙，不等于可直接使用面积。'],291,RED)

    b.start('C5   /   局部放大','通行门、服务窗口与设备占位分别核验',
            '红色标外门，白色标内门，紫色标服务窗口。设备块为试摆见证，未校核门扇开启和真实机电接口。')
    b.paint('C5',(35,144,557,560),(2370,1450,2850,2110),labels=True,details=True)
    b.text(42,741,'S108 与 S110 分别保留通行和服务两种接口。',12,INK,True)
    for i,(rect,t) in enumerate([((315,675,445,790),'S002   /   脑外诊室    ·    床、桌与操作通道'),
                                 ((2412,1062,2612,1192),'S083   /   急检    ·    设备块与门前空间')]):
        y = 143+i*318
        b.paint('C5',(617,y,510,257),rect,labels=False,details=True,trial=True)
        b.text(627,y+280,t,12,INK,True)


def circulation(b):
    b.start('C5   /   候诊','四处单边试排共 87 席，62 对门间路径保持连通',
            '深绿为试排座位，金色与紫色为已验证的推导路径。座位、设备与通行按既有实验工具检查。')
    b.paint('C5',(37,144,570,481),(470,980,1135,1540),labels=False,trial=True,flows=True,details=True)
    b.paint('C5',(628,144,523,296),(1800,1540,2460,1890),labels=False,trial=True,flows=True,details=True)
    chart_at(b,641,468,['编号','区域','单边试排'],[
        ['S041','候诊厅及公共通道',43],['S022','外科候诊区',7],['S025','普外候诊区',8],['S098','后候药大厅',29]
    ],[88,241,139])
    b.note(47,680,'左侧三处共 58 席，右侧候药大厅 29 席',[
        '布椅后复核通行。无原图实际席位、门宽和需求峰值资料，不能判断容量是否充足。'],890)

    b.start('C5   /   交通','从 E07 推导 35 条公共路径',
            '金色为诊疗目标，紫色为公共服务目标。两类路径可能重合。仅使用标注的通行关系，未推定医护、洁污或室外流线。')
    b.paint('C5',(35,127,1118,636),labels=False,flows=True)
    b.note(379,188,'公共通道可到达',[
        '诊疗 29 / 31，平均 80.93 m',
        '服务 6 / 8，平均 76.41 m',
        '其余需穿越非公共空间。'],235)

    b.start('C5   /   使用限制','8 项通过，20 项失败，72 个空间没有专用检查',
            '本页按检查结果着色。绿色通过，橙色失败，灰蓝色未测。试摆失败保留原面积和功能，不以重分类消除失败。')
    b.paint('C5',(35,128,1118,636),theme=True)
    tested = read(b.root/'C5/usage.json')
    areas = [r['area_m2'] for k,r in b.info.items() if r['type']=='consultation' and tested[k]['passed'] is not None]
    b.note(380,191,f'{sum(a<14.07 for a in areas)} / {len(areas)} 间受测诊室',[
        '目标面积小于 14.07 ㎡。',
        '两间处置室也小于原试摆下限。',
        'S012 有四个门，试摆工具不支持。'],234,RED)


def failure(b):
    b.start('F4   /   硬性淘汰','几何开口齐全时，门前仍可能不通',
            'B2 和 C2 采用同一组参数。两者都形成 92 处内门，但 S108 的门前可行区断开，按硬约束淘汰。')
    for i,(k,t) in enumerate([('B2','S108 的门前点分落在不同分量。'),('C5','调整接驳宽度后，门前点落在同一分量。')]):
        x = 43+i*563
        b.paint(k,(x,145,538,421),(2360,1660,2850,2115),labels=True,details=True)
        b.text(x+11,595,k+'   /   '+t,12,INK,True)
    b.note(49,663,'B1   /   接口不足',[
        '只形成 86 处通行内门。7 条关系未得到完整几何支持，',
        '包括开口数量不足或门前受阻。'],513,RED)
    b.note(612,663,'C1   /   核心转角切出碎片',[
        'S098 构造时面积误差达到 1.639%，保留已生成的 81 个空间。',
        '所有失败都计入每组 6 次的上限。'],523,RED)


def index(b):
    b.start('C5   /   编号索引','100 个空间按原始编号列示',
            '保留原名与不连续的编号。圆点标记使用检查结果，绿为通过，红为未通过，灰为未测。面积按估算尺度换算。')
    use = read(b.root/'C5/usage.json')
    for i,(k,t) in enumerate(sorted(b.info.items())):
        x,y = 39+i//25*281,181+i%25*24
        if i%25==0:
            b.text(x+13,152,'编号          名称',11,MUTED)
            b.text(x+262,152,'㎡',11,MUTED,False,'right')
            b.line((x,161),(x+266,161))
        b.circle((x+3,y-4),3.2,{True:TEAL,False:RED,None:'#B3BCC4'}[use[k]['passed']])
        b.text(x+13,y,k,11,INK,True)
        b.text(x+62,y,t['name'],11,INK,limit=144)
        b.text(x+262,y,f"{t['area_px2']*b.unit**2:.1f}",11,MUTED,False,'right')


def draw(root):
    b = Atlas(root)
    introduction(b)
    source(b)
    scale_page(b)
    full(b,'A','原始标注    /    100 个空间和开口证据','红点为 92 个室内开口和 9 个入口标注。房间间隙来自原始标注。未按推定门宽重画原图。')
    full(b,'C5','生成方案    /    B5 与 C5 的完整平面','沿翼组织。白口为通行门，红色为外门，绿色为连续接触，紫色为服务接口。数字索引见末页。')
    full(b,'C6','转向方案    /    C6 的完整平面','药房与图下侧大厅接口变化。推导患者行程均值 77.45 m，单边试排 85 席，7 项使用检查通过。')
    contact_sheet(b)
    compare(b)
    details(b)
    circulation(b)
    failure(b)
    index(b)
    assert b.i==16
    b.save()


if __name__=='__main__':
    draw(ACCEPTANCE/sys.argv[1])
