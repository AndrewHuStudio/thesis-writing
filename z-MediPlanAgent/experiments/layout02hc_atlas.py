"""A3 vector atlas. All walls, routes, fixtures and door cuts come from verified exports."""
import sys
from shapely import box, Polygon, get_parts, union_all
from shapely.geometry import shape

from experiments.layout02hb_atlas import chart
from experiments.layout02hb_draw import Book, Drawing, frame, TEAL, INK, RED, PAPER, MUTED, WHITE, LEGEND
from experiments.layout02hc_run import ACCEPTANCE, B, FINAL, H4, read

OLD = 'H5-before'
PAIR = 'H1-pair'


def label(b,x,y,title,desc,w):
    b.rect(x,y,w,49,PAPER)
    b.text(x+11,y+20,title,13,TEAL,True,limit=w-22)
    b.text(x+11,y+39,desc,11,INK,limit=w-22)


def witness(b, name):
    d = Drawing(b,name)
    table = read(b.root/name/'supplement.json')['rows']
    for key,rec in table.items():
        d.review['waiting'][key]['extra'] = rec['selected']
    return d


def bar(b,x,y,scale,d=5):
    b.line((x,y),(x+scale*d,y),INK,1.3)
    for k in [0,d]:
        b.line((x+k*scale,y-4),(x+k*scale,y+4),INK,1.2)
    b.text(x+scale*d+7,y+4,f'{d} m',10,INK)


def overview(b):
    b.page('01    /    研究结论','中庭旁的采样室不再挤占通道',
           'Layout 复杂建筑边界适应与空间使用质量深化    ·    5 张原图    /    4 份冻结任务    /    13 份平面复核    /    离线研究')
    b.text(40,175,'H5   同一中庭、同一份 17 空间任务',17,TEAL,True)
    for j,(n,t) in enumerate([('9 / 12   →   10 / 12','两间采样室均可试摆。两间处置室保留原失败。'),
                              ('18   →   23 席','单边试排。原多排试验从 25 席增至 29 席。'),
                              ('99.42   →   96.20 ㎡','交通面积下降，但患者平均行程增加 2.55 m。')]):
        y=205+107*j
        b.line((40,y),(454,y))
        b.text(40,y+47,n,27,INK,True)
        b.text(40,y+75,t,13,MUTED)
    b.note(40,561,'H1   两个诊区放进斜边轮廓',['23 个实例全部落位。两处外门顺斜墙开设。','15 项使用检查、21 条指定路线通过。'])
    b.note(40,659,'H2、H3   先解决尺度和场地配对',['六组外沿均过宽。H4 三档复算与旧版一致。','截图取界和设备试摆均需结合实际工程资料复核。'],415)
    witness(b,FINAL).paint((471,125,680,610),trial='extra',names=False)
    b.text(810,760,'H5    /    补充排椅 33 席，红点为逐席起身测试点。处置室见第 4 页。',12,TEAL,True,'center')


def compare(b):
    b.page('02    /    H5   同尺度对照','两间采样室分占两端，卫生间移到中庭左下角',
           '同一外沿、中庭和四处保留核心。所有 14 间有面积目标的房间均在 ±1% 内。图面方向与原始截图一致。')
    for i,(name,title,desc) in enumerate([(OLD,'02H-B    /    一间采样室贴外墙纵向布置','检查候诊从采样室侧面绕行。东翼最窄处 1.219 m。'),
        (FINAL,'02H-C    /    两间采样室向同一厅开门','东翼不再需要绕过采样室。去卫生间的路线缩短 13.97 m。')]):
        x = 38+i*565
        d = Drawing(b,name)
        _,s = d.paint((x,128,545,551))
        label(b,x,698,title,desc,545)
        bar(b,x+10,767,s)
    b.line((593,141),(593,680))


def neck(b):
    b.page('03    /    H5   采样与门前通行','只给采样室加宽 60 mm，会切断去另一间采样室的路线',
           '红圈对应三处检查候诊门。图中墙线按实际开口断开。测试圆仅量测门内空间，不能把直径读成开口宽度。')
    for j,(name,title,t) in enumerate([(OLD,'原方案    /    3.959 − 2.740 = 1.219 m','能通过 1.20 m 圆，余量仅 19 mm。'),
        ('H5-blocked','拒绝    /    3.959 − 2.800 = 1.159 m','门洞仍完整。去采样室 2 的指定路线阻断。'),
        (FINAL,'采用    /    两端共用检查候诊','两室短边 2.885、3.959 m。原瓶颈消失。')]):
        d=Drawing(b,name)
        x=38+j*377
        bounds=(14,4,22.6,24.3)
        d.paint((x,131,358,485),bounds,trial=True,names=False,
                focus=['opening_002','opening_003','opening_004'])
        label(b,x,626,title,t,358)
    b.note(40,711,'三对门在布椅后都通过了 1.275 m 的门内圆测试',
           ['上轮检查候诊在 1.225 m 档已受阻。本轮 1.300 m 档仍有一对门受阻。实际门段仍为 1.20 m，未核实构造净宽。'],1085)


def devices(b):
    b.page('04    /    H5   20 ㎡ 处置室','对齐双门后能放下参考设备，原试摆仍有两项失败',
           '原判据要求相邻双门、6.15 × 3.50 m 的矩形。两室任务面积上限 20.20 ㎡。以下仅为单床静态试摆，未计入 10/12。')
    d = Drawing(b,FINAL)
    data = read(b.root/FINAL/'supplement.json')['beds']
    for j,(k,record) in enumerate(data.items()):
        g = d.rooms[k]
        x=40+j*554
        r=g.buffer(.32).bounds
        xy,z=d.paint((x,142,530,390),r,names=False)
        for kind,mapping in [('zones',{'left':'床侧','right':'床侧','operator':'操作','lane':'双门间通行'}),
                             ('items',{'bed':'推床','basin':'盆','worktop':'台面','trolley':'车'})]:
            for key,caption in mapping.items():
                item=box(*record[kind][key])
                fill=('#D3E9DF' if key!='lane' else '#FFF3D3') if kind=='zones' else '#42788D'
                b.polygon([xy(q) for q in item.exterior.coords],fill,TEAL,.55)
                u,v=xy(item.centroid.coords[0])
                b.text(u,v+4,caption,11,INK if kind=='zones' else WHITE,True,'center')
        for seg in record['doors']:
            p,q=map(xy,seg)
            b.line(p,q,WHITE,3.2)
            for u,v in [p,q]:
                b.line((u-4,v),(u+4,v),INK,1.2)
        a,c,u,v=g.bounds
        label(b,x,550,f'处置室 {j+1}    /    {u-a:.3f} × {v-c:.3f} m',
              ['015、016 号门对齐。患者侧连续共墙仅 1.317 m。','017、018 号门对齐。操作台转到侧墙。'][j],530)
    b.note(40,640,'实际平面与参考图的差别',['两处均保留相对双门，门段 1.20 m。参考图示 1.40 m 开口。','未验证门扇、推床转弯、多人操作、隐私或本项目实际采购型号。'],525)
    b.note(593,640,'补充假设',['推床 2.108 × 0.902 m，床侧各留 1.20 m。台前留 0.85 m。','床尾与通行带分时共用。洗手盆、换药车尺寸按本次假设。'],528)
    b.text(40,756,'参照    /    iHFG TRMT-18-I，第 1 页    ·    Hill-Rom Procedural Stretcher，171254-EN-r6    ·    原始链接及具体假设见报告第 2 节。',11,MUTED)


def seats(b):
    b.page('05    /    H5   候诊与门洞','按墙段起排，检查候诊从 2 席增至 6 席',
           '本页两处合计 33 席。只沿用原多排算法时为 29 席。单边、原多排和补充结果分别统计。')
    d=witness(b,FINAL)
    d.paint((39,136,690,410),(6,17.6,19.4,24.4),trial='extra',names=False)
    d.paint((742,136,405,410),(16.2,9.9,22.5,16.6),trial='extra',names=False)
    label(b,40,560,'公共候诊    /    58 ㎡，27 席','卫生间南侧留出连续通行带，门前不放座椅。下侧座带沿外墙展开。',680)
    label(b,746,560,'检查候诊    /    26 ㎡，6 席','从实际折点起排，座位前的红点与三处门内点同片可达。',406)
    chart(b,['方法','原公共','原检查','原合计','新公共','新检查','新合计','布椅后门对'],[
        ['单边','15','3','18','20','3','23','全部通过'],['原多排','20','5','25','27','2','29','全部通过'],
        ['原多排与各墙段分别试排后择优','20','5','25','27','6','33','全部通过']],
        [273,100,100,100,100,100,100,137],628,32)


def flows(b):
    b.page('06    /    H5   交通代价','护士到三间诊室平均缩短 2.00 m，到两间处置室却更远',
           '金色为患者，蓝绿色为医护，紫色为洁物。只画已通过穿行检查的交通段，表中均程包含合成室外段，护士站起点的路线均在室内。')
    Drawing(b,FINAL).paint((38,128,586,630),paths=True,focus=['opening_012'])
    chart_at(b,649,170,['指标','02H-B','02H-C'],[
        ['到达区面积','18.74','19.17'],['患者通道面积','40.33','35.12'],['工作通道面积','40.35','41.91'],
        ['患者均程','20.90','23.45'],['医护均程','18.70','19.19'],['洁物均程','14.92','15.48'],
        ['护士站至诊室均程','17.33','15.33'],['护士站至处置室均程','11.89','15.23']],
        [226,132,132])
    b.note(649,521,'012 号门转向工作通道东侧',['在同一新分割内，单移护士站门，至诊室均程少 2.05 m，','至处置室均程多 2.29 m。图中红圈标出新位置。','互换护士站和洁物间会缩短处置室 1 的共墙，未采用。'],493)
    b.note(649,657,'面积用 ㎡，行程用 m',['未分配面积 33.43 → 36.64 ㎡，连续组仍为 4/6。','不增加房间任务面积，也不把剩余边角计入候诊。'],491)


def chart_at(b,x,y,head,rows,widths):
    for j,values in enumerate([head,*rows]):
        a=x
        b.rect(a,y+34*j,sum(widths),34,INK if not j else PAPER if j%2 else WHITE)
        for t,w in zip(values,widths):
            b.text(a+9,y+22+34*j,t,12,WHITE if not j else INK,not j,limit=w-16)
            a+=w

def overlay(b,key,rect):
    folder=B/f'transfer-{key}-23'
    m=read(folder/'mask.json')
    g=shape(m['shell'])
    rooms=[Polygon(v) for v in read(folder/'near.json')['rooms'].values()]
    all_rooms=union_all(rooms)
    xy,_=frame(union_all([g,all_rooms]).bounds,rect)
    def paint(p,fill,stroke=INK,lw=.7,opacity=1):
        b.polygon(list(map(xy,p.exterior.coords)),fill,stroke,lw,opacity)
    paint(g,PAPER,INK,1.3)
    for item in get_parts(shape(m['court'])):
        paint(item,LEGEND['庭院'],TEAL)
    for item in m['cores']:
        paint(shape(item),LEGEND['核心'])
    for item in rooms:
        paint(item,None,'#637F93',.48)
    for item in get_parts(all_rooms-shape(m['floor'])):
        if item.geom_type=='Polygon':
            paint(item,RED,RED,.5,.36)
            for hole in item.interiors:
                paint(Polygon(hole),WHITE,None)
    paint(g,None,INK,1.45)


def source(b):
    b.page('07    /    H1   边界与场地','旋转整栋建筑，保留三处核心和完整斜边',
           '左图按着色空间取界，红线为外沿，紫色为核心，橙色为未确认区。右图是原场地坐标，线段连接接驳点与斜墙外门。')
    b.source('H1',(36,136,552,403),True)
    mask=read(b.root/PAIR/'mask.json')
    inp=read(b.root/'inputs23.json')
    a=inp['site']
    xy,z=frame((0,0,48,34),(605,145,549,388))
    b.polygon([xy(q) for q in a['boundary']['polygon']['exterior']],PAPER,MUTED)
    b.polygon([xy(q) for q in a['buildable_areas'][0]['polygon']['exterior']],WHITE,INK)
    def site(p):
        x,y=p
        u,v=mask['to_site_mm'][4:]
        return xy(((u-y)/1000,(v+x)/1000))
    b.polygon(list(map(site,shape(mask['shell']).exterior.coords)),LEGEND['诊疗'],TEAL,1.5)
    for r in mask['cores']:
        b.polygon(list(map(site,shape(r).exterior.coords)),LEGEND['核心'],INK)
    for k,r in read(b.root/PAIR/'review.json')['shell_approaches'].items():
        pts=list(map(xy,r['path']))
        for p,q in zip(pts,pts[1:]):
            b.line(p,q,RED,1.75)
        for u,v in (pts[0],pts[-1]):
            b.rect(u-3,v-3,6,6,RED)
        b.text(pts[0][0],pts[0][1]-11,'患者' if 'public' in k else '医护',11,RED,True,'center')
    label(b,40,548,'原图    /    无可靠比例尺，按目标总量等比换算','中央浅蓝区暂未确认为天井。若全部留空，现方案约 19.95 ㎡ 将与其重叠。',538)
    label(b,610,548,'可建域    /    外沿至场地可建边线最小约 57 mm','整栋外沿向外扩 50 mm 仍在可建域内，60 mm 已越界。',543)
    b.note(40,655,'原位移入未成功',['02H-B 的 648 次移入中，最小侵入仍为 61.50 ㎡。','本轮转动外沿及全部核心，保持输入坐标之间的相对关系。'],535)
    b.note(610,655,'接驳仍需核实',['以整栋外环为障碍，患者和医护的室外点路径约为 37.34 和 21.74 m。','室外点路径允许贴边。道路、入口朝向和室外通行宽度均未核实。'],540)


def full(b):
    b.page('08    /    H1   23 个实例','规则诊区与斜墙入口共同组成完整平面',
           '图面转回原图方向。两条科内走廊连接候诊与工作侧。两处外门、25 道内门和 35 对指定目标均已核实。')
    d=Drawing(b,PAIR)
    _,z=d.paint((42,128,660,627))
    bar(b,53,757,z)
    chart_at(b,731,170,['审查项','结果'],[
        ['实例数 / 面积达标','23 个 / 17 项全达标'],
        ['指定路线','21 / 21'],['使用检查','15 / 15，另 8 项未测'],
        ['内科 / 外科候诊','10 / 9 席'],['交通 / 占用','102.74 / 477.40 ㎡'],
        ['可放置域 / 未分配','650.37 / 172.97 ㎡'],['连续组','4 / 5']], [199,218])
    b.note(732,494,'组团分割',['根据核心两侧的可用跨度布置两个诊区，','每组保留准备室与处置室的直接联系。','诊室和处置室仍为矩形，入口门厅吸收斜边。'],416)
    b.note(732,628,'未分配空间',['三片分别约 71.65、61.13、40.20 ㎡。','其中一片在核心之间，另有边角与入口余地。','未验证这些区域能否独立使用。'],416)


def portals(b):
    b.page('09    /    H1   斜墙门洞','从整段共线条件反求门位，门厅内侧仍按直墙接入',
           '红圈标示斜墙外门。按整数毫米检验门段全长，复核门厅内接近点和至场地接驳点的室外路径。')
    d=Drawing(b,PAIR)
    for j,(bounds,door,head,txt) in enumerate([
        ((18,11.4,27,19.0),'opening_026','026    /    患者主入口，门段 1.277 m','斜墙外门进入梯形门厅，左侧直墙开口接入门诊主街。'),
        ((-.75,.1,7.9,7.4),'opening_027','027    /    医护入口，门段 1.540 m','外门位于图面左上方的短斜墙，内门转入工作通道。')]):
        x=40+j*558
        d.paint((x,151,533,376),bounds,names=False,focus=[door])
        label(b,x,551,head,txt,533)
    b.note(40,655,'如何处理斜边端部',['在外墙上枚举共线的毫米格点，保留两端墙垛。两处外门都落在斜边上。','若主入口或医护入口无法形成可靠接驳，即使房间都放下也不会入选。'],535)
    b.note(602,655,'开口的证据范围',['将 027 号门的一个端点横移 1 mm，独立几何复核与原审查均拒绝。','门段长度并未扣除门框，开门方式、门扇扫掠与室外平台有待验证。'],530)


def clinics(b):
    b.page('10    /    H1   设备与交通','两处诊区保留矩形房间，科内双排共用候诊与工作端',
           '左图为单边排椅、使用分区与设备占位。右图只绘交通空间中的已检查路线。黄线为患者，蓝绿色线为医护。')
    d=Drawing(b,PAIR)
    for j in (0,1):
        x=39+562*j
        d.paint((x,131,544,518),trial=not j,names=False,paths=bool(j))
    label(b,39,676,'15 项试摆通过    /    19 席','两处候诊布椅后仍能通行。入口、更衣、挂号和四条交通无专用试摆。',540)
    label(b,601,676,'患者与医护的室内平均行程    /    21.35、26.02 m','审查线共线约 15.71 m。临床分流、会车、峰值和开门冲突未核实。',550)
    b.text(39,756,'本图的处置室各 26 ㎡，采用相邻双门试摆。与 H5 的 20 ㎡ 相对双门试验分开计分。',11,MUTED)


def diagnose(b,key):
    h2=key=='H2'
    tag='11    /    H2   四庭院' if h2 else '12    /    H3   放射多翼'
    head='横向公共带连接四翼，庭院包络仍需核准' if h2 else '中心花园与多翼轮廓限制了整组移入'
    b.page(tag,head,'左图叠加上轮取界。右图为 23 实例侵入最少的失败候选，红色表示侵入。两图均未确认实际对外入口。')
    b.source(key,(37,142,550,386),True)
    overlay(b,key,(602,142,550,386))
    data=read(b.root/'diagnosis.json')[key]
    v=data['cases']['23']
    a,c,d=v['exclusive_intrusion']
    label(b,39,536,f"原图    /    外沿采样点中 {data['outer']['linf_2px']:.1%} 在 2 像素内邻近深色线",
        '红线为外沿，绿色为庭院，紫色为核心，橙色为待核区域。接近深色线不能证明墙位。',543)
    label(b,603,536,f"拒绝    /    外越 {a:.2f}、占庭 {c:.2f}、压核心 {d:.2f} ㎡",
        f"侵入合计 {sum((a,c,d)):.2f} ㎡。本候选两道外门均未完整落在外墙上。",548)
    notes = (['四个内庭以矩形包络保护。上方两翼与下方两翼错开。','横轴两端只能作为待核入口。原图没有可确认的比例尺。'],
             ['即使不计庭院和核心，仍有 164.71 ㎡ 落在外墙之外。','应先核定比例和用地，再比较分翼回接与沿庭院折转。']) if h2 else (
             ['中心花园保留，左侧绿化按凹口处理。比例条单位未核实。','右下附体未并入外沿，第三处核心标注也在外沿之外。'],
             ['小档旧分项有 1.44 ㎡ 同时计入越界和核心。此处只计一次。','若按高度等比缩小，大档可用面积上限低于房间净面积下限。'])
    for i,(title,lines) in enumerate(zip(['取界风险','失败归因'],notes)):
        b.note(40+i*562,644,title,lines,530)


def matrix(b):
    b.page('13    /    形态诊断','面积能覆盖房间目标，轮廓仍可能超出场地',
           '用凸包最小支撑宽度排除不可能的场地配对。面积用 ㎡，宽度和高度用 m。最小侵入沿用 02H-B 的有限枚举。')
    rows=[]
    for key,d in read(b.root/'diagnosis.json').items():
        for n,c in d['cases'].items():
            rows.append([key,n,f"{c['targets']:.0f}",f"{c['net']:.2f}",f"{c['ratio']:.1%}",
                 f"{c['span']:.2f}",f"{c['height']:.0f}",f"{c['summary']['outside_floor_m2']:.2f}",
                 '宽度排除' if c['span']>c['height'] else '本轮已生成'])
    chart(b,['形态','实例','房间目标','可放置域','目标占比','最小宽度','场地高度','旧最小侵入','本轮判断'],
          rows,[88,91,125,125,120,130,120,155,156],158,38)
    b.note(40,593,'容量与形状应分开评价',['H2、H3 的六组均无法按现比例完整落入合成可建域。','H3 大档即使只按高度缩小，约 3853.28 ㎡ 的上限仍低于 3969.90 ㎡。','后一个数值按 4010 ㎡ 房间净目标的 99% 计算，尚不含交通。'],540)
    b.note(607,593,'没有增加旧搜索次数',['上轮每幅图共 2052 个组合。已遍历有限组合，未记录超时。','未进入完整使用审查，无法断言专业关系冲突。','真实尺度和场地改变后，仍需另行验证候选组织。'],540)


def regression(b,n):
    name = H4[n]
    r = b.v[name]
    title = {23:'移门后 30 席与全部门对通行同时保留',63:'四个诊区和影像组沿双庭院展开',154:'十个组团保留中央工作入口'}[n]
    b.page(f'{14+list(H4).index(n)}    /    H4   {n} 实例回归',title,
           '从独立数据库副本重建原分翼方案。最终几何与路线内容均与 02H-B 完全一致。未重新设计分翼，也未进行正式联调。')
    d = Drawing(b,name)
    if n==154:
        d.paint((36,137,1115,535))
        label(b,39,697,'171 条直通，9 条禁止直开，3 处外门    /    202 条指定路线，104 项使用检查，120 席',
              '交通 1358.27 ㎡，未分配 1393.70 ㎡。另有 50 个空间无专用试摆。医护室内平均 148.96 m，洁污共用工作通道的问题仍在。',1112)
        return
    d.paint((39,130,755,613),focus=['opening_008'] if n==23 else [])
    chart_at(b,808,174,['审查项','复算结果'],[
        ['直通 / 禁止直开',f"{r['access']} / {r['separate']}"],['路线通过',str(r['routes'])],
        ['使用通过',f"{r['passed']} / {r['tested']}"],['无专用试摆',str(n-r['tested'])],['候诊席位',str(r['seats'])],
        ['交通面积',f"{r['traffic']:.2f} ㎡"],['未分配',f"{r['residual']:.2f} ㎡"],
        ['患者室内均程',f"{r['indoor']['patient']:.2f} m"],['医护室内均程',f"{r['indoor']['staff']:.2f} m"]],[179,159])
    lines = ['红圈为 008 号门，原门位布椅后受阻。','复算仍选择同一新门位，未改变房间。','原方案保留在 H4-23-1。'] if n==23 else [
        '仅此档采用图示 112 px 约 10 m。','影像扫描与部分准备空间仍缺设备试摆。','长距离服务路线有待调整。']
    b.note(810,592,'复核边界',lines,336)


def book(root):
    b = Book(root,'02H-C','复杂建筑边界适应与空间使用质量深化')
    for page in [overview,compare,neck,devices,seats,flows,source,full,portals,clinics]:
        page(b)
    for key in ['H2','H3']:
        diagnose(b,key)
    matrix(b)
    for n in H4:
        regression(b,n)
    b.save()


if __name__=='__main__':
    book(ACCEPTANCE/sys.argv[1])
