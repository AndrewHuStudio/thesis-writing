"""Compose the Layout18 vector atlas from immutable, explicitly named experiment records."""

import pymupdf as pdf

from . import drawing_cases, plates, plates_models
from .drawing import ART, FOLDER, PDF, issued, plan_sheet, publish, read


class Atlas:
    def __init__(self, doc):
        self.doc = doc
        self.records = []

    def add(self, title, refs, **kwargs):
        print(len(self.doc), title, flush=True)
        self.records.append(dict(title=title, refs=refs, **kwargs))

    def plan(self, ref, section, title, note):
        self.add(title, [ref], detail=plan_sheet(self.doc, ref, section, title, note))

    def compare(self, items, title, section, note, **options):
        plates.comparison(self.doc, items, title, section, note, **options)
        self.add(title, [item[0] for item in items])

    def parts(self, items, title, section, note, **options):
        result = plates.pair(self.doc, items, title, section, note, **options)
        self.add(title, [item[0] for item in items], parts=result)

    def case(self, key, ref, predicate, title, label, note):
        result = drawing_cases.comparison(self.doc, key, ref, predicate, title, label, note)
        self.add(title, [ref], parts=[result])

    def journeys(self, items, title, section, note, outside=False):
        plates.journeys(self.doc, items, title, section, note, outside)
        self.add(title, [item[0] for item in items])

    def windows(self, items, title, section, note):
        result = plates.glazing(self.doc, items, title, section, note)
        self.add(title, [item[0] for item in items], windows=result)

    def predict(self, refs, dept, title, note):
        result = plates_models.prediction(self.doc, refs, dept, title, note)
        self.add(title, refs, parts=result)


def show(key):
    return "showcase/study-" + key


def arm(mode, task):
    return "ablation/" + mode + "-" + task


def part(*groups):
    return lambda room: room.get("part") in groups


def pharmacy(book):
    original, aligned = "baseline/original-Medium", "baseline/aligned-Medium"

    def stock(room):
        return room["id"] == "drugrail" or room.get("sector") == "store"

    book.parts(
        [
            (
                original,
                stock,
                "Layout17 原版    四间用房逐级收进",
                "进深极差 2.55 m，储存室内保留一根独立柱。",
            ),
            (aligned, stock, "Layout17 修正版    柱位移至墙交点", "总开间不变，重分开间后进深极差为零。"),
        ],
        "药房后场如何消除外墙台阶",
        "墙体与柱网",
        "图中尺寸为毫米。整排退进消失，代价是净面积重新分配。药品储存减少约 3.0 m²，弱电间增加约 2.7 m²。",
    )


def community(book):
    a, b = "pilot/full-Marked", "revision/full-Marked"
    old = read(FOLDER / "baseline/runs/aligned-Marked.json")
    if old["keys"] or not all("Frontage rescue" in t["issues"][0] for t in old["trials"]):
        raise ValueError("Historical failure changed")
    if old["request"] != issued(a)["request"] or issued(a)["request"] != issued(b)["request"]:
        raise ValueError("Community commissions differ")
    book.parts(
        [
            (
                a,
                part("west"),
                "首次排下急诊    放宽组团",
                "抢救与留观合计面宽 12.75 m。转运廊轴距 4.80 m。",
            ),
            (b, part("west"), "调整转运廊    加宽留观室", "面宽扩至 13.95 m。转运廊轴距缩至 3.60 m。"),
        ],
        "双入口社区地块    抢救与留观需要多少面宽",
        "已知失败复查",
        "Layout17 仅留 10.95 m，恰等于两间最小净宽之和，无法加墙。两张图均为 Layout18 试排，转运净空和推床转弯仍待核实。",
    )
    book.journeys(
        [(a, "急诊靠近东侧入口"), (b, "儿科和全科各设污物外门")],
        "室内污物路径缩短后，室外仍要绕行",
        "社区地块    /    版本间复查",
        "两条污物路线均避开室内公共区，却要在室外再走 67.6 和 119.7 m。急诊室内外合计由 92.3 增至 137.2 m。空心点为场地入口。",
        outside=True,
    )
    book.windows(
        [(a, "试排    诊区嵌在医技与药房之间"), (b, "再排    诊区分置大厅两端")],
        "两翼获得直接外窗，医技前的直廊变长",
        "社区地块    /    版本间复查",
        "儿科和全科各有两间诊室直接开窗，另外四间仍在内区。两轮程序设置不同，不能将变化归于单一机制。",
    )


def build(sections, target=PDF, folder=ART):
    with pdf.open() as doc:
        book = Atlas(doc)
        for section in sections:
            section(book)
        publish(doc, book.records, target, folder)


def introduction(book):
    a, b = "showcase/candidates/study-Medium-1", show("Medium")
    if issued(a)["request"] != issued(b)["request"] or issued(b)["index"] != 7:
        raise ValueError("Medium revision changed")
    book.plan(
        b,
        "五科综合医院",
        "儿科与骨科从门诊大厅分流",
        "首层设 14 间诊室。儿科候诊位于诊廊中段，骨科候诊靠近取药等候区。沿图上方延伸的公共服务廊仍偏长。",
    )
    book.journeys(
        [(a, "候选 01    初案"), (b, "候选 07    改选")],
        "调整骨科接入位置，缩短次入口绕行",
        "五科同题    /    方案内改选",
        "计入室外往返，患者平均行程从 219.01 降至 173.41 m。主入口接近仅缩短约 0.9 m，次入口约缩短 17.9 m。空心点为场地入口。",
        outside=True,
    )
    book.compare(
        [(a, "初案    两个诊区以不同方向接入"), (b, "改选    骨科转到次入口一侧")],
        "骨科接入位置改变后，医患共段缩短",
        "五科同题    /    方案内改选",
        "医患共段从 52.88 降至 43.41 m。两案仍各有 4 条医护路线穿过候诊区，最长直通段相同，交通占比略有增加。",
    )
    book.parts(
        [
            (b, part("儿科"), "儿科    候诊嵌入诊廊中部", "两段诊廊在候诊区衔接。"),
            (b, part("骨科"), "骨科    从候诊进入诊廊", "候诊靠近取药等候区，另设平行医护通道。"),
        ],
        "同为七间诊室，候诊位置不同",
        "五科同题    /    单元放大",
        "图中绿色门扇与滑门表示实际开口。两个诊区各有两间诊室直接面向候诊，后场仍采用相似的五间连续用房。",
    )


def precedents(book):
    book.case(
        "06",
        show("Medium"),
        part("儿科"),
        "儿科候诊与隔离等候",
        "五科方案    儿科",
        "生成方案将治疗和检查放入诊疗单元，仍缺少原图中的隔离等候与专门输液空间。门点只表达已有标注。",
    )
    book.case(
        "03",
        show("Regional"),
        part("骨科", "儿科"),
        "相邻诊区之间的内院与医护通道",
        "十三科方案    骨科与儿科",
        "生成方案将两组诊室并置，内部诊室的直接外窗受限。左图院落为原图标注范围，不能从这里推断对照方案的实测采光。",
    )
    book.case(
        "54",
        show("SlenderAuto"),
        part("全科"),
        "分散候诊与集中候诊",
        "仅给狭长用地    全科",
        "原图在转折处设置多个候诊室，两翼之间为空地。生成单元仍以一厅服务四间诊室，未复现原图的斜向分隔。",
    )
    pharmacy(book)

    def back(t):
        return t.get("part") == "儿科" and (t.get("sector") == "rear" or t["id"] == "儿科:rail")

    book.parts(
        [
            (
                "baseline/aligned-Medium",
                back,
                "Layout17 修正版    儿科后场",
                "清洁间、污物间与医护用房之间有 1.05 m 退进。",
            ),
            (show("Medium"), back, "Layout18    儿科后场", "整排进深对齐，开间随储物与办公要求变化。"),
        ],
        "从药房到诊区后场",
        "墙体与柱网",
        "两版同题，朝向和房间次序也有变化。仅对连续、可调且满足净宽和面积条件的后场试排共线外墙。",
    )


def campus(book):
    names = [
        (
            "Campus",
            "A    横向展开",
            "骨科与另外两科分居大厅两侧，最长直通段约 41 m。门诊次入口仍有较长的室外接近。",
        ),
        (
            "Campus-2",
            "B    诊疗翼紧邻大厅",
            "五个候选中室内往返最短。净物流与污物共用约 25.1 m 路径，仍有一条污物路线经过公共区。",
        ),
        (
            "Campus-3",
            "C    双院串联",
            "大厅与三处诊区之间留出两座约 81 m² 的内院。两侧回廊增加交通面积，庭院环境效益未作模拟。",
        ),
        (
            "Campus-4",
            "D    急诊与医技居中",
            "从两翼看中部的急诊与检查接驳。患者室内往返约 172 m，医护穿候诊路线增至 9 条。",
        ),
        (
            "Campus-5",
            "E    单院与转折",
            "内院约 121 m²。影像与住院联系分列两端，三处候诊区与门诊大厅的距离有差异。",
        ),
    ]
    book.compare(
        [("baseline/aligned-Campus", "Layout17    药房对齐版")]
        + [(show(k), label) for k, label, _ in names],
        "十科同址    首层三科的五种组织",
        "同一任务书    /    相同场地",
        "首层骨科、耳鼻喉科和全科各设八间诊室。A 为主选，B 至 E 为不同轮廓与公共交通网络下的备选。",
        cols=3,
    )
    for key, label, note in names:
        book.plan(show(key), "十科同址", "十科同址    " + label, note)
    book.journeys(
        [(show("Campus"), "A    横向展开"), (show("Campus-2"), "B    诊疗翼紧邻大厅")],
        "室内往返较短的方案，洁污共段更多",
        "十科同址    /    医疗流线",
        "下排分别绘出医护、净物流和污物路径。重叠路径存在遮盖，路线接触按几何交点和共段另行核对。",
    )


def sites(book):
    same = "五科任务    /    复杂边界"
    lots = [
        ("Slender", "狭长地块"),
        ("Elbow", "L 形地块"),
        ("Fork", "U 形地块"),
        ("Trap", "梯形地块"),
        ("Diagonal", "斜边地块"),
        ("Notch", "双侧凹口"),
        ("Polygon", "多边形地块"),
        ("Curve", "曲线地块"),
    ]
    items = [(show(k), label) for k, label in lots]
    book.compare(
        items[:4],
        "沿长边展开，或在地块缺口处折转",
        same,
        "用地和可建区分别以红线、绿线表示。四案均保留首层儿科与骨科各七间诊室，室外空地仍需深化设计。",
        site=True,
        shared=False,
    )
    book.compare(
        items[4:],
        "旋转局部轴网与分段退让",
        same,
        "斜边用地按局部轴网出图，北针保留原朝向。多边形与上页梯形方案同构，旋转对齐后轮廓差为零，主入口接近距离却从 12.7 增至 43.1 m。",
        site=True,
        shared=False,
    )
    book.plan(
        show("Notch"),
        same,
        "双侧凹口    诊区沿场地中部转折",
        "上侧诊区与下侧急诊通过中部医技联系。患者平均室内往返约 142 m，最长直通段降到 37 m 以内。",
    )
    book.plan(
        show("Diagonal"),
        same,
        "斜边用地    顺应长边的局部轴网",
        "按可建区的长向展开。图面上方两处诊区获得较多外墙，仍有一段约 78 m 的连续直通空间。",
    )
    book.plan(
        show("Slender"),
        same,
        "狭长地块    大厅偏向场地入口一侧",
        "将急诊与影像放在同一翼，检验与住院联系位于远端。纵向联系接近 78 m，仍需分段处理。",
    )
    book.compare(
        [
            (show("Elbow"), "南入口    退 5 m"),
            (show("Turn"), "改为西入口    退 5 m"),
            (show("Inset"), "南入口    退 8 m"),
        ],
        "固定 L 形红线，单独改变入口或退线",
        "单项改变    /    五科任务",
        "西侧入口使门诊大厅移向西侧。加深退线后，上侧急诊和住院联系顺着较窄地带排布。",
        cols=3,
        site=True,
    )
    book.compare(
        [
            (show("ElbowAuto"), "L 形    首层 10 间"),
            (show("CurveAuto"), "曲线    首层 10 间"),
            (show("SlenderAuto"), "狭长    首层 14 间"),
        ],
        "只给场地与入口，首层安排了多少诊室",
        "需求推定",
        "三案均按场地条件推算需求，仍需核实实际门诊量、科室与楼层分配。狭长地块推定的三个诊区详见下页。",
        cols=3,
        site=True,
        shared=False,
    )
    book.plan(
        show("SlenderAuto"),
        "需求推定",
        "狭长用地    三个诊区围绕公共交通展开",
        "推定首层全科四间、骨科四间、儿科六间。虽然与五科委托同为十四间诊室，服务对象与分组并不相同。",
    )


def scale(book):
    for key, title, note in [
        (
            "Small",
            "单科    社区门诊紧凑单元",
            "沿用 Layout16 小型单元，未启动关系重排。污物与净物流共段约 5.5 m，无法视为独立后勤系统。",
        ),
        (
            "Base",
            "两科    内科与眼科分翼接入",
            "内科候诊深入诊廊，眼科先经候诊再进入诊廊。医护路线仍有四条经过候诊区。",
        ),
        (
            "Large",
            "七科    诊区围绕门诊大厅布置",
            "首层骨科、全科各七间诊室。右侧急诊与影像成组，下方主门厅衔接挂号和取药。",
        ),
        (
            "Regional",
            "十三科    四个诊区共用首层医技",
            "首层 32 间诊室中，只有 7 间直接开窗。连续拼接压缩了可用外墙，单纯增加诊室数量难以维持环境品质。",
        ),
    ]:
        book.plan(show(key), "跨规模    /    明确任务书", title, note)


def knowledge(book):
    items = [
        (arm(mode, "Slender"), label)
        for mode, label in [
            ("rules", "几何与规则"),
            ("stats", "加入案例统计"),
            ("semantic", "再加分类与组织知识"),
            ("full", "完整方法"),
        ]
    ]
    book.compare(
        items,
        "狭长地块    四组知识条件的同题试排",
        "消融对照    /    相同候选预算",
        "统计组室内往返较短，但有一条污物路线经过公共区。完整方法降低了交通占比，最长直通段却接近 78 m。",
        cols=4,
    )
    book.windows(
        [items[0], items[3]],
        "狭长地块    直接开窗与长直廊的取舍",
        "消融对照    /    环境条件",
        "仅规则组和统计组均无直接开窗诊室。分类与组织知识组和完整方法各有 10 间直接开窗，仍有 4 间内区诊室。",
    )
    models = [
        (arm(k, "Medium"), label)
        for k, label in [
            ("semantic", "分类与组织知识"),
            ("frequency", "加入 Frequency"),
        ]
    ]
    book.journeys(
        models,
        "五科同题    计入全部门诊出入口的往返",
        "消融对照    /    模型参与",
        "门诊主外门的接近距离有所增加。计入其他门诊入口与室内行程后，患者平均总行程从 243.71 降至 169.67 m。",
        outside=True,
    )
    book.windows(
        models,
        "五科同题    更短的行程牺牲了哪些外窗",
        "消融对照    /    模型参与",
        "加入 Frequency 后直接开窗的诊室从 10 间减至 1 间。候选预算和种子相同，这一例的路径收益不能代表整体建筑质量。",
    )
    book.predict(
        [arm(mode, "Elbow") for mode in ("frequency", "mlp", "gcn")],
        "儿科",
        "L 形地块    比较模型候选与实际开口",
        "三个模型的筛后候选数量不同。标记只表明平面已有相应开口，不能据此判定模型导致了开门。",
    )
    book.parts(
        [
            (arm("frequency", "Campus"), part("全科"), "仅首个可行方案    全科", "候诊贴近公共通道。"),
            (arm("full", "Campus"), part("全科"), "局部调整后    全科", "候诊后移，诊室分接前后两段诊廊。"),
        ],
        "十科消融    保留整体位置，重排候诊",
        "消融对照    /    有无改案",
        "三处诊区联动调整后，医护穿候诊路线从 5 条降至 4 条，患者平均总行程增加 1.49 m。图示为其中的全科。",
    )


def held(book):
    ref = "holdout/full-94"
    title = "留出案例    按真实诊组规模重新组织候诊"
    result = drawing_cases.holdout(book.doc, ref, title)
    book.add(title, [ref], parts=[result])
    book.plan(
        ref,
        "独立验证    /    94",
        "三组诊室如何共用门诊大厅",
        "将三组诊室布置在大厅周边，仍有 10 条医护路线经过候诊区。仅由诊室数量构造委托，原项目科室和上下楼关系未迁移。",
    )
    book.parts(
        [
            ("holdout/semantic-94", part("诊组3"), "分类与组织知识", "两间诊室均直接面向候诊。"),
            (ref, part("诊组3"), "完整方法", "两间诊室后移至诊廊两侧。"),
        ],
        "第三诊组    两间诊室后移，一间获得外窗",
        "独立验证    /    94",
        "图示第三诊组。整个首层直接开窗的诊室从 6 间增至 7 间，医护穿候诊路线从 8 条增至 10 条，患者室内往返增加 4.13 m。",
    )


def final_community(book):
    community(book)
    a, b = issued("revision/full-Marked"), issued(show("Marked"))
    if any(a["plan"][k] != b["plan"][k] for k in ["rooms", "doors", "walls", "grid", "windows"]):
        raise ValueError("Recheck community geometry")
    book.plan(
        show("Marked"),
        "社区地块    /    双入口复验",
        "重新组织急诊与两处门诊后场",
        "扩大候选预算后方案的房间与外门位置未再改变。室外急诊、医护和污物路线仍共用东侧场地入口，需要继续复核。",
    )


if __name__ == "__main__":
    build([introduction, precedents, campus, sites, scale, knowledge, held, final_community])
