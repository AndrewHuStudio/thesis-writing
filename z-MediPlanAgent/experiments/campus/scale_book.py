"""Typeset the failed 05 runs from read-only evidence. This book has no floor geometry."""

from io import BytesIO
import sys
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import landscape, A3
from reportlab.pdfbase import pdfmetrics as fonts
from reportlab.pdfbase.ttfonts import TTFont
from .scale_run import load, BATCH

W, H = landscape(A3)
INK = "#142F3C"
PAPER = "#FAF9F5"
MUTED = "#48616B"
LINE = "#CDDBDB"
SEA = "#006962"
LIGHT = "#E1F0EC"
RUST = "#AB402C"
ROSE = "#F9E8DF"
BLUE = "#315B91"
GOLD = "#8B610C"
ROLES = ["患者", "医护", "补给", "污物"]
COLORS = [SEA, BLUE, GOLD, RUST]
ORDER = ["large", "medium", "small"]
NAMES = ["大型综合门诊", "多科门诊组团", "社区全科诊所"]


def box(x, y, w, h, color):
    c.setFillColor(HexColor(color))
    c.rect(x, H - y - h, w, h, stroke=0, fill=1)


def rule(x, y, u, v, color=LINE, b=1):
    c.setStrokeColor(HexColor(color))
    c.setLineWidth(b)
    c.line(x, H - y, u, H - v)


def dot(x, y, r, color):
    c.setFillColor(HexColor(color))
    c.circle(x, H - y, r, fill=1, stroke=0)


def txt(x, y, t, n=14, color=INK, b=False, align="left", width=None):
    font = "sansB" if b else "sans"
    t = str(t)
    a = fonts.stringWidth(t, font, n)
    if width:
        assert a < width + 1, (t, a, width)
    x -= dict(left=0, center=a / 2, right=a)[align]
    assert x >= 0 and x + a < W and y < H, (t, x, y, a)
    c.setFillColor(HexColor(color))
    c.setFont(font, n)
    c.drawString(x, H - y, t)


def para(x, y, width, t, n=14, dy=23, color=MUTED, limit=4):
    lines = []
    row = ""
    for ch in t:
        if fonts.stringWidth(row + ch, "sans", n) > width and ch not in "，。；、）”":
            lines.append(row)
            row = ""
        row += ch
    lines.append(row)
    assert len(lines) <= limit, (t, lines)
    for j, row in enumerate(lines):
        txt(x, y + j * dy, row, n, color)


def head(page, section, title, sub):
    box(0, 0, W, H, PAPER)
    box(0, 0, 13, H, SEA)
    txt(53, 43, "MediPlan     /     05      三尺度真实任务", 14, SEA, True)
    txt(W - 53, 43, section, 14, MUTED, True, "right")
    rule(53, 58, W - 53, 58)
    txt(53, 108, title, 31, INK, True, width=W - 105)
    txt(53, 141, sub, 15, MUTED, width=W - 105)
    rule(53, 790, W - 53, 790)
    txt(53, 815, "2026.12.23     /     概念设计联调      ·      匿名模拟委托      ·      无已验证平面", 12, MUTED)
    txt(W - 53, 815, f"{page:02d}   /   06", 13, SEA, True, "right")


def site(p, x, y):
    s = p["layout_site"]
    hull = s["boundary"]["polygon"]["exterior"]
    w, h = [max(t[j] for t in hull) for j in [0, 1]]
    scale = 1.77

    def xy(t):
        return x + 165 + (t[0] - w / 2) * scale, y + 90 + (h / 2 - t[1]) * scale

    for poly, color, fill in [
        (hull, INK, "#FFFFFF"),
        (s["buildable_areas"][0]["polygon"]["exterior"], SEA, LIGHT),
    ]:
        path = c.beginPath()
        for j, t in enumerate(poly):
            a, b = xy(t)
            (path.lineTo if j else path.moveTo)(a, H - b)
        path.close()
        c.setLineWidth(1.2)
        c.setStrokeColor(HexColor(color))
        c.setFillColor(HexColor(fill))
        c.drawPath(path, stroke=1, fill=1)
    for a in s["entrance_anchors"]:
        i = ["main", "staff", "logistics", "waste"].index(a["id"])
        u, v = xy(a["point"])
        dot(u, v, 4.5, COLORS[i])
    txt(x + 165, y + 95, f"{w} × {h} m", 12, INK, True, "center")


def cover():
    head(
        1,
        "测试平面图    /    联调结果",
        "三份委托中，一份进入整楼试排，三份均未出图",
        "三题独立起案，只冻结场地、功能、面积与行程。图中深线为场地边界，浅绿为可建范围，标注为场地外包尺寸。三图同比例，北向上。",
    )
    info = [
        (
            "M   /   88 间",
            "四科共用影像、检验、输液与药事。回诊需跨组团，医护还要到达每间功能房。",
            "未发布整楼构思",
            "患者能从内科往返采血点，医护工作区到诊室却断开。补给与污物运输缺少相应通路。",
        ),
        (
            "M   /   46 间",
            "内、外、儿科分室候诊，检查、治疗、观察和药房共用。儿童陪诊与换药需要分流。",
            "已发布构思，粗排无解",
            "主厅与联络廊建立了分工。主厅控制条件互斥，多组团跨两条交通空间的接入也无法按当前方式落位。",
        ),
        (
            "S   /   18 间",
            "全科和慢病随访共用候诊，保留采血、心电、治疗与换药。处方外配，标本送检。",
            "未发布整楼构思",
            "患者与医护在草稿上能走完指定行程。物资和污物都从医护廊接入，缺少继续通行的权限。",
        ),
    ]
    for j, (tag, brief, status, note) in enumerate(info):
        k = ORDER[j]
        x = 53 + j * 372
        p = projects[k]
        rule(x, 174, x + 338, 174, SEA, 3)
        txt(x, 211, NAMES[j], 21, INK, True)
        txt(x + 338, 210, tag, 15, SEA, True, "right")
        site(p, x, 226)
        txt(
            x,
            439,
            f"建筑面积 {p['gross'][0]}–{p['gross'][1]} ㎡    /    房间净面积 ≥ {p['brief']['room_net']} ㎡",
            13,
            INK,
            True,
            width=340,
        )
        para(x, 474, 330, brief, 14, 23, limit=3)
        rule(x, 544, x + 337, 544)
        txt(x, 582, status, 19, RUST, True)
        para(x, 617, 332, note, 14, 24, limit=4)
    for i, name in enumerate(ROLES):
        dot(59 + i * 82, 729, 5, COLORS[i])
        txt(73 + i * 82, 734, name, 13, INK)
    txt(423, 734, "色点只表示场地来向。三题均没有建筑门位、实测流线或通过校验的房间几何。", 14, MUTED)
    txt(53, 766, "大型沿用 03B 冻结 M 题，原委托名为“中型综合门诊”。中、小型首次建立同题基线。", 13, SEA, True)
    c.showPage()


def strip(y, tr, p, key):
    role = ["patient", "staff", "logistics", "waste"].index(tr["role"])
    col = COLORS[role]
    txt(54, y + 5, ROLES[role] + "  " + key, 14, col, True)
    n = len(tr["stops"])
    step = min(160, 849 / (n - 1))

    def center(j):
        return 204 + step * j

    for j, l in enumerate(tr["legs"]):
        a, b = center(j), center(j + 1)
        if l["path"]:
            rule(a, y, b, y, col, 2)
        else:
            mid = (a + b) / 2
            for start in range(int(a), int(b) - 5, 10):
                rule(start, y, start + 5, y, RUST, 1.4)
            dot(mid, y, 9, ROSE)
            txt(mid, y + 5, "×", 15, RUST, True, "center")
    for j, k in enumerate(tr["stops"]):
        x = center(j)
        dot(x, y, 6, col)
        dot(x, y, 2.3, PAPER)
        name = "出入口" if k.startswith("@") else p["rooms"][k.lstrip("$")]["name"]
        txt(x, y - 13, ("入口" if j == 0 else "出口") if k.startswith("@") else k, 11, MUTED, False, "center")
        txt(x, y + 24, name, 12, INK, False, "center", step - 1)


def scene(page, index, title, sub, ids, summary, notes):
    k = ORDER[index]
    p = projects[k]
    ev = data[k]["repair"]
    rev = ev["versions"]["traffic_sections"]
    head(
        page,
        f"{NAMES[index]}     /     {len(p['rooms'])} 间     /     "
        + ("已发布组织 r1" if index == 1 else "未发布草稿"),
        title,
        sub,
    )
    box(53, 171, 1085, 87, LIGHT)
    txt(69, 200, "组织选择    /    " + summary[0], 16, SEA, True)
    para(69, 228, 1045, summary[1], 13.5, 20, INK, 2)
    txt(53, 295, f"按任务行程检查草稿 r{rev} 的通行声明", 17, INK, True)
    txt(
        1137, 295, "实线表示允许经中转空间到达     × 表示该段断开     $ 表示窗口服务面", 13, MUTED, False, "right"
    )
    for j, key in enumerate(ids):
        strip(349 + 72 * j, ev["declared_trips"][key], p, key)
    rule(53, 614, 1138, 614)
    for i, (h, n) in enumerate(notes):
        x = 53 + 372 * i
        txt(x, 648, h, 16, SEA if i == 0 else INK, True)
        para(x, 679, 331, n, 13.6, 21.4, limit=5)
    c.showPage()


def cases():
    scene(
        2,
        0,
        "四科共用检查平台，回诊之后仍走不完取药流程",
        "M 场地   /   西侧到达，北侧医护，南侧补给与污物   /   内、外、儿、妇四科   /   15 条任务行程，抽取 4 条",
        ["T01", "T10", "T11", "T12"],
        [
            "多段联络的设想只写进了提案",
            "第 21 版提议采用 junction，解释了共享检查后的横向回诊需求。最后的第 22 版仍只有一个公共节点 P 和一条医护廊 N。主入口和补给口接 P，医护口与污物口接 N。",
        ],
        [
            (
                "检查往返与取药",
                "内科诊室 B02 经本科候诊、公共厅和采血候诊可往返 H02。取药窗口的公共侧 J01 没有中转授权，患者回诊后在取药环节中断。",
            ),
            (
                "职工与物资的断点",
                "更衣后能到内科工作区 B08，却不能从那里走到 B02。补给口虽然指定了接入点，草稿仍没有供补给或污物使用的运输边。",
            ),
            (
                "与 03B 的同题比较",
                "03B 的三次运行均未发布整楼组织。本次也未交给 Layout。完整房表仍要先逐项满足接入，新增的多层意图没有转为可试排的建筑。",
            ),
        ],
    )
    scene(
        3,
        1,
        "主厅承担到达与取药，联络廊组织三科回诊",
        "M 场地   /   组织 r1 与试排 r1 已绑定   /   11 条任务行程均可在声明网络中串联，下图抽取 4 条，实际通行尚未验证",
        ["T01", "T08", "T10", "T11"],
        [
            "按 junction 的联络关系组织候诊，保留三科各自的等候空间",
            "西侧主厅 N1 设挂号、分诊与取药接入。次级联络廊 N2 接内、外、儿科候诊及共享候检。北侧医护廊 N3 连接工作面，南侧 N4 接两个服务入口。",
        ],
        [
            (
                "患者怎样返回原诊室",
                "从 B02 退回内科候诊 B01，经 N2 到采血候诊 H01，再到 H02 采血。回诊后可经取药等候 J01 到窗口，在主厅离开。",
            ),
            (
                "先验如何影响选择",
                "模型明确拒绝了六项直接联系。例如 P1 建议连接内、外科候诊。模型保留两处分室候诊，利用 N2 间接联络，避免候诊区互相借道。",
            ),
            (
                "仍需核对的交叉",
                "N4 同时承接物资和污物。两种权限已区分，仍共享一段交通空间。分流、陪诊干扰与房间尺度均须取得真实几何后检查。",
            ),
        ],
    )
    conflict()
    scene(
        5,
        2,
        "诊所用一处综合候诊，后场的两条运输路径仍断开",
        "S 场地   /   北侧公众，东侧医护与补给，西侧污物   /   7 条任务行程，抽取 4 条",
        ["T01", "T05", "T06", "T07"],
        [
            "按 sequence 组织到达与候诊，未采用大型多支医疗街",
            "模型认为全科没有跨专业回诊的分支需求。第 17 版中，前厅 T 接分诊和挂号窗口，连接廊 D 接综合候诊与全科诊室。检查治疗廊 Ck、医护廊 N、后勤廊 M 分担工作。",
        ],
        [
            (
                "患者与医护",
                "四条患者行程和一条医护行程在草稿上均可串联。医护从全科工作区前往第二诊室仍会借用公共连接廊，候诊私密性有待判断。",
            ),
            (
                "房间有门，运输仍断开",
                "物资可在清洁接收与医材库之间走动，却无法从接入口抵达清洁接收。N 到 M 仅供职工使用。污物入口也不能经暂存间借道去换药室。",
            ),
            (
                "未通过发布",
                "D 与 N 要求相接，同时又有六个空间都要贴接二者。当前单矩形表达无法容纳。模型曾提交两项采纳、三项拒绝，均属未获批准的提案。",
            ),
        ],
    )


def conflict():
    head(
        4,
        "多科门诊组团     /     事后复核",
        "中型题在整楼粗排阶段就有两处独立冲突",
        "Layout 原始回执为 massing / INFEASIBLE。使用原版输入和种子复现相同状态。下图只说明冲突条件，不代表房间布局。",
    )
    r = data["medium"]["repair"]["study"]
    assert r["isolated_hall"]["upper_m2"] == 98.42 and len(r["macro_contacts"]["groups"]) == 7
    for j, (title, brief) in enumerate(
        [
            (
                "01     主厅的条件互相矛盾",
                "任务要求到达厅至少 69 ㎡。模型提出 110–170 ㎡，同时指定 7.2 m 柱距、短向净跨控制和 1.8 的最大净长短比。",
            ),
            (
                "02     同时贴接两个相邻空间",
                "联络廊 N2 和医护廊 N3 必须接触。粗排把每个组团合并为一个矩形。图中每一行都要求与两侧交通空间直接接触。",
            ),
        ]
    ):
        x = 53 + j * 559
        rule(x, 178, x + 524, 178, SEA, 3)
        txt(x, 217, title, 21, INK, True)
        para(x, 254, 514, brief, 15, 25, limit=3)
    for j, (name, amt, col) in enumerate(
        [("任务书下限", 69, BLUE), ("单跨条件下的净面积上限", 98.42, SEA), ("模型选定的下限", 110, RUST)]
    ):
        y = 352 + j * 68
        txt(54, y, name, 14, INK, True)
        box(54, y + 14, amt * 3.72, 12, col)
        txt(68 + amt * 3.72, y + 26, f"{amt} ㎡", 14, col, True)
    txt(626, 331, "N2   联络廊", 14, SEA, True)
    txt(1118, 331, "N3   医护廊", 14, BLUE, True, "right")
    for j, (group, (a, b)) in enumerate(r["macro_contacts"]["groups"].items()):
        y = 358 + j * 26
        rule(669, y, 799, y, SEA, 1.4)
        rule(936, y, 1066, y, BLUE, 1.4)
        txt(626, y + 4, a, 12, SEA)
        txt(1118, y + 4, b, 12, BLUE, False, "right")
        txt(
            866,
            y + 4,
            group + "   " + ["内科", "外科", "儿科", "影像", "检验", "药事", "治疗"][j],
            13,
            INK,
            True,
            "center",
        )
    para(
        54,
        574,
        505,
        "按现有墙厚和 0.1 m 网格，短边净长最多 7.4 m，另一边最多 13.3 m。两者相乘仅 98.42 ㎡。单独保留这组条件，求解器也判为不可行。",
        15,
        25,
    )
    para(
        612,
        574,
        510,
        "两个矩形共边的两端各能放一个同时贴接它们的矩形。仅内、外、儿三科就超过这两个位置。另有四组与主厅也要求双侧接入。",
        15,
        25,
    )
    box(53, 675, 1085, 90, ROSE)
    txt(69, 706, "结论仅适用于这版表达", 16, RUST, True)
    para(
        69,
        734,
        1034,
        "长联络廊本身不构成设计失败。应在保留共享回诊和工作侧联系时，让程序提前返回尺度冲突，并允许组团分段接入。单改主厅仍不能消除第二处矛盾。",
        14,
        21,
        INK,
        2,
    )
    c.showPage()


def last():
    head(
        6,
        "核验记录     /     真实运行",
        "两个先验均有读取回执，只有中型题形成可追溯的试排",
        "Lead 协调 Analyst、Topology、Layout。三题分别使用独立项目和检查点。表中步数包含一次冷启动与一次有复现证据的接口补测。",
    )
    for j, line in enumerate(
        [
            ["任务", "步数", "直连候选", "构思选择", "草稿", "整楼组织", "试排", "交付"],
            ["大型", "51 + 17", "90", "junction 提案", "r22", "未发布", "未调用", "无"],
            ["中型", "18 + 50", "48", "junction 发布", "r20", "r1", "r1 不可行", "无"],
            ["小型", "39 + 29", "20", "sequence 提案", "r17", "未发布", "未调用", "无"],
        ]
    ):
        y = 195 + j * 45
        if not j:
            box(53, y - 26, 1084, 39, INK)
        for x, s in zip([68, 182, 315, 440, 659, 773, 922, 1070], line):
            txt(x, y, s, 14, "#FFFFFF" if not j else INK, True)
        if j:
            rule(53, y + 15, 1137, y + 15)
    for j, (title, note) in enumerate(
        [
            (
                "先验的边界",
                "Frequency 给出直接联系的候选排序。Typology 提供连续公共段、双分支联络和多段联络三类案例摘要。模型自行选择并解释，未向模型提供样本平面或预批准拓扑。",
            ),
            (
                "补测为何发生",
                "首轮接口对有缺口的草稿隐藏发布工具，导致模型得到权限错误。只读复现后恢复校验入口。原库封存，副本沿用线程和剩余步数。Analyst 重发同题任务书，新版草稿重新起算。",
            ),
            (
                "哪里停下",
                "中型试排失败后，Layout 又把状态摘要当成工具调用并被拒绝。总预算用完，未形成下一版。大、小型均未交给 Layout。三题交付检查均因缺少有效平面而拒绝导出。",
            ),
            (
                "何时才能算交付",
                "下一步先允许模型表达组团、主干和接入策略，再批量校验科内布置。取得真实门窗、房间净面积与边界、全角色路径及柱网复核，并有同版交付回执后，才能判断建筑品质。",
            ),
        ]
    ):
        x = 53 + 559 * (j % 2)
        y = 410 + 150 * (j // 2)
        txt(x, y, title, 18, SEA, True)
        para(x, y + 32, 508, note, 14, 23, limit=5)
    rule(53, 693, 1137, 693)
    txt(
        53,
        729,
        "运行记录     /     tokease.cn     ·     deepseek-v4.1-flash-1214/bd3     ·     每题上限 68 步",
        14,
        INK,
        True,
    )
    txt(
        53,
        760,
        "本地证据     /     workspace/acceptance/05-1223/evidence.json     ·     项目版本、工具事件、提案、声明行程及冲突复核",
        13,
        MUTED,
    )
    c.showPage()


def render():
    global c, data, projects
    data = load(BATCH / "evidence.json")
    projects = {k: load(BATCH / k / "input.json")["project"] for k in ORDER}
    for f, v in [("sans", "msyh"), ("sansB", "msyhbd")]:
        fonts.registerFont(TTFont(f, "C:/Windows/Fonts/" + v + ".ttc", subfontIndex=0))
    output = BytesIO()
    c = Canvas(output, pagesize=(W, H), invariant=1)
    c.setTitle("05 三尺度真实任务 | 组织与试排核验")
    c.setAuthor("MediPlan")
    cover()
    cases()
    last()
    c.save()
    return output.getvalue()


if __name__ == "__main__":
    content = render()
    with (BATCH / (sys.argv[1] + ".pdf")).open("xb") as fp:
        fp.write(content)
