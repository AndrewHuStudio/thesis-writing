"""Offline A3 atlas. All geometry, furniture, movement and scores come from readback files."""
from itertools import pairwise
import sys

from shapely import box, get_parts
from experiments.layout02hb_draw import Book, Drawing, frame, H, INK, TEAL, RED, MUTED, LEGEND, PAPER, WHITE
from experiments.layout02hc_atlas import chart_at, regression
from experiments.layout02he_run import ACCEPTANCE, PREVIOUS, H4, read


class Atlas(Book):
    def text(self,x,y,s,*args,**kwargs):
        if y==34 and str(s).startswith('2026.12.13'):
            s = '2026.12.14'+s[10:]
        super().text(x,y,s,*args,**kwargs)

    def page(self,tag,title,desc):
        if '实例回归' in tag:
            desc = '沿用历史合成尺度。独立数据库副本重建原分翼方案，几何、门洞及路线与历史一致。本档只验证回归，不能据此推断真实楼体容量。'
        super().page(tag,title,desc)

    def section(self,topic,title,desc):
        self.page(f'{self.i+1:02d}    /    {topic}',title,desc)

    def drawing(self,key):
        return Drawing(self,'regression/'+H4[63] if key=='A1' else 'aligned/'+key)

    def badge(self,x,y,title,value):
        self.rect(x,y,245,82,PAPER)
        self.text(x+13,y+24,title,12,MUTED)
        self.text(x+12,y+64,value,25,TEAL,True)


def opening(b):
    b.section('H4   /   63 实例','五个完整组团，从分区决策落到门洞',
              '双庭院门诊楼   ·   图示 112 px 约 10 m   ·   02H-C 历史复现   /   02H-D 指定分组   /   自主分配   ·   同一任务书、拓扑与边界')
    for j,(key,title,desc) in enumerate([('A1','A1    历史基线','左翼影像  /  原分翼规则'),
                                        ('C6','B6  =  C6    主比较','右翼影像  /  两组同一平面'),
                                        ('C3','C3    外廓绕行复核','左翼影像  /  入口随分界移动')]):
        x = 39+378*j
        b.drawing(key).paint((x,141,353,249),names=False)
        b.text(x+8,411,title,16,INK,True)
        b.text(x+8,435,desc,12,MUTED)
    for j,(t,v) in enumerate([('自主候选通过','6 / 6'),('正式直通与外门','71 + 3'),('指定路线','67 / 67'),('原检查通过  ·  另 20 项未测','43 / 43')]):
        b.badge(39+j*289,472,t,v)
    b.note(40,610,'自主选择减少了指定工作，主比较没有胜过人工分组',[
        '固定分组在第 2 次因后勤带不足停止。自主组改换影像所在侧，',
        '六次均完成落位。第 6 次两组生成相同的房间、交通与门洞。',
        '相比 A1，C6 室内患者均程少 0.71 m，医护少 4.31 m。'],526)
    b.note(614,610,'室外路径的计算会改变首选',[
        '旧算法允许穿过未分配的楼面。把整栋建筑作为障碍后，',
        'C6 的患者全程比历史增加 0.51 m，C3 则缩短 1.34 m。',
        '两套结果均保留。154 实例与未调参图纸见第 13 至 16 页。'],530)


def cuts(b):
    b.section('建筑分析','从庭院、核心与入口退台提取五条候选分界',
              '红线为 C6 分界，细线为其余选项。坐标从局部图框左缘起算，区域连续面积已扣除庭院和核心。')
    d = b.drawing('C6')
    zones = read(b.root/'C6/zones.json')
    xy,z = frame(d.bounds,(39,150,666,456))
    b.polygon(list(map(xy,d.shell.exterior.coords)),PAPER,INK,1.6)
    for g in [*get_parts(d.courts),*d.cores]:
        b.polygon(list(map(xy,g.exterior.coords)),LEGEND['核心' if g in d.cores else '庭院'],MUTED)
    for index,item in enumerate(zones['cuts']):
        x = item['x']/1000
        col = RED if index==4 else TEAL
        b.line(xy((x,-1)),xy((x,d.bounds[3]+1)),col,1.5 if index==4 else .65)
        a,c = xy((x,-2 if index%2 else -3.6))
        b.text(a,c,str(index+1),11,col,True,'center')
    for i,v in enumerate(zones['site']['wings']):
        x = v['limit']/1000
        if i:
            x = d.bounds[2]-x
        start = 0 if not i else d.bounds[2]
        b.line(xy((start,33)),xy((x,33)),INK,1)
        u,v = xy(((x+start)/2,32))
        b.text(u,v,f'净跨 {abs(start-x):.3f} m',12,INK,True,'center')
    chart_at(b,730,164,['序号','分界 m','左 ㎡','右 ㎡'],
             [[str(i+1),f"{c['x']/1000:.3f}",*[f'{v:.2f}' for v in c['continuous']]]
              for i,c in enumerate(zones['cuts'])],[70,107,122,123])
    b.note(730,420,'02H-D 的中线为 35.223 m',[
        '本轮比较核心投影、接驳台和入口两端净距。',
        'C6 按患者到访次数与支路距离选第 5 条线。',
        'C3 优先靠近室外锚点，选第 1 条线。'],412)
    b.note(40,643,'完整分配',[
        '五组有 32 种左右归属。C6 有 20 种未过截面检查，',
        '12 种进入分界比较。每个候选只构造一次整层。'],500)
    b.note(606,643,'截面约束',[
        '诊区按 50 mm 步长检查双排与设备，所得进深 24.50 m。',
        '影像以转角组合保留关联房间，单独核算末端后勤接驳。'],532)


def full(b,key,title,desc,notes):
    b.section('总平面   /   H4  63',title,desc)
    d = b.drawing(key)
    xy,z = d.paint((34,148,824,543))
    x,y = 53,704
    b.line((x,y),(x+10*z,y),INK,2)
    for i in (0,5,10):
        a = x+z*i
        b.line((a,y-5),(a,y+5),INK,1)
        b.text(a,y+21,str(i),10,INK,False,'center')
    b.text(x+10*z+17,y+20,'m',10)
    b.text(52,762,'平面摘要    '+b.v[key]['hash'][:24]+'…     /     局部坐标，按导出的开口线段绘制',11,MUTED)
    r = b.v[key]
    t = b.shell[key]
    chart_at(b,869,151,['指标','实测'],[
        ['使用通过',f"{r['passed']} / {r['tested']}"],['单边候诊',f"{r['seats']} 席"],
        ['交通面积',f"{r['traffic']:.2f} ㎡"],['最大余块',f"{r['largest_free']:.2f} ㎡"],
        ['无法容圆余块',f"{r['narrow']:.2f} ㎡"],['平均长宽比',f"{r['mean_ratio']:.3f}"],
        ['患者室内',f"{r['indoor']['patient']:.2f} m"],['医护室内',f"{r['indoor']['staff']:.2f} m"],
        ['患者全程 · 外廓',f"{t['length']['patient']:.2f} m"]],[163,120])
    b.note(870,543,'图面判读',notes,282)
    b.text(870,743,'余块用直径 1.20 m 圆检查。',10,MUTED)
    b.text(870,761,'外廓全程包含锚点至入口的绕行。',10,MUTED)


def balance(b):
    b.section('占用核算   /   C6','432 与 643 ㎡ 的净需求，落位后占用 875.75 与 985.40 ㎡',
              '候诊计入原组团净需求。主廊、工作通道、公共和后勤设施、三个入口按实际多边形与分区相交后的面积入账。')
    data = read(b.root/'aligned/C6/budget.json')['zones']
    names = [('room','组内房间'),('waiting','组内候诊'),('branch','内部支廊'),('main','主廊及接驳'),
             ('work','工作通道及接驳'),('public_service','公共服务'),('staff_service','后勤服务'),('entry','外部入口区')]
    table = [[label,*[f"{d['components_m2'][k]:.2f}" for d in data]] for k,label in names]
    for k,title in [('occupied_m2','实际占用'),('capacity_m2','连续可用'),('remaining_m2','未分配'),('largest_free_m2','最大余块')]:
        table.append([title,*[f'{d[k]:.2f}' for d in data]])
    chart_at(b,40,151,['面积分项  /  ㎡','左区','右区'],table,[213,120,120])
    d = b.drawing('C6')
    xy,z = d.paint((517,143,631,350),(23,27.6,48,44.5),names=False,focus=['opening_063'])
    for item in b.v['C6']['strips']:
        g = box(*(x/1000 for x in item['bounds']))
        b.polygon(list(map(xy,g.exterior.coords)),RED,RED,.8,.65)
    b.note(528,523,'红色为并入主廊的两条窄缝，红圈为污物间门',[
        '初版主廊与工作通道之间余下 111 和 558 mm 细条，无法独立使用。',
        '同一规则归并 5.86 ㎡，连续组从 5 恢复到 6。两侧未新增直开。',
        '其余 62 个空间和全部 74 个门洞与修整前一致。'],606)
    b.note(40,664,'初版失败仍单独保留',[
        '11 张初版均通过硬约束，但连续性低于历史，均被保护规则排除。',
        '修整不换分组、分界或序号，原图和修整后平面分别复核。'],528)
    b.note(609,664,'左右两区并不等量',[
        '右区实际占连续区域约 94.53%，最大余块仅 20.58 ㎡。',
        '左区余地较集中，但连成一块仍不能保证具备独立入口。'],542)


def closeups(b):
    b.section('设备与门前通行   /   C6','既有检查覆盖 43 个空间，另 20 个未做专用试摆',
              '浅蓝为操作区，深蓝为家具占位，绿色为座椅。红圈定位选定门洞，门间测试扣除椅位。试摆不构成设备选型或工程合规证明。')
    d = b.drawing('C6')
    d.paint((40,142,698,305),(0,20.2,27.6,31.3),trial=True,names=False,
            focus=['opening_021','opening_022','opening_018','opening_020'])
    d.paint((43,482,421,277),(4.0,26.1,12.3,31.2),trial=True,names=False,focus=['opening_018','opening_020'])
    b.note(480,535,'左下   /   处置室',[
        '操作区与床位分开。',
        '018 和 020 对应准备室与',
        '支廊开口，门段各 1.40 m。',
        '上图右端为 10 席候诊厅，',
        '021 与 022 是两处门洞。'],238)
    d.paint((767,143,377,324),(43.9,-.5,53.0,9.1),trial=True,names=False,focus=['opening_052','opening_053'])
    b.note(775,519,'右上   /   影像候诊 11 席',[
        '052 至 053 是五厅中限制最大的门对。',
        '布椅后可验证到 1.35 m，1.40 m 未通过。',
        '四个诊区各 10 席，室内门间测试均到 1.50 m。',
        '测试直径仅描述厅内两门前点之间的通行，',
        '门洞自身净宽另列于 openings.csv。'],368)


def candidates(b):
    b.section('全部尝试   /   A、B、C','自主组有六个有效候选，固定组有五个',
              '每组最多六次。表内为同一主廊收边规则处理后的结果。行程单位 m，交通面积单位 ㎡，净空为各厅布椅后门间验证直径的最小值。')
    checks = read(b.root/'readback.json')
    table = []
    for k,v in read(b.root/'aligned/evaluation.json').items():
        if v['hard']:
            table.append([k,'右','后勤带不足','停止',*['—']*6])
            continue
        side = '左' if k=='A1' or not v['partition']['assignment']['topology:imaging_branch:1'] else '右'
        seam = '历史' if k=='A1' else '%.3f'%(v['partition']['cut']['x']/1000)
        width = checks[k if k!='A1' else H4[63]]['minimum_verified_mm']
        values = [v['indoor']['patient'],v['indoor']['staff'],v['traffic'],v['length']['patient'],
                  b.shell[k]['length']['patient']]
        table.append([k,side,seam,'43 / 51',width,*[f'{x:.2f}' for x in values]])
    chart_at(b,39,139,['编号','影像','分界 m','通过 / 席','净空 mm','患者室内','医护室内','交通面积','旧全程 · 患者','外廓全程 · 患者'],
             table,[68,68,118,112,101,119,120,123,133,150])
    b.note(40,664,'B2    /    失败发生在几何构造前',[
        '不在中央接驳台布置服务房时，固定的右翼影像挤压后勤带。',
        'C2 将影像换至左翼，保留所有组员与正式关系。'],525)
    b.note(609,664,'六张自主平面主要分为两类',[
        '主要变化是影像在左或在右，诊区各翼保持两组。',
        'B1 与 C1、B5 与 C5、B6 与 C6 的几何分别完全相同。'],530)


def routes(b):
    b.section('室内交通   /   C6','四类室内均程均缩短，洁污仍共用工作通道',
              '按路线记录绘制，金色为患者，蓝色为医护，紫色为洁物和污物。共线按同类线段合并后的交集长度计算，交点数不代表人流冲突次数。')
    b.drawing('C6').paint((35,153,737,484),paths=True,names=False)
    data = [b.v[k] for k in ('A1','C6','C3')]
    chart_at(b,793,165,['室内均程 m','A1','C6','C3'],[[label,*[f"{v['indoor'][k]:.2f}" for v in data]]
          for k,label in [('patient','患者'),('staff','医护'),('clean_supply','洁物'),('soiled_material','污物')]],
          [122,78,78,78])
    chart_at(b,793,374,['共线 m','A1','C6','C3'],[[label,*[f"{v['contacts'][k]['shared_m']:.2f}" for v in data]]
          for k,label in [('clean_supply+soiled_material','洁污'),('patient+staff','患医'),
                          ('clean_supply+staff','洁物与医护'),('soiled_material+staff','污物与医护')]],
          [122,78,78,78])
    b.note(40,682,'交通骨架',[
        '七个通道的门前点均落在可连通净域内。功能组连续性为 6 / 8。',
        'C6 污物室靠近服务入口，室内均程减幅最大，约 15.41 m。'],525)
    b.note(610,682,'仍需处理的交叉',[
        '患者与医护仍有 22 个点接触，洁物与医护共线略增。',
        '患者与洁物、患者与污物的中心线均未检出交点或共线。'],532)


def approaches(b):
    b.section('室外接驳敏感性','把整栋建筑作为障碍后，C3 取代 C6',
              '两图共用场地坐标。实线为患者从西侧指定锚点到外门的绕行。新口径只替换室外段，不重排房间或重新生成候选。')
    for j,key in enumerate(['C6','C3']):
        d = b.drawing(key)
        x = 39+j*565
        xy,z = d.paint((x,151,546,327),(-14,-3,75,47),names=False)
        path = d.review['shell_approaches']['topology:public_entry:1']
        for a,c in pairwise(path['path']):
            b.line(xy(d.convert(a)),xy(d.convert(c)),RED,2)
        u,v = xy(d.convert(path['path'][0]))
        b.rect(u-4,v-4,8,8,RED)
        b.text(x+12,498,f"{key}    /    室外 {path['length']:.2f} m   +   室内 {b.v[key]['indoor']['patient']:.2f} m",14,INK,True)
    table = []
    for name in ['A1','B6','C6','B3','C3']:
        r = b.v[name]
        table.append([name,*[f'{x:.3f}' for x in [r['length']['patient'],b.shell[name]['length']['patient'],
                      r['through']['patient'],r['indoor']['staff']]]])
    chart_at(b,39,545,['平面','历史全程','外廓全程','患者门到门','医护室内'],table,[77,135,135,143,138])
    b.note(707,574,'解读限制',[
        '前两列为患者全程，单位 m。旧算法将部分未分配',
        '楼面视作室外。C6 的旧全程少算约 9.30 m。',
        '按外廓复核，C3 比 B3 的患者全程短 1.28 m，',
        '但医护室内均程长 0.28 m。两者不能简单排优劣。',
        '室外可见路径尚未模拟路缘、坡度或人群。'],434)


def seating(b):
    b.section('H5   /   评价补充','旧口径患者全程少 4.07 m，扣椅后座前换算仅少 0.42 m',
              '复用 02H-D 共 42 条路线。绿色为补充多排席，蓝线为主候诊席前至 020 号门的路径样本。未移动任何房间或门洞。')
    h = read(b.root/'H5/summary.json')
    for j,k in enumerate(h):
        d = Drawing(b,str(PREVIOUS/'final'/k))
        g = d.rooms['brief:wait:1']
        a,c,u,v = g.bounds
        x = 39+562*j
        xy,z = d.paint((x,142,542,340),(a-1,c-1,u+1,v+1),names=False,focus=['opening_020'])
        for record in read(b.root/f'H5/{k}-seats.json'):
            if record['door']!='opening_020':
                continue
            b.polygon([xy(d.convert(pt)) for pt in box(*record['bounds']).exterior.coords],TEAL,WHITE)
            if record['seat_index']%5==1:
                for p,q in pairwise(record['path']):
                    b.line(xy(d.convert(p)),xy(d.convert(q)),'#2558A4',1.25)
        b.text(x+15,506,f"{k}    /    主厅座前至 020 均程 {h[k]['doors']['brief:wait:1']['opening_020']['mean']:.2f} m",14,INK,True)
    table = []
    for k,row in h.items():
        v = row['means']['patient']
        table.append([k,*[f"{q:.3f}" for q in [v['length'],v['outdoor'],v['caps'],v['through'],row['empty'],row['chair_aware']]]])
    chart_at(b,39,546,['方案','原全程 m','室外段','房内端段','门到门','空厅换算全程','扣椅换算全程'],table,[133,146,141,144,145,199,201])
    b.note(40,692,'座前换算仅替换以候诊为起点或终点的患者端段',[
        '两案分别核验 72 和 78 条座前路径。房内端段缩短约 3.86 m，门到门仅缩短 0.21 m。仍沿用原使用检查，两间处置室原失败保留。'],1098)


def transfer(b):
    b.section('独立轮廓   /   丹阳市中医院门诊医技楼','两庭院位于同侧，当前双翼构造器停止在预检',
              '原图 71   ·   红色描线标示本轮取界，绿色为两处内庭，紫色为保留核心。取一层封闭楼体，不计外部平台。图面标注沿用原资料。')
    result = read(b.root/'transfer71.json')
    q = result['observation']
    z = .59
    b.c.drawImage(q['image'],24,H-145-1039*z,1360*z,1039*z)
    for paths,c in [([q['shell']],RED),(q['cores'].values(),'#714BB3'),(q['courts'].values(),TEAL)]:
        for ring in paths:
            b.polygon([(24+x*z,145+y*z) for x,y in ring],None if c==RED else c,c,1.2,.32)
    table = [[r['scale_px'],f"{r['minimum_span_m']:.3f}",f"{r['available_m2']:.1f}"] for r in result['checks']]
    chart_at(b,835,174,['10 m 对应 px','短跨 m','可用 ㎡'],table,[112,98,105])
    b.note(835,357,'63 实例',[
        '图示 10 m 约 117 px，短跨 51.37 m，',
        '略大于冻结场地的 51 m。偏差 1 px',
        '即可改变判断。不能据此断言无解。',
        '同侧庭院始终超出当前构造条件。'],315)
    b.note(835,547,'154 实例',[
        '单层净需求 4010 ㎡，按 99% 仍需',
        '3969.90 ㎡。三档可用楼面均不足。',
        '不调比例，不拆任务，不追加搜索。',
        '本图只完成迁移预检，未生成新平面。'],315)


def large(b):
    b.section('H4   /   154 实例自主验证','十个组团完成分配，室内行程没有改善',
              '沿用历史合成尺度、双庭院几何生成器和四个尺寸参数。CP-SAT 匹配两翼上部、下部与转向位置，入口随分界移至 60.940 m。')
    Drawing(b,'large').paint((38,133,1115,513))
    b.note(39,675,'一次构造，全部硬约束通过',[
        '171 条直通、9 条禁开、3 个入口、202 条路线。',
        '104 项使用通过，50 项未检。单边 120 席。'],520)
    b.note(606,675,'与下一页的历史平面对照',[
        '患者室内 69.48 → 69.78 m，医护 148.96 → 149.04 m。',
        '交通 1358.27 ㎡，席位与通行保持。保留历史方案。'],531)


def run(root):
    b = Atlas(root,'02H-E','多组团自主分区与建筑几何协同生成')
    b.shell = read(root/'shell/evaluation.json')
    opening(b)
    cuts(b)
    full(b,'A1','A1   /   复现原分翼，左侧布置影像','02H-C 原平面，房间、门洞和路线与历史记录逐项一致。',[
        '左侧影像沿庭院转折，两翼各两诊区。',
        '患者与工作入口分设在中部两端。',
        '历史样本作为所有候选的保护基准。',
        '未复核设备的房间不计通过。'])
    full(b,'C6','B6 与 C6   /   两组均选中右侧影像','固定与自主的完整平面 SHA-256 相同，共用本页。分界 39.418 m，五组的归属与 02H-D 建议一致。',[
        '程序选定左侧诊区 02、01，',
        '右侧诊区 04、03 及转角影像。',
        '污物暂存移至中央工作接驳处。',
        '患者外门随分界右移。'])
    full(b,'B3','B3   /   固定分配下，入口移向西侧','以完整建筑外廓约束室外绕行后，B 组选出第 3 次结果。与下一页共用同一组参数。',[
        '影像仍在右侧。分界 31.207 m。',
        '患者到右侧组团的室内路段增加。',
        '相比 A1，患者室内多 0.55 m，',
        '全程仅少 0.06 m。'])
    full(b,'C3','C3   /   同一入口，影像换到左侧','分界与 B3 同为 31.207 m，影像和相邻后勤房间随自主分配换侧。',[
        '左三组、右两组，保留五个候诊厅。',
        '与 B3 比，患者室内少 1.28 m。',
        '相对历史，交通面积少 13.01 ㎡。',
        '这是外廓复核首选，主比较仍为 C6。'])
    for fn in (balance,closeups,candidates,routes,approaches,seating,transfer):
        fn(b)
    b.root = root/'regression'
    regression(b,23)
    b.root = root
    large(b)
    b.root = root/'regression'
    regression(b,154)
    assert b.i==16
    b.save()


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1])
