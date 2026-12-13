"""Generate the vector experiment book from the verified evidence directory."""
import sys
from shapely import Polygon, union_all, get_parts
from shapely.geometry import shape
from experiments.layout02hb_run import BASE, ACCEPTANCE, read
from experiments.layout02hb_draw import (Book,Drawing,frame,ENTRY,SMALL,MID,LARGE,INK,RED,
                                         LEGEND,MUTED,TEAL,WHITE,PAPER,RULE)


def chart(b,headers,rows,widths,y,dy=36):
    for j,line in enumerate([headers,*rows]):
        x=39
        b.rect(x,y+j*dy,sum(widths),dy,INK if not j else PAPER if j%2 else WHITE)
        for i,(s,w) in enumerate(zip(line,widths)):
            b.text(x+10,y+(j+.64)*dy,s,11.5,WHITE if not j else TEAL if not i else INK,
                   not i or not j,limit=w-19)
            x+=w


def start(b):
    b.page('01    研究结论','真实建筑轮廓下的门诊平面','五张建筑截图   /   四份冻结任务书   /   固定边界、组团、交通与使用条件的联合试验')
    b.text(41,194,'中庭旁的通道限制了采样室的宽度。',20,TEAL,True,limit=425)
    for j,(num,title) in enumerate([('9 / 12','原有使用检查加定门位转向复测，增加 1 间'),
                                    ('18 席','公共候诊 15 席，检查候诊由 2 席增至 3 席'),
                                    ('99.42 ㎡','交通面积减少 15.63 ㎡，21 条指定路线仍可通行')]):
        y=232+j*109
        b.line((40,y),(453,y))
        b.text(40,y+49,num,30,INK,True)
        b.text(41,y+79,title,13,MUTED,limit=410)
    b.note(40,596,'证据范围',['右图为 H5 同边界改进方案。两间处置室与一间采样室仍未通过。',
        '另在 H4 完成 23、63、154 空间的分档试验，只有中档采用图示比例。',
        'H1 至 H3 均保留排布失败记录。未验证真实净楼板、规范或临床运营。'],421)
    Drawing(b,ENTRY).paint((470,127,680,630))
    b.text(820,770,'H5    /    17 个空间    ·    22 道内门    ·    1 道外门',11,TEAL,True,'center')
    b.page('01    可比性','同一栋建筑内比较改动，跨尺度只比较适用范围','使用列沿用原试摆和固定门位转向复核。入口、通道等没有专用试摆的空间不计入分母。')
    rows=[]
    for key,label in [('A','A  矩形对照'),('C','C  上轮中庭'),(ENTRY,'H5  本轮中庭'),(SMALL,'H4  小型'),(MID,'H4  中型'),(LARGE,'H4  大型')]:
        r=b.v[key]
        rows.append([label,r['n'],f"{r['access']} / {r['separate']}",r['routes'],f"{r['passed']} / {r['tested']}",
                     r['n']-r['tested'],r['seats'],f"{r['traffic']:.2f}",f"{r['gross']:.2f}"])
    chart(b,['分支','空间','直通 / 禁开','路线','使用通过','未试摆','席位','交通 ㎡','估算总量 ㎡'],rows,
          [191,85,135,96,124,104,95,131,145],154,47)
    b.note(40,530,'基准与边界',['A 在合成矩形内生成，叠回 H5 会占庭。','C 和本轮 H5 使用同一份边界文件，','同一任务书、同一套 22 条直通与 9 条分隔。'])
    b.note(421,530,'估算与试排',['估算总量按占用面积除以 0.90 计算。','所有门洞均按真实共墙线段留白，外门贴外沿。','未建模门框、扇叶、安装后净宽和墙体。'])
    b.note(801,530,'评价限制',['席位是单边试排，未核实峰值人流。','H4 分档使用不同的正式离线测试任务。','不同尺度的席位总数不作优劣排名。'])
    b.rect(40,675,1110,70,PAPER)
    b.text(59,702,'读图方法',12,TEAL,True)
    b.text(59,728,'截图向上方向全册一致。红三角指向外门，墙线上的白色断口和两侧短线对应导出的开口端点。灰白余地未分配给房间。',12)


def conflict(b,key,n,area):
    d=b.root/f'transfer-{key}-{n}'
    m=read(d/'mask.json')
    data=read(d/'near.json')
    rooms=[Polygon(r) for r in data['rooms'].values()]
    shell=shape(m['shell'])
    xy,_=frame(union_all([shell,*rooms]).bounds,area,7)
    def fill(g,c,line=None,opacity=1):
        for part in get_parts(g):
            if part.geom_type=='Polygon' and not part.is_empty:
                b.polygon(list(map(xy,part.exterior.coords)),c,line,.5,opacity)
    fill(shell,PAPER,INK)
    fill(shape(m['court']),LEGEND['庭院'])
    for core in m['cores']:
        fill(shape(core),LEGEND['核心'])
    for g in rooms:
        fill(g,'#B1D2E4',MUTED,.64)
        fill(g-shape(m['floor']),RED,None,.65)
    b.polygon(list(map(xy,shell.exterior.coords)),None,INK,1.1)


def sources(b):
    descriptions=[
        ('斜边诊疗与实验空间','三处竖向交通包络保留。浅蓝区的性质待核。','小档最小宽度 27.80 m，未由场地宽度排除。','对斜墙的切分还需要调整端部房间与门面。'),
        ('四庭院和横向公共带','保留四个庭院包络。圆角以弦线近似。','小档最小宽度 30.45 m，超过 28 m。','贯通主轴仍需分别接入四个回转翼。'),
        ('放射状多翼与中心花园','左侧开敞凹口及中心花园均不布房。','小档最小宽度 35.83 m，超过 28 m。','比例条的单位未核实，未拿它换算任务面积。'),
        ('双病区、双庭院与中央花园','两座内部庭院及四处核心保留。中央花园按外凹口。','中档用图示 112 px 约 10 m，其余为假设。','蓝色是原图入口候选，生成外门另按任务选定。'),
        ('日文中庭门诊','外沿存在四段较长缺线。中庭与四处核心均扣除。','17 空间主实验继续使用 33.55 mm/px。','图面外门方向待核。上一轮只对本图完成生成。')]
    for j,(name,a,c,d) in enumerate(descriptions,1):
        key='H'+str(j)
        b.page('02    真实截图与取界',key+'    /    '+name,'左侧为未修改截图，右侧叠加冻结边界。红线为外沿，绿色为庭院，紫色为保留区，橙色为疑点。')
        for i in [0,1]:
            b.source(key,(37+i*565,126,548,391),bool(i))
        b.line((40,529),(1150,529))
        conflict(b,key,23,(40,542,278,223))
        b.note(347,571,'23 空间直接移入的冲突',['左下为 02F 各候选中侵入面积最小的一张。','蓝色是试排空间，红色为禁入范围内的面积。','所有候选均未通过，此图不标有效入口。'],355,RED)
        r=read(b.root/f'transfer-{key}-23/summary.json')
        b.text(347,703,f"最小侵入    {r['outside_floor_m2']:.2f} ㎡",19,RED,True)
        b.text(347,732,'按任务总量等比缩放，未输入原图内墙。',11,MUTED)
        b.note(760,571,'读图和适用条件',[a,c,d],390)
        b.text(760,704,'图纸出处    /    用户提供的建筑平面截图',11,MUTED)
        b.text(760,730,'标注待核，不作为已测绘净楼板或场地红线。',11,MUTED)


def compare(b):
    b.page('03    单中庭对照','同一边界内，候诊区多排一席，交通面积减少 15.63 ㎡','左右两图等比例。洁物间改为矩形，工作通道在最后一间诊室门后收尾。东翼候诊和采样门重新切分。')
    for j,(k,title,label) in enumerate([('C','上轮 C','8 / 12    ·    17 席    ·    交通 115.05 ㎡'),
                                          (ENTRY,'本轮 H5','9 / 12    ·    18 席    ·    交通 99.42 ㎡')]):
        x=42+j*563
        b.text(x,151,title,16,TEAL,True)
        b.text(x+520,151,label,12,MUTED,False,'right')
        Drawing(b,k).paint((x,162,527,574))
    b.text(40,765,'覆盖率由 95.67% 降至 91.86%。余地合计 33.43 ㎡，其形状和位置不保证可转成可使用的建筑面积。',12)
    b.page('03    诊室与洁物间','固定双门，检查诊室内的连续通道','图示为检查用占位范围。白色为贯通带，蓝色为检查和问诊区，深绿为洗手盆，浅绿为操作区。')
    d=Drawing(b,ENTRY)
    d.paint((38,148,720,595),(5.7,2,16.1,10.8),True,False)
    b.note(791,175,'三间诊室均为 2.90 × 5.517 m',['图中完整显示前两间。两道 1.20 m 门在同一轴上。','原检查只识别一个朝向，固定门段后转向复测，','三间均找到床区、问诊区及连续贯通带。'],358)
    b.note(791,342,'左侧洁物间由折形转为矩形',['净尺寸试值 2.98 × 4.027 m。','门内留出 1.20 m 接近区，灰绿块为 2.10 × 1.60 m。','这项改变使使用通过数从 8 增至 9。'],358)
    b.note(791,506,'两间处置室仍失败',['旧试摆要求相邻双门及至少 6.15 × 3.50 m。','面积下限 21.525 ㎡，任务书每间 20 ㎡。','即使取面积上限 20.20 ㎡ 也放不下该矩形。'],358,RED)
    b.text(42,764,'试摆只表明这些矩形能同时放下，未检验操作流程、隐私及设备安装条件。',11,MUTED)
    b.page('03    东翼转角','增加 60 mm 后，采样室达到尺寸下限，通道却断了','同尺度局部图。深绿为试排席位，灰绿为设备占位。红圈标出采样室和检查候诊的共墙门。')
    for j,(name,cap,sub) in enumerate([('C','C   /   原切分','采样宽 2.74 m，检查候诊 2 席'),
            ('H5-width','反例   /   加宽采样室','余宽 1.159 m，采样路径阻断'),(ENTRY,'本轮   /   改门与候诊转角','余宽 1.219 m，检查候诊 3 席')]):
        x=40+378*j
        b.text(x,157,cap,14,RED if j==1 else TEAL,True)
        Drawing(b,name).paint((x,170,350,510),(13.1,8,22.4,24.5),True,False,focus=['opening_002','opening_003','opening_004'])
        b.text(x,713,sub,12,INK,True)
    b.text(40,761,'本轮保留 2.74 m 采样室的失败。1.219 m 只比路径试验直径多 19 mm，尚未扣墙厚，不能作为施工净宽。',12,RED)
    b.page('03    路线与候诊','一条贴墙座带，如何影响两间采样室的到达','左图为交通空间内的路线段。右图是两处候诊的原口径席位和两间采样室的设备试摆。')
    d.paint((40,141,529,543),names=False,paths=True)
    d.paint((598,139,545,545),(5.8,9.6,22.5,24.4),True,False,focus=['opening_004'])
    b.note(41,706,'黄色为患者，蓝绿为医护，紫色为洁物',['患者均值 21.74 → 20.90 m，医护 18.89 → 18.70 m，洁物 14.31 → 14.92 m。'],532)
    b.note(603,706,'公共候诊 15 席，检查候诊 3 席',['把座位占地从候诊区扣除后，两处所有门对均可通过直径 1.20 m 的圆。'],534)


def plan(b,key,title,caption,foot,trial=False,names=True):
    b.page('04    图纸与试摆',title,caption)
    d=Drawing(b,key)
    _,z=d.paint((39,124,1110,614),trial=trial,names=names)
    ticks=2 if z>18 else 5 if z>10 else 10
    b.text(40,692,'试验尺寸',9,MUTED)
    b.rect(40,701,z*ticks/2,4,INK)
    b.rect(40+z*ticks/2,701,z*ticks/2,4,RULE)
    b.text(40,719,'0',9,INK)
    b.text(40+z*ticks,719,str(ticks)+' m',9,INK,False,'right')
    b.text(41,761,foot,11,MUTED,limit=1107)


def plates(b):
    plan(b,'A','A    /    矩形测试地块上的原规则方案','17 空间、26 席、10/12。此图只用于解释之前的使用水平，未受真实建筑外沿约束。',
         '按上轮场地坐标原位放入 H5，外越 4.866 ㎡，占庭 62.831 ㎡，占核心 3.032 ㎡。未对其所有可能位置穷举。')
    plan(b,'C','C    /    上轮单中庭完整平面','图像等比换算为 33.55 mm/px。主入口位于图面下方，左上工作通道绕过两处保留核心。',
         '115.05 ㎡ 交通空间占用楼板，按占用除以 0.90 估算总量 436.73 ㎡。三间诊室需转向复核。')
    plan(b,ENTRY,'H5    /    本轮单中庭完整平面','沿用 C 的场地定位和完全相同的暂定楼板。门 004 移到检查候诊的内侧共墙，主入口与两类交通仍分开接入。',
         '三间诊室与两间处置室保留双门。外沿与内部空地边线分别绘制。估算总量 419.35 ㎡，距任务目标只余 0.65 ㎡。')
    plan(b,ENTRY,'H5    /    设备与候诊占位','深绿色小块为 0.60 × 1.20 m 的席位试排范围。蓝色为床和问诊占位，灰绿为设备或作业占位，空心圆为卫生间转身试验。',
         '留空包括未通过房间和没有专用检查的空间。公共候诊 15 席，检查候诊 3 席。临床活动和实际家具尺寸仍待复核。',True,False)
    b.page('04    补充排椅试验','同一套双排试验，C 可排 21 席，本轮可排 25 席','深绿为 0.60 × 1.20 m 席位，红点为每席前的通行测试点。两版复用原通道和门前避让区。此页不计入单边排椅成绩。')
    for j,(k,label) in enumerate([('C','上轮 C    /    公共 20 席，检查 1 席'),(ENTRY,'本轮 H5    /    公共 20 席，检查 5 席')]):
        x=40+566*j
        b.text(x,154,label,14,TEAL,True)
        Drawing(b,k).paint((x,172,538,515),(5.5,9.4,22.6,24.5),'extra',False,focus=['opening_004'])
    b.text(40,722,'固定本轮房间后，仅改 004 门，双排试验由 22 增至 25 席。席前点与全部候诊门的内侧测试点在同一片可行区内。',12)
    b.text(40,752,'该试验只校核静态占位和逐点可达，未模拟同时起身或轮椅会车。原单边试排仍为 C 的 17 席和本轮的 18 席。',11,MUTED)
    b.page('04    反例','这三张平面都有门，但指定路线未通过','从左至右为加宽采样、两端采样、压缩患者通道。红圈是受影响空间的相关门，不代表门段离开了共墙。')
    for j,(key,head,txt,ids) in enumerate([
        ('H5-width','加宽 60 mm','检查候诊过窄，去采样室的 1 条路线中断。',['opening_002','opening_003']),
        ('H5-end','采样室分设两端','卫生间与外墙退台错位，圆形通行区断开。',['opening_003','opening_004']),
        ('H5-short','继续压缩交通','两条采样路线及一条卫生间路线被挡。',['opening_004','opening_014'])]):
        x=40+j*378
        b.text(x,164,head,15,RED,True)
        Drawing(b,key).paint((x,184,350,416),names=False,focus=ids)
        b.note(x,637,f"估算 {b.v[key]['gross']:.2f} ㎡   /   使用 {b.v[key]['passed']}/12",[txt,'保留全部空间，未以试摆分数抵消阻断。'],345)
    plan(b,SMALL,'H4    /    小型门诊，23 个空间','按 680 ㎡等比缩放。两处候诊沿庭院转角延展，下侧两组诊室分别连接公共和工作通道。',
         '25 条直通，2 道外门，21 条路线。上侧两臂通往药房和挂号，行程偏长。15 个可检查空间通过，8 个没有专用试摆。')
    plan(b,SMALL,'H4    /    小型门诊全层试摆','诊室、准备室、处置室和候诊席位按各自检查记录试摆。工作通道沿两翼外侧连接诊室组与后勤房间。',
         '内外科候诊分别为 17 席和 13 席。图示为把座椅作为实际障碍复验后的门位，下一页放大内科入口。',True,False)
    b.page('04    单变量试验','门往下移 4.255 m，解除座位对诊区门的阻挡','两图固定同一套房间边界。红圈标出候诊区与门诊主街之间的 008 号门。移门后按同一算法重新排椅。')
    for j,(key,tag,note) in enumerate([('H4-23-1','移门前   /   26 席','007 号门对侧座位侵入转身范围。'),
            (SMALL,'移门后   /   30 席','内科 17 席、外科 13 席，两厅门间通行通过。')]):
        x=40+j*564
        b.text(x,157,tag,15,RED if not j else TEAL,True)
        Drawing(b,key).paint((x,180,530,511),(4.8,5.5,16,22.8),True,False,focus=['opening_008'])
        b.text(x,727,note,12,INK)
    b.text(40,761,'仅改 008 门，其他开口原样保留。含假设室外段的患者平均行程由 63.91 m 降到 61.30 m。',11,MUTED)
    plan(b,MID,'H4    /    中型综合门诊，63 个空间','按图示标尺 10 m 约 112 px。左上影像组沿院折转，下部四组诊疗单元并排。中间凹口为本轮设定的患者入口。',
         '71 条直通、4 条禁止直开、67 条指定路线。43 个可检查空间通过，另有 20 个无专用试摆。选用科内走廊 1.40 m 的一版，外沿未放大。')
    b.page('04    中型局部','双庭院的两种房间组织','左图为绕庭单排影像科，右图为双排诊疗单元。深绿为座位，其余色块为操作区、诊床、桌椅与设备试放。')
    d=Drawing(b,MID)
    d.paint((40,145,541,506),(-.5,-.5,29.3,21.4),True,False)
    d.paint((606,145,540,506),(-.5,20.1,28.8,42.7),True,False)
    b.note(42,681,'影像单元留出检查候诊 11 席',['两间超声均作设备占位。其他影像设备、控制室与防护要求尚未验证。'],534)
    b.note(607,681,'四组诊疗单元各试排 10 席',['诊室、护士站和处置室分用不同试摆方法。两条主廊之间的回路仍较长。'],528)
    plan(b,LARGE,'H4    /    大型门诊，154 个空间','按 7000 ㎡任务总量缩放，157.47 mm/px。与中型方案的图示尺度不同。上侧两翼与下侧六组诊室连接两条交通主线。',
         '171 条直通、9 条分隔、202 条路线。174 道开口含 3 道外门。全图保留所有房间和门段，密集处请缩放查阅。')
    plan(b,LARGE,'H4    /    大型门诊全层试摆','104 个有试摆方法的空间均找到占位，另有 50 个未试。两座内部庭院和中间凹口仍完整保留。',
         '各候诊厅合计 120 席。实际设备、安装净距、物流管理和高峰时人流没有完成验证。',True,False)
    b.page('04    大型局部','诊疗单元与技术组团的作业面','两处局部均来自上页。房间和占位保持原始几何比例，左右局部的放大倍数不同。')
    d=Drawing(b,LARGE)
    d.paint((41,147,624,504),(0,39.5,42.4,63),True,False)
    d.paint((697,147,446,504),(103,11.6,125,41.6),True,False)
    b.note(41,688,'标准诊室与处置单元',['诊床与问诊桌分置，保留洗手、操作与门前通行范围。'],585)
    b.note(698,688,'标本与检验',['按试摆长边要求调整分组，检验室改为约 4.98 × 8.04 m。'],445)
    b.page('04    大型入口对照','工作入口移到中央，医护室内行程缩短，室外接驳变长','左图为两端入口，右图为中央入口。患者门位相同。工作入口和相应工作通道同时调整，未对真实道路作推断。')
    for j,key in enumerate(['H4-154-outer',LARGE]):
        x=40+561*j
        Drawing(b,key).paint((x,147,539,366),names=False)
        b.text(x,544,['两翼上端分别进入','后勤与医护由下侧中央进入'][j],15,TEAL,True)
    chart(b,['医护均值','室内段 m','假设室外段 m','合计 m','洁物全程 m','污物全程 m'],
          [['两端','167.06','59.57','226.63','231.27','226.58'],['中央','148.96','110.33','259.29','214.60','215.51']],
          [180,165,204,155,198,206],573,39)
    b.text(42,746,'尚无一版同时解决所有行程。两版均保留洁污共用的工作通道，不作完全分流判断。',12,RED)


def end(b):
    b.page('05    核查索引','五种外形的直接排布对照','下表为 02F 候选在暂定楼板外的最小面积，单位为平方米。包括外越、占庭、压核心，不含合成可建域的额外冲突。')
    values=read(b.root/'transfer.json')
    rows=[]
    for j in range(1,6):
        folder='H'+str(j)
        r=sorted([r for r in values if r['key']==folder],key=lambda r:r['n'])
        rows.append([folder,*[f"{x['outside_floor_m2']:.2f}" for x in r],
                     '  /  '.join(f"{x['min_span']:.2f}" for x in r)])
    chart(b,['轮廓','23 空间','63 空间','154 空间','三个尺度的最小宽度 m'],rows,[140,165,165,165,474],151,49)
    b.note(41,491,'固定候选搜索',['每个轮廓分别试 648、756、648 种组合。','共 10,260 次，均有侵入。未删除任何房间。','仅对离散方向、进深和偏移组合有效。'])
    b.note(419,491,'场地也可能先发生冲突',['三档可建域包围框高度为 28、51、86 m。','外沿最小宽度高于该值，转动也无法完全容纳。','H1 小档仍需探索斜墙布置。'])
    b.note(796,491,'哪些结论仍需复核',['入口、柱网、构造墙厚、通行净宽与设备条件。','使用检查为研究用几何试排。未核查实际诊疗量、','患者隐私、消防、无障碍或运营组织。'],356)
    b.line((40,665),(1150,665))
    b.text(40,700,'复核文件',14,TEAL,True)
    b.text(40,729,'详见同轮研发报告。verification.json 汇总结果，rooms.csv 逐室列出目标与试排，review.json 记录共墙、内孔、外门和布椅复测。',11)
    b.text(40,755,'所有图纸按测试任务生成。五张截图均来自用户提供的 02H-A 档案，未用原图室内坐标反推本轮房间。',11,MUTED)


if __name__=='__main__':
    b=Book(ACCEPTANCE/sys.argv[1])
    for section in (start,sources,compare,plates,end):
        section(b)
    print(b.i)
    b.save()
