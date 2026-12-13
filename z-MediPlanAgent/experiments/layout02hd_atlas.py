"""A3 evidence book. All plans, openings and witnesses are read from the verified files."""
import sys
from shapely import box

from experiments.layout02hb_draw import Book, Drawing, TEAL, INK, MUTED, PAPER, RED, WHITE
from experiments.layout02hc_atlas import chart_at, label, witness, bar, regression
from experiments.layout02hd_run import read, ACCEPTANCE, H4

MODE = dict(historical='复现',dual='双廊',wings='分翼',mixed='混合',court='环庭')


def summary(b):
    b.page('01    /    自主组织与多策略对照','H1 自主选出双翼，H5 与人工限定策略结果相同',
           '冻结任务与拓扑，沿用 02H-C 的建筑边界。主对照共 26 个候选，23 个通过硬约束，12 个保留了基线使用条件。')
    for j,(name,head,sub,caption) in enumerate([
        ('H1-C1','H1    /    23 实例，双入口','患者室内 21.35 → 20.86 m    ·    医护 26.02 → 25.60 m',
         '自动反推两侧可用净跨和诊区进深，保留 19 席。'),
        ('H5-C4','H5    /    17 实例，共用入口','患者门到门 11.94 → 11.73 m    ·    补充试排 33 → 36 席',
         '两间处置室仍未通过原检查，主要行程差来自房内取点。')]):
        x=39+565*j
        label(b,x,141,head,sub,545)
        Drawing(b,name).paint((x,202,543,458),paths=True,names=False)
        b.text(x+273,694,caption,13,INK,True,'center')
    b.rect(39,722,1110,43,INK)
    b.text(57,749,'H4   /   23、63、154 实例均复现原图与原路径。新程序只推导分区容量和组团归属。',13,WHITE,True)
    b.text(1125,749,'离线研究     2026.12',12,WHITE,False,'right')


def inputs(b):
    b.page('02    /    决策依据','从正式通行边识别接口，再检查建筑净空',
           '红线为原图描边，紫色为保留核心，绿色为庭院。蓝线是图面入口线索，合成场地另有接驳点。全部长度按本轮实验标定。')
    for j,(tag,head,rows) in enumerate([
            ('H1','两条主廊，两个贯通诊区',['公共主廊有 9 条患者路线，工作主廊有 12 条医护路线。',
             '每个诊区承担 3 条患者、5 条医护路线，净需求各 125 ㎡。',
             '核心两侧投影净跨 9.542 和 11.110 m。比较双廊、双翼和转翼。',
             '中央浅色区仍按可用处理，若核实为洞口须重新求解。']),
            ('H5','同一到达区分接患者与工作通道',['患者分流通道承担 8 条路线，工作通道承担 6 条医护及 5 条洁物路线。',
              '候诊、卫生间和采样共用有限的庭院边界，先试侧向，再释放端部。',
              '诊疗区和工作侧沿用既有分割。每次修改均复核 22 条直通与 9 条禁开。',
              '试验保留合成入口，未增加独立后勤门。'])]):
        x=39+j*563
        b.source(tag,(x,145,540,395),True)
        b.note(x,581,tag+'    /    '+head,rows,539)
    b.text(40,748,'净跨在场地坐标中计算。后续平面恢复原图方向。金线表示患者路线，蓝线表示医护路线，紫线表示物资路线。',12,MUTED)


def plate(b,name,title,desc,head,lines):
    r = b.v[name]
    count = r['n']
    b.page(f'{b.i+1:02}    /    {name}     ·     {count} 实例',title,desc)
    d = Drawing(b,name)
    xy,z = d.paint((39,130,694,606),paths=True)
    bar(b,70,755,z)
    b.text(719,758,'按原始边界方向绘制    /    白色断口为几何门段',10,MUTED,False,'right')
    chart_at(b,762,148,['同口径复核','结果'],[
        ['直通 / 禁止直开 / 外门',f"{r['access']} / {r['separate']} / {r['openings']-r['access']}"],
        ['指定路线 / 受阻',f"{r['routes']} / 0"],['使用通过 / 有判据',f"{r['passed']} / {r['tested']}"],
        ['单边席位',r['seats']],['患者全程 / 室内均程',f"{r['length']['patient']:.2f} / {r['indoor']['patient']:.2f} m"],
        ['医护全程 / 室内均程',f"{r['length']['staff']:.2f} / {r['indoor']['staff']:.2f} m"],
        ['患者门到门均程',f"{r['through']['patient']:.2f} m"],['交通 / 未分配',f"{r['traffic']:.2f} / {r['residual']:.2f} ㎡"],
        ['连续组团 / 连通走廊',f"{r['groups']} / {r['backbone']}"],['最大单块余地',f"{r['largest_free']:.2f} ㎡"]
    ],[206,180])
    b.note(763,571,head,lines,383)
    b.text(763,748,'未设专用检查的空间不计为通过。',11,MUTED)


def skew(b):
    plate(b,'H1-A1','A    原双排诊区从核心两侧回接公共通道',
          '按 02H-C 入选参数重建，完整平面和门洞与原档一致。比较固定任务、固定位置和同一组 21 条路线。',
          '02H-C 对照',['两个候诊厅分别为 10 席、9 席。','公共服务沿斜墙内侧排列，诊室均保持矩形。',
          '建筑离可建边界最窄约 57 mm。','使用检查覆盖 15 个空间，另 8 个未测。'])
    plate(b,'H1-B2','B    锁定双走廊，两组候诊均可排 10 席',
          '研究者指定双廊。程序推导两排位置，使公共接入靠近诊区支廊轴线，再按 600 mm 座位模数微调。',
          '固定策略的代价',['六次中四次可比较。另两次挂号碰到斜墙。','比 A 多 1 席，患者室内均程增加约 0.59 m。',
          '本组没有同时改善两类室内均程的候选。','此页记录组内选择，不能据此认定优于 A。'])
    plate(b,'H1-C1','C    按核心净跨推导双翼，公共端向内收拢',
          '程序自主比较双廊、双翼和转翼。两翼的进深均为 14.80 m，公共接入与支廊错位。保留全部正式房间和开口。',
          '较 A 的变化',['患者全程缩短 1.18 m，其中室内约 0.49 m。','医护室内缩短约 0.42 m。交通增加 0.027 ㎡。',
          '两厅仍为 10 席和 9 席，比 B 少 1 席。','两类路线在走廊共享 3.60 m，另有 8 个点接触。',
          '第二诊区 3 条患者室内路线各增加 0.45 m。'])


def turning(b):
    b.page('06    /    H1   边界适应与淘汰','转翼方案几何成立，第二候诊厅少了 1 席',
           '左图展示 C3 转翼后的真实试摆。右图放大 C1 的患者外门和公共服务门。红圈为核查位置。')
    d=Drawing(b,'H1-C3')
    d.paint((39,142,538,465),trial=True,names=False)
    d=Drawing(b,'H1-C1')
    d.paint((607,142,535,465),(17,13.6,25.7,24.5),focus=['opening_026','opening_017','opening_019'])
    label(b,39,627,'C3    /    旋转一翼，18 席','支廊和规则诊室整体旋转，工作通道绕接至外侧。交通 114.51 ㎡。',540)
    label(b,606,627,'C1    /    斜边外门 026','门段两端均落在原斜墙上。挂号和卫生间向入口侧移门。',540)
    b.text(40,722,'C6 在剩余预算内调整通道和转翼方向，仍仅 18 席。C4 共 19 席，但第一厅从 10 席降至 9 席，同样淘汰。',13)
    b.text(40,754,'净跨敏感性测试中，核心平移 +150 mm 时进深改为 14.60 m，平移 −50 mm 后本轮网格无可用进深。该测试不改变对照输入。',11,MUTED)


def court(b):
    plate(b,'H5-A1','A    中庭两端采样，公共候诊沿卫生间转折',
          '02H-C 入选方案。两个采样室由同一诊断候诊厅接入，两间处置室分别保留患者门和工作门。',
          '冻结的检查口径',['单边试排 20 + 3 席。原多排 29 席。','加入沿墙试排后共 33 席。','室内患者均程 22.59 m，含候诊厅内部起点。',
          '医护和洁物共用部分工作通道。无污物流线输入。'])
    plate(b,'H5-C4','B4 与 C4    两组得到同一份平面',
          '固定环庭策略和自主策略选中了同样的端部重分割。两组输出 SHA-256 一致，使用检查仍为 10/12。',
          '共同结果',['卫生间由 4.220 × 2.844 m 改为 5.550 × 2.162 m。','公共候诊保留 58 ㎡，卫生间更狭长。',
          '挂号门沿原有墙段向入口移 1.027 m。','洁物均程 15.48 m，医护均程无变化。','本例没有观察到自主选择优于固定策略。'])


def before_after(b):
    b.page('09    /    H5   候诊与行程','补充试排增加 3 席，门到门均程仅缩短 0.21 m',
           '绿块为 0.60 × 1.20 m 试排单元，红点为座前验证点。红圈标出挂号门和候诊到患者通道的开口。')
    for j,name in enumerate(['H5-A1','H5-C4']):
        x=39+565*j
        d=witness(b,name)
        d.paint((x,153,543,345),(2.9,16.4,19.5,24.3),trial='extra',names=False,
                focus=['opening_013','opening_020'])
        r=b.v[name]
        label(b,x,511,name+'    /    公共候诊 '+str(r['combined']-6)+' 席，诊断候诊 6 席',
              '患者全程 %.2f m    ·    室内 %.2f m    ·    门到门 %.2f m'%(
              r['length']['patient'],r['indoor']['patient'],r['through']['patient']),543)
    b.note(40,607,'房内取点随候诊形状变化',['全程缩短 4.07 m。剔除房间代表点到门的路段后，仅缩短 0.21 m。',
          '按补充试排的座前点重测，至 020 门的空厅均程从 7.37 降至 7.15 m。',
          '至到达区 019 门则从 7.07 增至 7.19 m。该测量不含座椅绕行。'],535)
    values=read(b.root.parent/'contrasts.json')['H5']['seat_estimate']
    b.text(40,737,'以座前点均值替换候诊端点后，患者全程由 %.2f 降至 %.2f m，降幅约 %.2f m。'%(
        values['H5-A1'],values['H5-C4'],values['H5-A1']-values['H5-C4']),13,TEAL,True)
    b.note(607,607,'入选方案分别验证每个门对',['主厅的最小已验圆盘直径为 1.400 m，诊断候诊为 1.275 m。','空厅、原单边、补充试排三种情况下均未低于基线。',
          '圆盘测试用于比较门间通行，不表示门宽或工程净宽。'],536)


def rejected(b):
    b.page('10    /    H5   反例','一个侧向方案阻断采样路线，另一个多排席位下降',
           'C1 先检验沿侧墙布置采样。C5 延长患者通道，将卫生间向庭院另一端移动。两者均保留事实记录。')
    for j,(name,head,desc) in enumerate([
            ('H5-C1','C1    /    硬约束淘汰','诊断候诊内的采样路径不能通过 1.20 m 圆盘，整组行程不计。'),
            ('H5-C5','C5    /    使用质量淘汰','单边达 25 席，但补充排法仅 29 席，低于 A 的 33 席。')]):
        x=39+565*j
        Drawing(b,name).paint((x,136,542,487),trial=True,names=False)
        label(b,x,651,head,desc,542)
    b.text(40,746,'C1 受阻后，程序用原预算中的第 4 次机会调整卫生间进深和候诊边界。C4 回到两端采样，没为这次修订追加候选。',12,MUTED)


def devices(b):
    b.page('11    /    H5   原使用检查与补充试摆','两间处置室的补充设备试摆只作旁证',
           '原判据需要 6.15 × 3.50 m 的矩形及相邻双门。单室目标 20 ㎡，容差上限 20.20 ㎡。两项原判均失败。')
    name='H5-C4'
    d=Drawing(b,name)
    for j,(k,q) in enumerate(read(b.root/name/'supplement.json')['beds'].items()):
        x=40+562*j
        xy,z=d.paint((x,140,530,394),d.rooms[k].buffer(.30).bounds,names=False)
        for kind,labels in [('zones',['床侧','床侧','操作','通行']),('items',['床','盆','台面','车'])]:
            keys = ['left','right','operator','lane'] if kind=='zones' else ['bed','basin','worktop','trolley']
            for key,caption in zip(keys,labels):
                item=box(*q[kind][key])
                b.polygon([xy(pt) for pt in item.exterior.coords],('#D3E9DF' if key!='lane' else '#FBE1AB')
                          if kind=='zones' else '#42788D',TEAL,.55)
                u,v=xy(item.centroid.coords[0])
                b.text(u,v+3,caption,10,INK if kind=='zones' else WHITE,True,'center')
        for seg in q['doors']:
            b.line(*map(xy,seg),WHITE,3.2)
        a,c,u,v=d.rooms[k].bounds
        label(b,x,553,f'处置室 {j+1}    /    {u-a:.3f} × {v-c:.3f} m','两个相对门洞均为 1.20 m。床尾与通行带分时共用。',532)
    b.note(40,649,'使用检查仍为 10/12',['原试摆直接通过 7 间，沿用 02H-C 的旋转复核再通过 3 间诊室。','两处静态试排的推床、设备和操作区沿用 02H-C 假设。'],535)
    b.note(603,649,'尚未验证',['采购型号、人员同时操作、推床转弯、隐私及门扇开启均未核实。','未按补充试摆提高分数，未增加任务书面积。'],532,RED)


def ledger(b):
    b.page('12    /    全部 26 个候选','先排除几何和通行失败，再按厅保护候诊能力',
           '全程均值含场地接驳，单位为米。座位列为单边试排。原多排和补充席位按厅独立核查。入选表示各组内部的选择。')
    for j,tag in enumerate(['H1','H5']):
        rows = []
        picked = {s['selected'] for s in read(b.root/'selection.json').values()}
        for name,r in b.v.items():
            if not name.startswith(tag):
                continue
            if r['hard']:
                why='采样受阻' if r.get('blocks') else '挂号越界'
            elif r['excluded']:
                why='分厅减席' if r['excluded'][0].startswith('seats') else '多排减席'
            else:
                why='入选' if name in picked else '可比较'
            lengths = r.get('length',{})
            rows.append([name,MODE[r['args']['mode']],*[f'{lengths[k]:.2f}' if k in lengths else '—'
                         for k in ('patient','staff')],r.get('seats','—'),why])
        chart_at(b,39+j*564,149,['编号','策略','患者','医护','座位','结论'],rows,[92,88,92,92,72,108])
    b.note(40,672,'H1    /    C 组有 3 个可比较候选',['两种接入方式进入非支配集，C1 的患者和医护行程均优于 A。',
           '三个候选都没有在所有指标上压过另两个。'],530)
    b.note(606,672,'H5    /    C 组仅 1 个可比较候选',['C4 与 B4 几何一致，无法证明自主选策提高质量。',
           '没有给缺测流线赋零值。所有原始指标见 evaluation.csv。'],537)


def transfer(b):
    b.page('13    /    H4   跨尺度推导','双庭院的容量分配能跨尺度运行，尚未驱动排房',
           '将两庭院之间的中点作为分区线，扣除核心和庭院，按两侧最大连续区域的容量分配完整组团。以下仅展示分配建议。')
    for j,n in enumerate(H4):
        a = read(b.root/f'analysis{n}.json')['analysis']
        p = a['partition']
        y = 161+159*j
        b.text(42,y+17,f'{n} 个实例',17,INK,True)
        b.text(42,y+44,f"{len(a['through'])} 个贯通组团",12,MUTED)
        b.text(42,y+70,'CP-SAT    /    最优',11,TEAL)
        for i,(total,value) in enumerate(zip(p['capacity_dm2'],p['loads_dm2'])):
            gy=y+51*i
            b.text(223,gy+20,['左区','右区'][i],12,MUTED)
            b.rect(272,gy,574,27,PAPER)
            x=272
            for k,v in p['assignment'].items():
                if i!=v:
                    continue
                width=574*p['demand_dm2'][k]/max(p['capacity_dm2'])
                b.rect(x,gy,width-1,27,TEAL if not i else '#457397')
                b.text(x+width/2,gy+18,str(round(p['demand_dm2'][k]/100)),11,WHITE,True,'center')
                x+=width
            b.text(869,gy+20,'需求 %.0f ㎡     /     连片 %.2f ㎡'%(value/100,total/100),12,INK)
        b.line((39,y+123),(1152,y+123))
    b.note(40,656,'计算口径',['每格为一个组团，不拆分处置与配套准备等连通房间。','条长按同一规模两侧较大的连续面积归一化，浅底为参照。'],524)
    b.note(607,656,'解释范围',['需求不含主廊、共用服务和端部接驳，不能据此认定几何可行。',
          '后面三页均为原分翼算法的独立回归。'],528)


def book(root):
    b = Book(root,'02H-D','建筑空间组织自主推导与多策略生成')
    b.root = root/'final'
    for page in [summary,inputs,skew,turning,court,before_after,rejected,devices,ledger]:
        page(b)
    b.root = root/'regression'
    transfer(b)
    for n in H4:
        regression(b,n)
    assert b.i==16
    b.save()


if __name__=='__main__':
    book(ACCEPTANCE/sys.argv[1])
