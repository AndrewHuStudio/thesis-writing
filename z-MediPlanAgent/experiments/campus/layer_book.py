"""Render audited 06 results. A failed commission gets its actual organization, never a sample plan."""

import sys
from pathlib import Path
from reportlab.lib.units import mm
from .layer_sheets import Sheets, NAVY, TEAL, GREY, RED, PURPLE, INK, MINT, LILAC, ICE
from .layer_run import BATCH, load
from .scale_run import local_env, offline
from layout_engine.programme_area import deviations
from layout_engine.validation import fingerprint, measure


def actual(label):
    f = BATCH / label
    project = load(f / "input.json")["project"]
    run = "cold" if label == "large" else "repair"
    success = f / "audit.json"
    receipt = load(success if success.exists() else f / (run + "-failure.json"))
    assert receipt["rooms"] == len(project["rooms"])
    assert receipt["intent"]["project"] == fingerprint(project)
    handoff = None
    if receipt["accepted"]:
        handoff = load(f / run / "handoff.json")
        floor = handoff["floor"]
        assert receipt["receipt"] == floor["delivery"]
        check = measure(project, floor["intent"], floor["plan"])
        assert not check["errors"] and fingerprint(check) == receipt["receipt"]["assessment_sha256"]
    return project, receipt, handoff


def compare(project, proof, scene):
    main = proof["intent"]["gates"]["main"]
    areas = scene["check"]["areas"]
    rows = deviations(project, areas, main)
    return dict(
        reference="programme-area/1",
        rooms=rows,
        other_net={k: area for k, area in areas.items() if k not in rows},
        applied="area_policy" in proof["intent"],
        geometry=proof["receipt"]["geometry_sha256"],
    )


SERVICES = dict(
    A="到达服务",
    B="内科",
    C="外科",
    D="儿科",
    E="妇科",
    G="影像",
    H="检验",
    J="药房",
    K="治疗",
    U="医护",
    W="后勤",
    Y="设备",
    Z="垂直交通",
)
ROLE = dict(staff="医护", logistics="补给", waste="污物")


class Book(Sheets):
    def note(self, x, y, width, title, body, col=TEAL, n=16):
        self.text(x, y, title, 20, col, "bd", limit=width)
        return self.paragraph(x, y + 37, width, body, n, 27)

    def clinic_check(self):
        p, proof, scene = actual("small")
        self.header(
            "诊所    /    分支如何服务到诊者",
            "原任务与实排净面积     ·     单位 ㎡     /     此版在调整面积口径前运行",
        )
        self.text(48, 174, "18 间功能房与主入口厅", 21, TEAL, "bd")
        rows = compare(p, proof, scene)["rooms"]
        for j, row in enumerate(
            [("空间", "功能", "策划", "实际净面积", "差额", "单元数")]
            + [
                (
                    k,
                    p["rooms"][k]["name"] if k in p["rooms"] else "到达厅",
                    str(r["target"]),
                    f'{r["actual"]:.1f}',
                    f'{r["difference"]:+.1f}',
                    str(r.get("count", r.get("occupants"))),
                )
                for k, r in rows.items()
            ]
        ):
            y = 226 + j * 39
            if j == 0:
                self.rect(47, y - 26, 757, 37, NAVY)
            if row[0] in ("B01", "ENTR"):
                self.rect(47, y - 25, 757, 37, MINT)
            for ix, (x, t) in enumerate(zip([60, 164, 440, 577, 681, 788], row)):
                self.text(
                    x, y, t, 15, INK if j else "#FFFFFF", "cn" if j else "bd", "left" if ix < 2 else "right"
                )
            self.line(47, y + 12, 804, y + 12)
        self.paragraph(
            48,
            1034,
            754,
            "单元数沿用原任务。综合候诊按座位计，到达厅按同时驻留人数计，其他为功能单元。面积满足原版口径，座位、设备和排队空间尚需验证。",
            14,
            24,
        )
        self.line(854, 161, 854, 1086)
        x = 905
        self.note(
            x,
            175,
            705,
            "建筑与组团",
            "Topology 选择分叉组织。到达厅服务分诊、挂号及卫生间。综合候诊 B01 直接分配两间全科诊室和随访，另一路经 DIAG 到采血、心电、治疗和换药。入口承担分流，缺少服务对象的 CLIN 支廊仍留在平面里。",
        )
        self.note(
            x,
            368,
            705,
            "先验与实际开口",
            "20 条直接连通候选中，模型保留 P9 和 P1，拒绝 P4 和 P17。B01 与随访 B05 的直门得到落实，B01 与入口之间仍隔着 WAIT。挂号 A02 对公众为服务窗口，工作人员从受控侧进入。筛选后没有新增的直门偏好。",
        )
        self.note(
            x,
            568,
            705,
            "局部修复改变了哪几间房",
            "第一种分组有 11 个求解单元，数次调整后仍留有内部空隙。第二种分组有 12 个单元，第四次整合发现两间诊室、心电和治疗之间留出 19.14 ㎡ 的封闭空隙。只调整 B02、B03、G03、K01，其他 14 间功能房保持原位，复核通过。",
        )
        self.note(
            x,
            766,
            705,
            "操作与安全边界",
            "清洁补给和污物路线没有共用室内节点。医护经过到达厅与候诊区，仍需和运营方确认是否可接受。更衣至工作间、清洁接收至医材库的建议直门未落实，均要借受控交通。",
            RED,
        )
        self.note(
            x,
            939,
            705,
            "交付经过",
            "冷启动在旋转候选索引处中断。保留原库，修复候选顺序后从原调用恢复。Layout 完成试排，Lead 选定同版方案，正式导出与独立复核一致。",
        )
        self.footer(
            "结构假设采用 7.8 m 参考柱距。局部调整发生在首张完整解形成之前，尚无从完整可行解出发的改进实验。"
        )

    def tree(self, i):
        """Draw parentage, not spatial coordinates."""
        layers = i["building"]["public"] + i["building"]["back"]
        nodes = {n["id"]: n for n in layers}

        def order(k, depth=0):
            yield k, depth
            for v in nodes:
                if i["parents"].get(v) == k:
                    yield from order(v, depth + 1)

        previous = {}
        items = list(order(i["gates"]["main"]))
        assert len(items) == len(layers)
        pitch = min(79, 800 / len(items))
        for j, (key, d) in enumerate(items):
            node = nodes[key]
            color = PURPLE if "gates" in node else TEAL
            fill = LILAC if color == PURPLE else MINT
            x = 60 + 68 * d
            y = 247 + j * pitch
            if key in i["parents"]:
                a, b = previous[i["parents"][key]]
                self.line(a + 24, b + 19, a + 24, y, color, 1.6)
                self.line(a + 24, y, x, y, color, 1.6)
            previous[key] = x, y
            self.rect(x, y - 19, 166, 38, fill)
            self.text(x + 83, y + 6, key, 16, color, "bd", "center", 153)
            label = "  /  ".join(u + " " + SERVICES[u] for u in node.get("services", []))
            if "gates" in node:
                label = "受控接入    " + "、".join(ROLE[t] for t in node["gates"])
            self.text(
                x + 188, y + 5, label or "未分配功能组", 16, NAVY if label else RED, "cn", limit=835 - x - 190
            )
        self.text(
            57,
            1062,
            "绿色为公共空间，紫色为受控交通。线段只表达父子联系，未推断方位和尺寸。",
            15,
            GREY,
            limit=795,
        )

    def medium(self):
        from .concept_metrics import routes

        p, r, _ = actual("medium")
        mid = load(BATCH / "medium/area-replay.json")
        assert mid["original_binding"] == r["intent"]["binding"] and not r["accepted"]
        row = mid["attempts"][-1]
        f = row["candidate"]
        ck = measure(p, f["intent"], f["plan"])
        assert not ck["errors"] and fingerprint(ck) == fingerprint(f["check"])
        assert all(d["id"] in ck["verified"] for d in f["plan"]["doors"])
        paths = routes(p, f["plan"], ck)
        assert len(paths) == 11 and all(len(paths[t["id"]]["legs"]) == len(t["stops"]) - 1 for t in p["trips"])
        scene = dict(floor=f, check=ck)
        self.header(
            "三科门诊    /    同一组织的离线复算",
            "46 间功能房     ·     M 场地     ·     A2 原幅 1∶275     ·     未经 Lead 选案",
        )
        self.text(50, 164, "北   ↑", 17, TEAL, "bd")
        self.text(1196, 164, "几何复核通过    /    正式交付 r0", 17, RED, "bd", "right")
        sc = 1000 * mm / 275
        self.sketch(p, scene, {}, 60, 188, sc)
        for j in range(2):
            self.rect(62 + j * 10 * sc, 1080, 10 * sc, 6, NAVY if not j else "#FFFFFF", NAVY)
        self.text(285, 1090, "20 m", 13, GREY)
        self.text(1194, 1092, "颜色和图例同第 1 页    /    房间净面积以 ㎡ 计", 14, GREY, "cn", "right")
        self.line(1226, 154, 1226, 1096)
        x = 1253
        self.note(
            x,
            176,
            371,
            "原方案保留了什么",
            "真实 Topology 发布的五条分支、受控接入、全部功能房、11 条行程以及 7.8 m 参考柱距均保留。原正式运行在整楼粗排阶段超时。",
            n=15,
        )
        self.note(
            x,
            380,
            370,
            "复算如何改变平面",
            "在相同种子与求解预算下，面积改为策划目标，详细试排加入柱网和邻接偏好。19 个单元得到局部解。整层围合修复的最后一次调整触及 12 间功能房。",
            n=15,
        )
        self.note(
            x,
            591,
            371,
            "建筑判断",
            "主厅集中分配三科、检查和治疗。前台与挂号隔开，药房在公共区一侧，补给药库在另一侧。模型使用的方位名称与落位有出入，图中按实际功能命名。",
            n=15,
        )
        self.note(
            x,
            814,
            367,
            "容量风险",
            "调剂室 J03 仅 11.54 ㎡。尚无设备表证明它能支撑 6 个取药工位。药库、内科工作间与后勤内廊也需要重新分配。",
            RED,
            n=15,
        )
        self.text(x, 1028, "建筑面积   2,452.83 ㎡     /     44 柱", 16, NAVY, "bd")
        self.text(x, 1066, "净面积       2,224.43 ㎡     /     67 处开口", 16, NAVY, "bd")
        self.footer(
            "仅供算法对照   /   真实组织 r1 的离线复算   ·   几何指纹 "
            + ck["plan_id"][:20]
            + "   ·   未写回正式方案库。"
        )
        self.header(
            "三科门诊    /    谁需要反复回到主厅",
            "同版离线复算     /     26 个患者目的地与 11 条任务行程通过程序复核",
        )
        for j, (trip, title, note) in enumerate(
            [
                (
                    "T05",
                    "儿科初诊、超声与取药",
                    "儿科至超声经主厅往返。回诊和观察后再经主厅到取药窗口。独立候诊没有消除跨区往返。",
                ),
                (
                    "T08",
                    "医护更衣、工作与治疗",
                    "内科工作间到诊室需经过主厅和内科候诊。护士站至治疗也绕经公共区，需复核洁净与通行管理。",
                ),
                (
                    "T10",
                    "物资接收与药库",
                    "清洁接收、医材库和药库均接补给段。运输停靠点可达，药库至调剂的内部配送还需另核。",
                ),
                (
                    "T11",
                    "采血及治疗污物收运",
                    "污物段单独接采血、治疗、暂存和污洗。本题洁物与污物行程不共用室内节点。",
                ),
            ]
        ):
            from .concept_atlas import ROUTES

            x = 49 + j % 2 * 806
            y = 168 + j // 2 * 466
            col = ROUTES[paths[trip]["role"]]
            self.text(x, y, title, 19, col, "bd")
            self.text(x + 742, y, trip, 15, col, "bd", "right")
            self.sketch(p, scene, dict(trips=paths), x + 8, y + 32, 4.42, False, trip)
            self.paragraph(x + 519, y + 72, 221, note, 15, 24)
            self.text(x + 519, y + 250, "关键停靠", 14, GREY, "bd")
            stops = next(t["stops"] for t in p["trips"] if t["id"] == trip)
            self.paragraph(x + 519, y + 279, 223, " → ".join(k for k in stops if k != "@"), 14, 23)
        self.footer(
            "离线复算   /   线段经实际室内开口和房间中心。小图标注关键停靠点，不能据此判断排队、担架通行或院感合规。"
        )

    def scale_study(self, label):
        p, r, _ = actual(label)
        med = label == "medium"
        org = r["intent"]
        self.header(
            "三科门诊    /    各科如何共享检查与治疗" if med else "综合门诊    /    从分叉调整为串联",
            ("真实组织 r1     /     46 间" if med else "真实组织 r2     /     88 间")
            + "     ·     正式交付未通过",
        )
        self.text(55, 177, "Topology 提交的整楼与组团关系", 20, TEAL, "bd")
        self.tree(org)
        self.line(875, 153, 875, 1088)
        x = 910
        if med:
            self.note(
                x,
                177,
                700,
                "五条分支如何分工",
                "主厅承担到达分流。内科单列，外科与取药共用一段，影像与检验共用一段，另设儿科和治疗两个分支。医护、清洁补给和污物也通过受控边接到同一个到达厅。",
            )
            self.note(
                x,
                358,
                700,
                "模型如何取舍先验",
                "在 48 条直接连通候选中，模型拒绝 P1 内外科候诊直连，倾向于 P12 儿科候诊接前厅、P2 内儿科候诊联系和 P16 影像候诊接前厅。脱敏案例提供分叉式借鉴。发布的关系仍把儿科与主厅之间隔了一段。",
            )
            self.note(
                x,
                565,
                700,
                "真实调用停在哪里",
                "首次提交触发主厅 ID 与入口代号冲突。修复后从原检查点恢复，模型纠正了候选编号。Layout 试排 19 和 20 个单元，两次均在粗排时限内未返回解。Analyst 回看时误取旧字段，任务随后中断。正式导出拒绝。",
                RED,
            )
            self.note(
                x,
                769,
                700,
                "离线对照能说明什么",
                "保留原构思与控制参数，把策划目标和操作余量分开，两种分组的粗排分别用时 18.1 和 17.3 秒。首组详细求解也通过了房间、实体开口和角色行程复核。对照显示约束表达影响搜索结果，无法据此判定原题无解。",
            )
            self.text(x, 1012, "原 Layout 工具回放用时 34.9 秒，后两页未计入真实交付。", 17, RED, "bd")
        else:
            self.note(
                x,
                177,
                700,
                "第一版    /    7.8 m 参考柱距",
                "模型以分叉式组织内外科、妇幼、医技与药房。A 与 Z 由主厅承担，另设了空的垂直交通联络厅。两个分组共试排 44.6 秒，均未在预算内得到整楼粗排。",
            )
            self.note(
                x,
                360,
                700,
                "第二版    /    8.0 m 参考柱距",
                "Layout 反馈后，模型将内外科移到医技下游，治疗也从医技分出，垂直交通独立分配。候诊改为静区。模型文字提到妇幼经治疗联络，提交的父子边却是妇幼直接接主厅。左图采用可计算的关系。",
            )
            self.note(
                x,
                557,
                700,
                "连续就诊的取舍",
                "90 条直接连通候选中，第二版倾向主厅与影像、采血联系，拒绝儿科与妇科候诊直连，也撤销了对内外科候诊直连的偏好。主厅同时接四个公共分支、三个受控段和前区组团，服务界面竞争仍在。",
            )
            self.note(
                x,
                757,
                700,
                "两版共四次整楼粗排均为 UNKNOWN",
                "每版各试两种分组。第二版用时 47.1 秒。全部 88 间已编译为接入约束，正式试排没有进入房间细化，未核实 15 条行程。Lead 主动停止，正式交付为零。",
                RED,
            )
            self.note(
                x,
                929,
                703,
                "离线复算如何走到下一页",
                "多房组团先用可旋转外包估算引导粗排。第二版 27 个单元完成局部试排，最后三处空隙靠三间房和一个联络段调整消除。柱跨冲突再调整 12 间房，原 Layout 工具回放用时 151.3 秒。未计入正式交付。",
                n=15,
            )
        self.footer(
            "组织图源自正式项目库   /   构思指纹 "
            + org["binding"][:20]
            + "   ·   层级、角色接入和部门分工可追溯。"
        )

    def general(self):
        from .concept_metrics import routes

        p, r, _ = actual("large")
        data = load(BATCH / "large/structure-r2-wall.json")
        assert data["binding"] == r["intent"]["binding"] and not r["accepted"]
        f = data["candidate"]
        ck = measure(p, f["intent"], f["plan"])
        assert not ck["errors"] and fingerprint(ck) == fingerprint(f["check"])
        assert all(d["id"] in ck["verified"] for d in f["plan"]["doors"])
        paths = routes(p, f["plan"], ck)
        assert len(paths) == 15 and all(len(paths[t["id"]]["legs"]) == len(t["stops"]) - 1 for t in p["trips"])
        scene = dict(floor=f, check=ck)
        self.header(
            "综合门诊    /    串联医技与四科门诊",
            "88 间功能房     ·     M 场地     ·     A2 原幅 1∶275     ·     离线复算",
        )
        self.text(50, 164, "北   ↑", 17, TEAL, "bd")
        self.text(1196, 164, "组织 r2    /    仅几何复核通过    /    未经 Lead 选案", 17, RED, "bd", "right")
        sc = 1000 * mm / 275
        self.sketch(p, scene, {}, 60, 188, sc)
        for j in range(2):
            self.rect(62 + j * 10 * sc, 1080, 10 * sc, 6, NAVY if not j else "#FFFFFF", NAVY)
        self.text(285, 1090, "20 m", 13, GREY)
        self.text(1194, 1092, "颜色和图例同第 1 页    /    房间净面积以 ㎡ 计", 14, GREY, "cn", "right")
        self.line(1226, 154, 1226, 1096)
        x = 1253
        self.note(
            x,
            176,
            371,
            "从主厅去哪里",
            "西向入口进入纵向主厅。向北进入医技检验街，西侧接影像和内外科，东侧接治疗。妇幼在主厅东侧另行分配，向南可去药房与垂直交通。",
            n=15,
        )
        self.note(
            x,
            386,
            370,
            "医技街的作用",
            "医技检验街同时承接内外科就诊、检查回诊和采血治疗。它作为公共分配空间有明确的服务范围。妇幼至影像要往返主厅，检查后回诊负担较大。",
            n=15,
        )
        self.note(
            x,
            600,
            368,
            "服务组仍被拆散",
            "取药等候与窗口分处药事街两端，调剂室 12.21 ㎡，药库 11.90 ㎡，相距较远。护士站、配液区远离治疗与输液。程序验证了指定行程，尚不能认定满足药事与护理功能。",
            RED,
            n=15,
        )
        self.note(
            x,
            834,
            368,
            "几何核对",
            "建筑面积 4,371.57 ㎡，净面积 3,993.91 ㎡。主厅策划 200 ㎡，实排 278.64 ㎡。共 75 根柱，最长相邻柱跨 8.60 m。122 处开口经复核。",
            n=15,
        )
        self.text(x, 1061, "离线候选     /     正式交付 r0", 17, RED, "bd")
        self.footer(
            "仅供算法对照   /   真实组织 r2 的离线复算    ·    几何指纹 "
            + ck["plan_id"][:20]
            + "    ·    设备、工位与床座均须进一步核对。"
        )
        self.header(
            "综合门诊    /    同一骨架上的不同使用者",
            "离线复算    /    15 条指定行程复核通过    ·    另核 55 个患者目的地",
        )
        for j, (trip, title, note) in enumerate(
            [
                (
                    "T03",
                    "外科初诊、CT 和回诊",
                    "挂号后经医技到外科，CT 设在影像组内部，回诊后再经主厅去取药。程序未落实候诊 G01 与 CT 的服务偏好。",
                ),
                (
                    "T10",
                    "医护由工作区到治疗区",
                    "工作区至诊室经过主厅和医技街。返程从治疗室借用污物段回主厅，程序权限允许，院感与日常管理风险需另核。",
                ),
                (
                    "T11",
                    "清洁补给到药库",
                    "清洁接收、医材库与药库经补给段串联。任务行程止于药库，无法证明调剂与取药配送合理。",
                ),
                (
                    "T12",
                    "治疗、采血与污物收运",
                    "污物从专用段接入治疗、采血和暂存。本条未经过污洗及污梯，未证明任务书中更完整的污物流程。",
                ),
            ]
        ):
            from .concept_atlas import ROUTES

            x = 49 + j % 2 * 806
            y = 168 + j // 2 * 466
            col = ROUTES[paths[trip]["role"]]
            self.text(x, y, title, 19, col, "bd")
            self.text(x + 742, y, trip, 15, col, "bd", "right")
            self.sketch(p, scene, dict(trips=paths), x + 8, y + 32, 4.42, False, trip)
            self.paragraph(x + 519, y + 70, 221, note, 15, 24)
            self.text(x + 519, y + 250, "关键停靠", 14, GREY, "bd")
            stops = next(t["stops"] for t in p["trips"] if t["id"] == trip)
            self.paragraph(x + 519, y + 279, 223, " → ".join(k for k in stops if k != "@"), 14, 23)
        self.footer(
            "离线复算   /   只核对指定室内行程。补给与污物流线在这些行程中不共用室内节点，医护与污物仍可能共段。"
        )

    def compare(self):
        self.header("从组织发布到平面交付", "同三题    /    两次试验均使用原场地、功能房表和必要行程")
        self.text(48, 177, "正式后端记录", 20, TEAL, "bd")
        rows = [
            ("委托", "05 最远阶段", "06 最远阶段", "06 正式导出", "请求 / 完成", "输入 + 输出 token", "运行秒数"),
            ("18 间社区诊所", "交通草稿 r17", "方案 r1", "通过", "15 / 15", "61,893 + 8,324", "155.4"),
            ("46 间三科组团", "试排 r1", "试排 r1", "拒绝", "29 / 28", "268,965 + 31,324", "277.8"),
            ("88 间综合门诊", "交通草稿 r22", "试排 r2", "拒绝", "24 / 23", "150,196 + 18,822", "248.4"),
        ]
        for n, row in enumerate(rows):
            y = 240 + n * 62
            self.rect(48, y - 39, 1583, 60, [NAVY, MINT, "#F2F5F6", "#F2F5F6"][n])
            for idx, (key, xx) in enumerate(zip(row, [68, 311, 552, 754, 970, 1187, 1599])):
                self.text(
                    xx,
                    y,
                    key,
                    17,
                    "#FFFFFF" if not n else RED if idx == 3 and n > 1 else NAVY,
                    "bd" if not n or idx == 3 else "cn",
                    "right" if idx == 6 else "left",
                )
        self.paragraph(
            51,
            494,
            1570,
            "05 三题均未交付。06 合计 68 次请求，66 次返回用量，含大型一次服务重试和中型一次中断。秒数为正式冷启动与同线程恢复的执行时间之和，不含诊断、离线复算和人工等待。服务未返回金额，未估算费用。",
            15,
            25,
        )
        self.note(
            50,
            619,
            715,
            "设计与求解的分工",
            "Lead 委托 Analyst 核定需求。Topology 查询脱敏案例组织规律与本地 Frequency 候选，发布主次公共空间、组团服务范围、角色接入和柱距。Layout 接受整楼构思后，再由程序分配授权通道、工作门和窗口。",
            n=16,
        )
        self.note(
            50,
            830,
            710,
            "求解顺序",
            "CP-SAT 先预留组团、接入界面和公共分配空间，最多四个线程并行试排组内房间。整层协调后按实际开口、柱位与行程复核。围合冲突先调邻近房间，必要时扩大到相邻单元或全层。已有可行方案上的持续改进尚未验证。",
            n=16,
        )
        self.note(
            895,
            619,
            714,
            "面积可以调整，容量仍须举证",
            "新口径保留原策划值、功能单元、设备余量和必要行程。候诊座位与通行带、站立到达人数用显式假设初筛。中型内科候诊由 55 调为 38.54 ㎡，27 席尚无家具布置证明。主厅从 69 增到 292.96 ㎡，诊间与工作区分配仍有失衡。",
        )
        self.note(
            895,
            830,
            714,
            "下一步先核实可用性",
            "优先核对调剂与储存工位、候诊与人员分流。大型还需把同时要求公共接入和后场接入的房间，转成可定位的分段界面反馈。当前公共层级为树，尚不能表达多环路与主动围院。未接入 Rhino。",
            RED,
        )
        self.footer(
            "真实请求仅发至 tokease.cn    /    deepseek-v4.1-flash-1214/bd3    ·    金额和未完成请求的服务端计费未知。"
        )


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    name = Path(sys.argv[1])
    book = Book(name)
    book.clinic()
    book.clinic_check()
    book.scale_study("medium")
    book.medium()
    book.scale_study("large")
    book.general()
    book.compare()
    book.pdf.save()
