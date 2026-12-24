"""Render the timing, clinical evidence and checked plans in the 08 atlas."""

import re, sys
from collections import Counter
from reportlab.lib.units import mm
from .concept_atlas import TEAL, NAVY, GREY, INK, MINT, RED, GOLD, ICE, LILAC, YELLOW, PURPLE, GATES
from .coop_sheets import Book, clip, LABELS, sources, LIGHT
from .coop_run import BATCH, load, local_env, offline, log
from tools.group_brief import STUDY
from layout_engine.validation import measure, fingerprint


class Report(Book):
    def trial(self, label, p, r, h):
        self.header(
            LABELS[label] + "   /   组团预留与试排反馈",
            "Layout    /    同尺度上北    /    仅显示宏观预留，不作完成平面",
        )
        context = r["requirements"][-1]["site"]
        for j, v in enumerate(r["revisions"]):
            x = 44 + j * 810
            src = v["sources"]["ground_organization"]
            n = v["study"]
            s = h[STUDY, n]
            self.tag(
                x,
                167,
                f"图谱 r{src}     →     试排 r{n}       /       种子 {v['seed']}       /       {v['seconds']:.1f} 秒",
            )
            rec = next((z for z in s["search"] if z["solver"]["coarse"].get("boxes")), None)
            if rec:
                q = rec["solver"]
                self.site(
                    context,
                    x,
                    183,
                    777,
                    506,
                    q["coarse"]["boxes"],
                    q["compiled"]["nodes"],
                    q["feedback"]["groups"],
                )
            else:
                self.site(context, x, 183, 777, 506)
                self.text(x + 388, 440, "没有已返回的组团预留解", 18, RED, "bd", "center")
            self.paragraph(x, 724, 760, "试排关注    " + clip(v["decision"], 96), 15, 25)
            y = 830
            for z in v["attempts"]:
                self.text(
                    x,
                    y,
                    f"分组 {z['variant']+1}    宏观 {z['macro']}    局部通过 {z['local_verified']}/{z['units']}    精排 {len(z['turns'])} 轮",
                    16,
                    NAVY,
                    "bd",
                    limit=759,
                )
                y += 33
            self.tag(x, 923, "受阻" if v["errors"] else "候选通过", RED if v["errors"] else TEAL)
            desc = learning(label, v, r)
            self.paragraph(x, 965, 749, desc, 16, 28)
        if len(r["revisions"]) == 1:
            self.tag(865, 165, "这一版走了哪些步骤")
            trace(self, r, 865, 216)
        self.footer(
            "绿色为公共骨架，紫色为工作与运输，蓝色为组团，红色为局部试排受阻。加号表示同组另有房间。未核定室外空地用途。"
        )

    def clinical(self, medium):
        p, r, h, path = medium
        self.header(
            "46 间   /   哪些工作关系真正落到了墙上",
            "同一委托    /    07 离线几何与 08 当次正式几何    /    按室内实际接触复核",
        )
        plan = load(path / "handoff.json")["floor"]["plan"]
        old = load(BATCH.parent / "07-1223/r5/comparison.json")["medium"]["after"]
        self.tag(44, 168, "药事与护理    /    同一平面局部放大")
        names = ["J01", "J02", "J03", "J04", "K04", "K05", "K06", "_nursing", "_prep"]
        bounds = [plan["boxes"][k] for k in names]
        x0 = min(b[0] for b in bounds)
        x1 = max(b[2] for b in bounds)
        y0 = min(b[1] for b in bounds)
        y1 = max(b[3] for b in bounds)
        sc = min(716 / (x1 - x0), 785 / (y1 - y0))

        def pos(x, y):
            return 414 + sc * (x - (x0 + x1) / 2), 603 + sc * ((y1 + y0) / 2 - y)

        for k, b in zip(names, bounds):
            x, y = pos(b[0], b[3])
            w = (b[2] - b[0]) * sc
            ht = (b[3] - b[1]) * sc
            colour = LILAC if k == "_prep" else MINT if k == "_nursing" else YELLOW if k == "J01" else ICE
            self.rect(x, y, w, ht, colour, NAVY, 2)
            title = (
                k + "  " + p["rooms"][k]["name"]
                if k in p["rooms"]
                else {"_prep": "药事工作通道", "_nursing": "科内分配"}[k]
            )
            self.text(x + w * 0.5, y + ht * 0.5 + 5, title, 17, NAVY, "bd", "center", w - 8)
        for d in plan["doors"]:
            if not {d["a"], d["b"]} <= set(names):
                continue
            x, y = pos(*d["point"])
            dx = d["axis"] * sc * d["width"] / 2
            dy = (1 - d["axis"]) * sc * d["width"] / 2
            self.line(x - dx, y - dy, x + dx, y + dy, "#FFFFFF", 9)
            self.line(
                x - dx,
                y - dy,
                x + dx,
                y + dy,
                GOLD if d["kind"] == "window" else PURPLE if "patient" not in d["roles"] else TEAL,
                5,
            )
        self.text(44, 1053, "仅画所选房间之间的实际开口。金色为患者服务窗，紫色为工作门。", 15, GREY)
        self.text(44, 1083, "局部白底处省略其他房间，完整室内外边界见正式平面。", 15, GREY)
        self.tag(827, 168, "对照两版实际墙面")
        for x, t in [(830, "操作关系"), (1083, "07 共墙"), (1235, "08 共墙"), (1401, "08 接口")]:
            self.text(x, 230, t, 16, GREY, "bd")
        for j, row in enumerate(r["revisions"][-1]["attempts"][-1]["operations"]["pairs"]):
            a, b = row["a"], row["b"]
            prev = sum(e["length"] for e in old["common_walls"] if {e["a"], e["b"]} == {a, b})
            y = 293 + j * 62
            self.text(830, y, p["rooms"][a]["name"] + " — " + p["rooms"][b]["name"], 16, INK, "bd")
            self.text(1083, y, f"{prev:.1f} m" if prev else "无", 16, GREY)
            self.text(1235, y, f"{row['shared']:.1f} m" if row["shared"] else "无", 16, TEAL, "bd")
            self.text(
                1401,
                y,
                (
                    "服务窗"
                    if "window" in row["openings"]
                    else "工作门" if "door" in row["openings"] else "同组，间接"
                ),
                16,
                INK,
            )
            self.line(827, y + 20, 1628, y + 20)
        self.tag(827, 706, "已成立与待证实的功能")
        self.paragraph(
            827,
            750,
            778,
            "调剂与取药的工作门由任务分析中的 work 关系生成。Topology 的 handover 只要求共墙。图中没有画药品传递窗。护士站与观察室共墙，有工作门，隔墙开窗和设备遮挡仍会影响观察。配液与护士站同组，经科内通道联系。",
            17,
            29,
        )
        self.tag(827, 920, "墙线细化没有被采用", RED)
        self.paragraph(
            827,
            964,
            779,
            "药事与护理所在的初解已通过整层检查。随后墙线调整在 H04、员工工作段与工作内廊间留下 0.16 ㎡未分配缝隙。程序舍弃该次细化，交付保留初解。",
            17,
            30,
        )
        self.footer("实测共墙包含开口段。临床设备、视线、保护与流程合理性需进一步核实。")

    def findings(self):
        self.header("谁做了决定，哪一层还需要改", "Lead 的发布依据    /    上下游一致性    /    下一步验证")
        self.tag(44, 175, "01    88 间   ·   反馈定位到组团，遗漏了具体服务权限", RED)
        self.paragraph(
            44,
            227,
            1530,
            "真实调度依次委托分析、拓扑和试排，首次失败后重回拓扑，再由 Layout 读取新版本。两轮都为 88 间生成完整接入图。两对设备控制共墙、药事交接共墙及独立收运已编入图谱。护理仍只有同组和就近偏好。没有完整几何，不能判断入口凹口是否消失，也无法验证机房操作面。",
            17,
            30,
        )
        self.paragraph(
            44,
            351,
            1530,
            "原工具对失败只给出组名、房号和高负荷接口，未传递后检失败的服务关系。修正后离线重放四次原始发布调用，88 间两版均提前返回 B01—B02、G01—G02、H01—H02，46、18 间的图谱和绑定保持一致。没有替模型改掉必须条件。",
            17,
            30,
        )
        self.line(44, 445, 1638, 445)
        for j, (label, title, select, fact) in enumerate(
            [
                (
                    "medium",
                    "02   46 间   /   工作链有所改善",
                    "Lead 选择唯一合格候选，认可三个分支与后场受控段，并保留对 WS 同时承担检查回诊和取药的担忧。儿科处置与观察间的直接门未落实，专项净空、视线和消防仍需验证。",
                    "P29 对应 A03 与主厅。正式图中是服务窗，患者不能穿行。P16、P17、P18 分别关联影像、采血和取药等候与主厅，实际都经 WS。",
                ),
                (
                    "small",
                    "03   18 间   /   公共层级仍过多",
                    "Lead 依据共用候诊、分支和实际行程选案，并保留老人随访可达性和医患交叉风险。核对实图，采血占 56.3 ㎡，诊室 1 约 12.4 ㎡。小团队的操作面积和候诊绕行仍需回看。",
                    "P5 对应挂号收费服务窗。模型拒绝用 P9 支持 B01—B05 直连，但候诊分配规则独立生成了 L16/B05。拒绝一项先验不会自动禁止同一功能联系。",
                ),
            ]
        ):
            x = 44 + 808 * j
            self.tag(x, 504, title)
            self.paragraph(x, 552, 741, select, 17, 30)
            self.paragraph(x, 719, 741, fact, 17, 30)
            src = load(BATCH / label / "ledger.json")
            self.text(
                x,
                849,
                "交付 r1     /     "
                + str(src["rooms"])
                + " 间     /     几何 "
                + src["receipt"]["geometry_sha256"][:16],
                14,
                GREY,
            )
        self.rect(44, 910, 1594, 174, LIGHT)
        self.tag(68, 951, "重点复核    /    模型解释和机器可执行的关系可能不同", RED)
        self.paragraph(
            68,
            1002,
            1528,
            "88 间 r2 将 P1 解释为 B01 与 S1 的邻接，实际编号对应 B01—C01。程序采用冻结候选表中的实体，无法仅凭说明文字证明模型正确理解了它。三题都选了组团式，尚未验证跨类型选择能力。下一次先核对服务强度与候选端点，再看入口、组织与操作是否成立。",
            16,
            28,
        )
        self.footer("每题只做一次真实冷启动。跨尺度结果包含前置检查修正的影响，不能视为同一版本的成功率估计。")

    def final(self, label, p, r, path, notes):
        scene = load(path / "handoff.json")
        plan = scene["floor"]["plan"]
        i = scene["floor"]["intent"]
        assert r["accepted"] and scene["floor"]["delivery"] == r["receipt"]
        ck = measure(p, i, plan)
        assert not ck["errors"] and fingerprint(ck) == r["receipt"]["assessment_sha256"]
        scale = 125 if label == "small" else 275
        sc = 1000 * mm / scale
        self.header(
            LABELS[label] + "   /   首层正式交付",
            f"图谱 r{r['versions']['ground_organization']}    /    试排 r{r['versions']['ground_study']}    /    A2 原幅 1∶{scale}",
        )
        self.sketch(p, scene, r, 65, 164, sc)
        self.text(69, 151, "北 ↑", 16, TEAL, "bd")
        self.line(1223, 143, 1223, 1094)
        self.tag(1249, 170, "入口与功能组织")
        self.paragraph(1249, 213, 371, notes[0], 16, 28)
        self.tag(1249, 442, "正式回执")
        main = r["intent"]["gates"]["main"]
        for j, (name, stat) in enumerate(
            [
                ("功能房", str(r["rooms_verified"]) + " 间"),
                ("建筑面积", f"{r['footprint']:.1f} ㎡"),
                ("净面积合计", f"{r['net']:.1f} ㎡"),
                ("门厅策划 / 实得", f"{p['brief']['lobby']} / {ck['areas'][main]:.1f} ㎡"),
                ("柱距参考", str(r["intent"]["building"]["pitch"]) + " m"),
                ("实际开口复核", str(len(r["trips"])) + " 条行程"),
            ]
        ):
            y = 485 + j * 37
            self.text(1249, y, name, 16, GREY)
            self.text(1624, y, stat, 16, NAVY, "bd", "right")
        self.tag(1249, 751, "仍需修改", RED)
        self.paragraph(1249, 793, 375, notes[1], 16, 28)
        self.text(1249, 1050, "同版几何指纹", 14, GREY)
        self.text(1249, 1081, r["receipt"]["geometry_sha256"][:26], 16, NAVY, "bd")
        for j in range(2):
            self.rect(66 + j * 5 * sc, 1070, 5 * sc, 7, NAVY if not j else "#FFFFFF", NAVY)
        self.text(80 + 10 * sc, 1079, "10 m", 13, GREY)
        for j, (name, col) in enumerate(
            [("公共", MINT), ("候诊", YELLOW), ("诊疗与服务", ICE), ("内部用房", "#E1E4E4"), ("受控交通", LILAC)]
        ):
            self.rect(433 + j * 148, 1067, 22, 15, col, INK)
            self.text(465 + j * 148, 1081, name, 14, INK)
        self.footer(
            "蓝色短线为患者可用开口，金色为窗口，紫色为工作开口，红色为出入口。深色小方点为程序校验柱位。"
        )

    def routes(self, label, p, r, path):
        self.header(
            LABELS[label] + "   /   按真实门表复核行程",
            "每类展示一条完整任务行程    /    路径至窗口止步    /    线段示意室内通行顺序",
        )
        scene = load(path / "handoff.json")
        hull = p["layout_site"]["boundary"]["polygon"]["exterior"]
        mx = max(t[0] for t in hull)
        my = max(t[1] for t in hull)
        sc = min(461 / mx, 372 / my)
        for j, (k, lab) in enumerate(
            [("patient", "患者"), ("staff", "医护"), ("logistics", "清洁补给"), ("waste", "污物")]
        ):
            trip, t = next((a, b) for a, b in r["trips"].items() if b["role"] == k)
            x = 54 + 804 * (j % 2)
            y = 160 + 478 * (j // 2)
            self.tag(x, y, lab + "   /   " + trip)
            self.sketch(p, scene, r, x + 14, y + 33, sc, False, trip)
            seq = [t["legs"][0][0]] + [leg[-1] for leg in t["legs"]]

            def name(z):
                if z.startswith("@"):
                    return GATES[z] + "口"
                a = z.strip("$")
                return a + " " + p["rooms"][a]["name"] + ("（窗）" if "$" in z else "")

            self.paragraph(x + 503, y + 56, 257, " → ".join(name(z) for z in seq), 15, 26)
        self.line(44, 584, 1638, 584)
        self.line(836, 145, 836, 1055)
        self.footer("仅表示任务行程在已核实门位间的路径，不包括家具避让、排队、洁净压差与室外车辆运行。")

    def faults(self, large):
        self.header(
            "88 间   /   为什么两次试排都停在科内",
            "原版工具反馈与独立离线复现分列    /    两个版本均未形成整层解",
        )
        r = large[1]
        self.tag(44, 172, "01    两版都采用了安静候诊")
        self.paragraph(
            44,
            220,
            728,
            "G01 与 G02 都通向影像单元的内部分配空间，B01 与 B02 也各有通往科内走道的门。患者能够退回走道再到诊室，但候诊本身没有分配权，不能满足被写成必须的局部服务语义。",
            18,
            31,
        )
        for j, (a, b, t) in enumerate(
            [
                ("G01  影像候诊", "G02  CT 机房", "影像组分配"),
                ("B01  内科候诊", "B02  内科诊室", "内科组分配"),
                ("H01  采血候诊", "H02  采血", "共享公共段"),
            ]
        ):
            y = 378 + j * 129
            self.line(148, y, 644, y, TEAL, 2.1)
            for x, n, co in [(45, a, YELLOW), (307, t, MINT), (571, b, ICE)]:
                self.rect(x, y - 28, 195, 56, co)
                self.text(x + 97, y + 6, n, 17, NAVY, "bd", "center")
            self.text(405, y + 57, "实际图谱允许经中间空间往返，候诊未授权中转", 14, GREY, "cn", "center")
        self.tag(44, 792, "02    出错关系的只读复现", RED)
        for j, q in enumerate(r["service_probe"]):
            self.text(
                44,
                845 + 44 * j,
                f"r{q['study']}    {q['unit']}    /    " + ", ".join(e for group in q["review"] for e in group),
                16,
                INK,
                limit=710,
            )
        self.paragraph(
            44, 1040, 731, "H01 与 H02 跨组。它们是新增前置检查识别的第三处风险，未到全楼实测。", 15, 26
        )
        self.tag(844, 172, "03    反馈在哪一步丢失")
        trace(self, r, 844, 218)
        self.tag(844, 790, "04    修复后的下一次协作")
        self.paragraph(
            844,
            840,
            754,
            "在发布图谱前，用正式检查器的必要条件对照带有患者权限的连接、候诊中转与服务窗口。发现矛盾时向 Topology 返回关系编号和两个房号。可以重新设计候诊分配，也可以让 Analyst 回查是否误把流程偏好写成必须。程序不替角色授权。",
            17,
            30,
        )
        self.paragraph(
            844,
            1020,
            754,
            "修复后没有再启动 88 间。入口策略、设备配对与药事交接仅有图谱证据，不能据此宣称入口形体已经改善。",
            16,
            27,
        )
        self.footer(
            "工具完成一次试排并写回诊断，也会产生成功的工具回执。是否可交付必须另看几何检查与 Lead 选案。"
        )


def trace(book, r, x, y):
    for j, row in enumerate(r["timeline"]):
        if not row["ok"] or row["tool"] in ("finish", "consult_access", "delegate"):
            continue
        tool = row["tool"]
        t = {
            "program_ground_floor": "写入任务",
            "organize_ground_floor": "发布图谱",
            "study_ground_floor": "试排核验",
            "select_ground_floor": "选案交付",
        }.get(tool, tool)
        book.text(x, y, f"{j+1:02}     {row['agent'].title()}", 16, GREY, "bd")
        book.text(x + 214, y, t + "   r" + str(row["revision"]), 17, NAVY, "bd")
        book.text(x + 690, y, f"{row['seconds']:.1f} 秒", 15, INK, "cn", "right")
        book.line(x, y + 16, x + 698, y + 16)
        y += 52
    book.paragraph(
        x,
        y + 15,
        696,
        (
            "工具返回的拒绝    " + "   ".join(f"{a} × {b}" for a, b in Counter(e[2] for e in r["errors"]).items())
            if r["errors"]
            else "无工具拒绝。"
        ),
        15,
        26,
    )
    book.paragraph(
        x,
        y + 98,
        710,
        "序号按事件账本排列。时间为本地工具执行时间。每轮试排可返回受阻报告，只有选案再导出才构成交付。",
        15,
        25,
    )


def learning(label, v, r):
    if label == "large":
        return (
            "影像和内科未通过局部后检。反馈列出了问题组与接口，但没有给出实际失败的服务关系。下一版将影像从 S3 移到 M2，四科改由 S2 接入。"
            if v["study"] == 1
            else "影像、内科仍未通过后检。前场策略及独立影像分支改变，候诊的分配权限没有改变。已停在第二次试排。"
        )
    if not v["errors"]:
        return "程序复核通过，Lead 同版选案。采用" + (
            "墙线细化结果。" if v["attempts"][-1]["refined"] else "原始可行几何，墙线细化未被采用。"
        )
    return clip(
        "  ".join(str(a["feedback"]["errors"]) + " " + a["feedback"]["advice"] for a in v["feedback"]), 167
    )


def main(name):
    if not re.fullmatch(r"book[0-9]+", name):
        raise ValueError(name)
    records = {l: sources(l) for l in LABELS}
    dst = BATCH / (name + ".pdf")
    q = Report(dst)
    q.first(records)
    q.prior()
    for label, (p, r, h, path) in records.items():
        q.analysis(label, p, r)
        for d in r["designs"]:
            q.topology(label, p, r, d)
        if r["revisions"]:
            q.trial(label, p, r, h)
        if label == "large":
            q.faults(records[label])
        if r["accepted"]:
            q.final(label, p, r, path, NOTES[label])
            q.routes(label, p, r, path)
            if label == "medium":
                q.clinical(records[label])
    q.rank_page()
    q.findings()
    q.close()
    log(f"{dst.name} 原图 {q.page} 页，仅以复核交付输出正式平面。")


NOTES = {
    "medium": (
        "西侧进入，内外科共享 WB，儿科独立接 WD，检查、药事和治疗合用 WS。护士站与观察有 3.5 m 共墙和工作门。调剂经内部工作门联系药库、取药。",
        "门厅实得约为策划值的 2.8 倍。污物廊紧贴入口南翼，污物口与南面来向横向错开约 77 m。室内行程通过也无法证明室外转运合理。医患仍共用主厅。",
    ),
    "small": (
        "北面进入，经到达厅与联络段到综合候诊段。检查和治疗各自分支。污物由西侧收运，东侧医护与补给分别接入。本题没有院内药房。",
        "门厅由策划 11 ㎡增至约 72 ㎡。预约患者需经 FOY、LOBBY、HALL 才到 B01。分配层级偏多。补给门偏向东北，仍需检查与公众到达的冲突。",
    ),
}

if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    main(sys.argv[1])
