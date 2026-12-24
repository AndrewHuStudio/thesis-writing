"""Only rendered evidence from the local 09 run ledgers. No historical plan geometry."""

import sys
from pathlib import Path
from .concept_atlas import TEAL, NAVY, GREY, INK, RED
from .campaign09 import BATCH, load
from .cards09 import data
from .quality09 import quality
from tools.group_brief import ORG, STUDY
from .case_sheets09 import CaseSheets, tag, case


class Portfolio(CaseSheets):
    def opening(self, records, statement):
        real = [d for d in records if not d["replay"]]
        accepted = [d for d in real if d["r"]["accepted"]]
        self.header("三份委托从自主策划到平面生成", "0 床诊所    /    300 床与 800 床综合医院门诊首层")
        self.text(44, 195, "从功能需求开始，逐版核对到达、就诊与收运", 28, NAVY, "bd")
        self.paragraph(44, 248, 1500, statement, 20, 32)
        self.line(44, 339, 1638, 339, TEAL, 1.4)
        xx = (50, 132, 443, 622, 791, 1049, 1260, 1458)
        for x, t in zip(
            xx, ["轮次", "模拟委托", "输入来源", "策划房间", "组织提案", "试排版本", "模型请求", "结果"]
        ):
            self.text(x, 383, t, 16, TEAL, "bd")
        for j, d in enumerate(records):
            y = 430 + min(65, 505 / max(1, len(records) - 1)) * j
            r = d["r"]
            vals = [
                str(j + 1).zfill(2),
                d["p"]["commission"],
                "离线复算" if d["replay"] else "真实 " + d["label"][-1],
                str(len(d["p"].get("rooms", {}))) if d["b"] else "未发布",
                tag(d["o"]),
                (
                    str(r["versions"].get(STUDY, 0))
                    if not d["replay"]
                    else (
                        "提案" if d["s"]["intent"].get("proposal") else "组织 r" + str(d["s"]["sources"][ORG])
                    )
                ),
                str(r["requests"]) if not d["replay"] else "0",
                d["status"],
            ]
            for x, tx in zip(xx, vals):
                self.text(
                    x,
                    y,
                    tx,
                    17,
                    INK if x != 1458 else TEAL if d["plan"] else RED,
                    "bd" if x in (132, 1458) else "cn",
                    limit=178 if x != 132 else 280,
                )
            self.line(44, y + 20, 1638, y + 20)
        self.label(44, 987, "读取方法")
        self.paragraph(
            44,
            1031,
            750,
            "按轮次先看分区与入口。带房名、净面积、实门与柱位的是通过后台复核的几何。预排色块只代表容量预留。正式选案另需 Lead 发布及 handoff 一致。",
            16,
            25,
        )
        self.paragraph(
            850,
            1031,
            766,
            f"共 {len(real)} 次真实启动，{sum(d['r']['requests']for d in real)} 次模型请求。{len(accepted)} 次正式选案。模拟任务自动采用 Analyst 策划，仅供概念设计研究，不代表业主确认、工程合规或医疗工艺批准。",
            16,
            25,
        )
        self.footer("每个真实项目使用独立数据库及检查点。模型仅读取匿名任务与本版交接资料。")

    def research(self):
        self.header("如何把建筑构思交给求解器", "七项核对    /    本地标注与公开研究")
        x = 44
        rows = [
            (
                "01   从业务估计房间",
                "Analyst 依据本层分工、峰时到诊量与周转假设确定房间数量、面积区间和工位，另交患者行程。词表限定可识别的功能，额外配套是模拟假设。",
            ),
            (
                "02   从公共骨架到组团",
                "Topology 比较公共空间类型，自选接入节点、服务范围与主次层级。求解器同时预留支路、界面与组团，局部分批试排。没有强制庭院或预制坐标。",
            ),
            (
                "03   从室外方向到实门",
                "以场地侧向和入口点为条件，核查墙上门位、同侧入口顺序与公众到达区的污物隔离。横向允许偏移与入口避让是研究筛查假设。",
            ),
            (
                "04   从同组到实际使用",
                "候诊要能到达对应诊疗室。操作共墙、护理观察、药品交接、窗口领取与人员穿行各自核验。共墙不能代替视线与设备防护。",
            ),
            (
                "05   先验的适用范围",
                "Frequency 给出带原始端点的候选及分数。Topology 可拒绝。只给选中的联系加软偏好，实际授权来自业务策略和必要行程。",
            ),
            (
                "06   谁承担失败修正",
                "Layout 保留组团、接入关系、支撑冲突及未解决余隙。Lead 可退回 Topology 重新分配。若数量或停留假设有误，需要 Analyst 复核。",
            ),
            (
                "07   出图后的专业判断",
                "后端核查所有房间、实门与行程、柱网、边界和围合。图面仍要判断公共层级、使用尺度、工作联系与室外意图，长走廊本身不构成失败。",
            ),
        ]
        for j, (k, v) in enumerate(rows):
            y = 178 + j * 132
            self.label(x, y, k, 760)
            self.paragraph(x, y + 37, 730, v, 16, 25)
        self.label(861, 178, "本地标注归纳    /    六类组织特征")
        rules = load(BATCH / "large/1/preflight.json")["prior"]["typology"]
        for j, (k, v) in enumerate(rules.items()):
            y = 238 + 70 * j
            self.text(863, y, v["name"], 17, NAVY, "bd")
            self.text(1025, y, f"{v['matched']} / {v['train']}", 16, GREY, "bd")
            self.text(1146, y, v["rule"], 15, INK, limit=474)
            self.line(865, y + 22, 1627, y + 22)
        self.paragraph(
            865,
            676,
            765,
            "公共子图特征可重叠。图谱可以借鉴入口分流、共享候检与后场的组织方式。庭廊意向当前仅可比较，尚未接入专门留院求解。",
            16,
            25,
        )
        self.label(861, 794, "研究依据与实现边界")
        self.paragraph(
            864,
            836,
            752,
            "TU Delft 医院分层规划研究把分区与路径放在同一网格中处理。本轮借鉴其分层协同思想，将来向、界面和支撑条件前移。Graph2Plan 以布局图和边界共同驱动设计，本轮沿用既有 CP-SAT 和候选方案库，未复现论文的训练网络。",
            16,
            25,
        )
        self.paragraph(
            864,
            1000,
            752,
            "诊所治疗、处置与观察参考普通诊所标准。设备清单与专科净空未知，尺寸假设不能作为规范条文。链接与核验范围见 README。",
            15,
            24,
        )
        self.footer("本地训练集仅作组织观察。每个房间由本题提案产生，全楼几何从该版关系图开始。")

    def compare(self, d):
        s = d["s"]
        before = d["z"]["initial"]["plan"]
        after = d["plan"]
        common = [k for k in d["p"]["rooms"] if before["boxes"][k] == after["boxes"][k]]
        if before == after:
            return
        self.header(
            (
                "局部提案的前后变化"
                if s.get("replay", {}).get("type") in ("branch", "receive", "unit")
                else "同一方案的前后变化"
            ),
            case(d),
        )
        local = s.get("replay", {}).get("type") in ("branch", "receive", "unit")
        isgate = "before" in s.get("replay", {})
        self.label(
            45,
            181,
            (
                "原布局   /   补给门偏移超出筛查带"
                if isgate
                else "局部调整前" if local else "组团拼合后   /   形体协调前"
            ),
            740,
        )
        self.label(
            858,
            181,
            "同墙局部调整后" if isgate else "局部调整后   /   非正式方案" if local else "墙线协调与复核后",
            740,
        )
        self.draw(d, 30, 221, 789, 614, simple=True, initial=before)
        self.draw(d, 847, 221, 789, 614, simple=True)
        self.line(45, 863, 1638, 863)
        self.label(45, 908, "变更范围")
        self.label(855, 908, "保留问题")
        adjustment = s.get("replay", {}).get("type")
        if adjustment == "branch":
            desc = "仅重新安排治疗和换药三间房。原先每间直接接入主治疗廊，局部提案让三间共用次级分配。换药后门仍直通污物侧，患者无通行权限。"
            comment = "新增的患者分配支路仍需拓扑确认。该项没有解决采血与标本交接的分离或药库面积不足。"
        elif adjustment == "unit":
            desc = "固定其他房间，仅调整调剂、药库、配液、护士站、标本接收和检验的位置或尺寸。重新求解柱位和门位，复核要求不变。"
            comment = "药库与检验的作业面改善。护士站相邻输液和配液，观察室仍需经护理分配空间到达。标本交接仍跨楼层公共段。"
        elif adjustment == "receive":
            desc = "仅移动标本接收室。员工交接原经检查治疗段、候诊、主厅与医护段，本次通过专用工作门抵达。对外仍为受控员工入口，位置已改变。"
            comment = "原先由东侧医护段进入的策略需重新确认。实际员工通行门没有承担专用标本窗的工艺证明。"
        elif isgate:
            old = s["replay"]["before"]["gates"]["logistics"]
            new = s["replay"]["after"]["gates"]["logistics"]
            desc = f"南侧补给点的横坐标为 {old['anchor'][0]:.2f} m。入口由 {old['door'][0]} m 沿同一墙移动到 {new['door'][0]} m，横向偏移由 {old['lateral']} m 变为 {new['lateral']} m。平面尺度下难以辨别这 0.1 m。{len(common)} 间房和所有柱位保持原状。"
            comment = "来向筛查通过，仍需推演实际转运车辆到门口的路径。药品储存和调剂净面积偏低，护理站与观察的可见性也没有得到证明。"
        else:
            desc = f"两幅图来自同一版真实房表与图谱。共 {len(common)} 间房的四条边位置完全不变，其余房间经墙线与结构支撑调整。入口及服务范围仍受原方案约束。"
            comment = "完整几何仅说明房间及门位可容纳。门厅能否从室外直接识别，患者是否易找二次候诊，标本交接与补给路线是否相互干扰，仍需检查。"
        self.paragraph(45, 959, 733, desc, 17, 28)
        self.paragraph(855, 959, 733, comment, 17, 28)
        self.footer("沿用同一场地来向，预览按各自包围盒等比缩放。后图的实测尺寸、路线与版本见相邻页。")

    def results(self, rows):
        self.header("三种规模的平面与使用判断", "离线概念方案    /    均未正式选案")
        for j, (k, h, context) in enumerate(
            [
                (
                    13,
                    "诊所    /    标本交接调整",
                    "北向前场分开两侧功能。全科候诊在西翼，医护在东翼。原案的采血与接收跨区。局部提案把接收移到采血旁，改用受控工作门。仍需复核前场可识别性与感控。",
                ),
                (
                    12,
                    "中型    /    三科与共享医技",
                    "西侧主入口连接综合候诊与三科分诊，东侧医技和护理分开。护士站面积偏小，检验室和采血仍分在楼层两端。第 10 轮保留了工作空间更充足的对照。",
                ),
                (
                    11,
                    "大型    /    治疗支路调整",
                    "西侧到达后按专科分流，南侧集中过渡至检查和取药，东侧形成护理操作区。两对机控房与护理观察均共墙。换药独立收运，药库和标本交接仍需调整。",
                ),
            ]
        ):
            d = rows[k - 1]
            x = 44 + 538 * j
            self.label(x, 182, h, 510)
            self.text(
                x,
                223,
                f"第 {k} 轮     {len(d['p']['rooms'])} 间     {d['t']['check']['footprint']:,.1f} ㎡",
                16,
                NAVY,
                "bd",
            )
            self.draw(d, x - 21, 278, 550, 415, simple=True)
            self.paragraph(x, 758, 484, context, 17, 29)
            self.text(
                x,
                990,
                "需上游确认局部图谱" if d["s"]["intent"].get("proposal") else "同图谱从零复算",
                17,
                TEAL,
                "bd",
            )
        self.footer("三图分别等比缩放。完整标注、柱位、实际行程和逐间清单见对应轮次。")

    def closing(self, rows):
        self.header("怎样判断这次进展", "接口核验与下一轮条件")
        self.label(45, 180, "在本机重新执行的交接函数", 750)
        self.paragraph(
            45,
            228,
            739,
            "正式启动的六份历史记录均没有可交付楼层。此处取各题一份原图谱的离线重算结果，使用临时内存数据调用真实选案校验和交接读取函数，逐项核对组织版本、策划房表、几何与测量摘要。没有再次调用模型，没有写入项目库。",
            17,
            29,
        )
        for j, (label, key) in enumerate(
            [("small/2", "direct01.json"), ("medium/2", "direct01.json"), ("large/2", "elastic01.json")]
        ):
            audit = load(BATCH / label / ("contract-" + key))
            assert audit["status"] == "in-memory contract passed" and not audit["formal"]
            y = 413 + j * 80
            self.text(46, y, label + "    /    组织 r" + str(audit["organization"]), 17, NAVY, "bd")
            self.text(301, y, audit["geometry"][:20], 16, GREY)
            self.text(620, y, "内存校验通过", 16, TEAL, "bd")
            self.line(46, y + 23, 778, y + 23)
        self.label(45, 660, "先验实际起了什么作用", 740)
        self.paragraph(
            45,
            707,
            735,
            "六类特征提供了备选，最终组织全部落在组团式。候选分数进入首轮精排，不能推断后续成功的局部修复由分数造成。诊所首轮加权与等权都限时未解。大型第 2 版首个分组的两组位置完全相同，均未通过围合。",
            17,
            29,
        )
        self.label(852, 180, "哪些问题需要交回设计团队")
        for j, (name, note) in enumerate(
            [
                (
                    "Analyst    /    容量与诊疗工艺",
                    "三题的自拟数量并不随病床数等比例增长。中型规划 86 间，大型 80 间。到诊量、楼层分工、工位周转、设备型号与药品储量需要专业确认。",
                ),
                (
                    "Topology    /    多尺度与标本交接",
                    "比较独立后场、组团内收样和受控标本转运，明确哪些站点必须同组。新增的诊所交接门和大型次级分配须先交回上游，不能作为真实智能体批准。",
                ),
                (
                    "Layout    /    墙线与双侧接入",
                    "首版通过几何复核后，程序仍应报告双侧牵制、缺少护理邻面、药品作业压力和公共穿越。局部提案已离线复核，尚未由模型触发。",
                ),
                (
                    "Lead    /    正式交付",
                    "保留原两版上限。后续获得新授权后，需要从空库真实复测，观察是否根据上述证据调整组织并完成选案和交接。当前尚不具备工程交付或插件验收依据。",
                ),
            ]
        ):
            y = 249 + j * 205
            self.text(853, y, name, 19, NAVY, "bd")
            self.paragraph(854, y + 47, 742, note, 17, 29)
        self.footer("所有图面均为匿名模拟研究。完整运行记录、版本及未通过的尝试存于本机 09-1224。")

    def staff_page(self, chosen):
        self.header("从采血到标本接收，员工实际走哪条路", "补充复核    /    核对原有门位，没有增开通道")
        for j, d in enumerate(chosen):
            x = 45 + j * 535
            k = d["replay"]
            raw = load(BATCH / d["label"] / ("contract-" + k))
            obs = raw["supplemental_staff"]
            pt = obs["标本交接"]
            self.label(x, 177, d["p"]["commission"], 500)
            if "points" in pt:
                self.draw(d, x, 212, 492, 390, path=pt)
            self.text(x, 648, "员工到访路径", 17, NAVY, "bd")
            for z, (name, line) in enumerate(obs.items()):
                yy = 703 + z * 106
                if "legs" not in line:
                    self.text(x, yy, name + " 未连通", 15, RED, "bd")
                    continue
                cross = line["crosses_public"]
                self.text(
                    x,
                    yy,
                    name + "    /    " + ("跨公共段" if cross else "未经整层公共段"),
                    16,
                    RED if cross else TEAL,
                    "bd",
                )
                pts = line["legs"][0] + [k for leg in line["legs"][1:] for k in leg[1:]]
                self.paragraph(x, yy + 30, 492, " → ".join(pts), 14, 22)
        self.line(45, 1029, 1638, 1029)
        self.paragraph(
            45,
            1073,
            1530,
            "只按已核验的医护权限，在连续两个工作站之间寻找房间路径。图中标本交接跨越公众空间时，应由策划和拓扑重新确认后场服务范围。员工能到达不代表标本运输条件、安全和护理视线已获证实。",
            16,
            25,
        )
        self.footer("原始任务行程与此页的专项复核分别保存。路径是门位示意，不模拟人员排队、车辆或推床。")


def build(path, records, summary):
    book = Portfolio(Path(path))
    rows = [data(*item["key"].split(":")) for item in records]
    for d in rows:
        if d["s"].get("intent", {}).get("proposal"):
            d["status"] = "局部提案待确认"
        elif d["replay"] == "work01.json":
            d["status"] = "局部复算通过"
    book.opening(rows, summary)
    book.results(rows)
    book.research()
    for i, (d, item) in enumerate(zip(rows, records), 1):
        book.study(d, i, item["diagnosis"], item["response"])
        if d["plan"]:
            d["q"] = quality(d)
            book.drawing(d)
            if "initial" in d["z"]:
                book.compare(d)
            book.journeys(d)
            book.table(d)
        if d["s"] and not d["replay"]:
            book.sessions(d)
        if d["o"] and not d["replay"]:
            book.priorities(d)
    book.staff_page(
        [
            data("small/2", "direct01.json"),
            data("medium/2", "direct01.json"),
            data("large/2", "elastic01.json"),
        ]
    )
    book.closing(rows)
    book.pdf.save()


if __name__ == "__main__":
    manifest = load(BATCH / "atlas-final.json")
    if Path(sys.argv[1]).exists():
        raise FileExistsError(sys.argv[1])
    build(sys.argv[1], manifest["records"], manifest["summary"])
