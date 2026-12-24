"""Assemble locally recorded evidence. No search or model calls."""

import sys
import json
from pathlib import Path
from reportlab.lib.colors import HexColor
from core.workspace import ACCEPTANCE
from tools.organization_examples import ROOT, SPINES
from .concept_audit import plans, load
from .concept_atlas import Atlas, TEAL, INK, NAVY, GREY, RED, HEIGHT, GOLD, PURPLE, ROUTES

NOTES = {
    "compact23a": (
        "集中大厅  /  专科与检查共用大厅北端",
        [
            "西侧进厅后，分诊向南，候梯口靠近入口。",
            "专科、检查开口并列在厅的北端，儿科接入",
            "影像候检以东。分流点集中，回诊也要回厅。",
            "儿科、妇科各两间诊室经本科诊廊接入。",
        ],
    ),
    "compact23b": (
        "集中大厅  /  两翼从入口厅两端展开",
        [
            "专科廊靠西侧入口，检查廊从厅东北端向北。",
            "初诊与候梯沿南缘展开。影像较早到达，",
            "采血和儿科在检查廊深处。跨科回诊仍穿厅。",
            "内科和外科各两间诊室改由诊廊分配。",
        ],
    ),
    "compact53a": (
        "集中大厅  /  从同一大厅分向三类目的地",
        [
            "内外科候诊隔廊相望，妇科位于专科廊北端。",
            "大厅东接检查区，儿科与采血先于影像到达。",
            "由检查回专科需再经大厅，容易与初诊相遇。",
            "药房在治疗分配区，取药后可由大厅退出。",
        ],
    ),
    "axial53a": (
        "医院街  /  专科沿街布置，东端转入医技区",
        [
            "西侧入厅，分诊、候梯和治疗分设两侧。",
            "街北侧依次接内科、门诊服务、妇科和外科。",
            "外科患者在街东端转向影像，检查后原路回诊。",
            "内科往返采血需跨过数个专科入口。",
        ],
    ),
    "perimeter23a": (
        "庭院组团  /  两路绕院，在检查区会合",
        [
            "入口厅在院北，专科在院东，治疗在院西。",
            "院南的检查廊双向接入，患者回诊无需折返",
            "大厅。儿科、影像和采血的患者入口集中在",
            "检查廊东端，院边中段的服务界面仍少。",
        ],
    ),
    "perimeter53a": (
        "庭院组团  /  专科在西，影像与采血隔廊",
        [
            "入口厅在院南，专科廊经院西向北延续。",
            "影像与采血分列院北检查廊两侧，儿科靠东。",
            "候诊前的公共空间同时承接检查和回诊。",
            "外科与儿科各两间诊室经诊廊接入。",
        ],
    ),
    "perimeter53b": (
        "庭院组团  /  检查、回诊和取药各有去向",
        [
            "大厅向北到专科，向东到治疗候药。两条路",
            "在院北接入检查廊，内外科隔专科廊相望。",
            "儿科与采血隔廊，影像在东。外科复诊后，",
            "可经院北到药房，也可回大厅。",
        ],
    ),
}


def heading(book, x, y, title, lines, width=468):
    book.text(x, y, title, 19, TEAL, "bd", limit=width)
    for j, line in enumerate(lines):
        book.text(x, y + 34 + 26 * j, line, 15, INK, limit=width)


def overview(b, data):
    b.header("从门诊大厅出发，检查后怎样回诊？", "同场地   /   同任务   /   同种子 53   ·   三种公共组织")
    b.text(
        45, 162, "三种方案都把初诊分诊、门诊交通核和治疗候药接入入口厅。关键差异在于谁来分配到检查区的人流。", 19
    )
    for i, (k, title, subtitle, lines) in enumerate(
        [
            (
                "compact53a",
                "01    集中大厅",
                "大厅直接分配",
                [
                    "初诊、专科、检查与治疗都从大厅直接进入。",
                    "去向集中、容易识别。外科往返影像都经过",
                    "大厅，初诊和回诊可能在此交汇。",
                ],
            ),
            (
                "axial53a",
                "02    医院街",
                "沿街分配，街端转接",
                [
                    "沿街依次服务候诊与复诊，检查区在东端。",
                    "外科接近转接点。内科在西端，往返采血",
                    "需经过多个候诊入口，宜核对高峰相遇。",
                ],
            ),
            (
                "perimeter53b",
                "03    庭院组团",
                "两翼汇合，围院成环",
                [
                    "专科、治疗分居院落两侧，均可到达检查区。",
                    "患者可以从检查区直接回专科，也可从另一",
                    "侧到取药等候。院落本身不开放穿行。",
                ],
            ),
        ]
    ):
        x = 45 + i * 540
        b.text(x, 225, title, 22, NAVY, "bd")
        b.plan(data[k], x, 261, 4.42, services=True)
        line_y = 686
        b.line(x, line_y, x + 488, line_y)
        heading(b, x, line_y + 42, subtitle, lines)
        b.text(x, 881, "外科诊室至 CT 的公共空间顺序", 13, GREY)
        b.text(x, 915, ["专科 → 大厅 → 检查", "专科街 → 检查", "专科 → 院北检查廊"][i], 18, NAVY, "bd")
        b.text(x, 954, "候选  " + k + "    /    " + data[k]["summary"]["plan_id"][:12], 13, GREY)
    b.rect(44, 992, 1594, 95, "#EEF5F3")
    b.text(64, 1030, "先看医院街与庭院组团", 18, TEAL, "bd")
    b.text(
        64,
        1063,
        "前者能看见沿街服务的先后次序，后者提供不同的回诊和取药方向。两者均需继续解决医护经候诊、洁污共用后勤空间的问题。",
        16,
    )
    b.footer(
        "图中浅绿为主要公共空间，淡黄为候诊，淡紫为后勤。首层按同一比例绘制，北向上。三张均为研究者给定组织意图的离线结果。"
    )


def examples(b):
    b.header("真实案例中的医疗街，沿途分别服务谁？", "三份首层标注   /   研究者索引的公共空间子图")
    b.text(44, 162, "这些标注用于本轮方案复盘。标注中的连通关系没有说明谁能穿行，也不能证明存在实体门。", 18)
    rows = [
        (
            "嘉兴市第一医院",
            "大厅接连续医疗主街",
            [
                "S258 连接首段 S259，后续由 S260 接至 S276。",
                "前段分向放射患者通道和急诊，后段联系行政区",
                "与院区服务中心。大厅另接候药和电梯厅。",
                "读图要点是街段上的去向变化和沿院分配。",
            ],
        ),
        (
            "鹿邑县第一人民医院",
            "双街分工，中部互通",
            [
                "S209 分向西街 S063 和东街 S064。两街经",
                "S066 再联络，西接 EICU 通道，东接影像登记",
                "与等候厅。中段联络使两侧之间多一种走法。",
                "复盘环路时，应核对联络处究竟服务哪些人。",
            ],
        ),
        (
            "深圳大学学府医院",
            "多段街道连接不同专科",
            [
                "S151 接北部西段 S049、东段 S051 及南段",
                "S235。西段接药房，东段接急诊，南段分向",
                "儿科与体检，并联系多处竖向交通。",
                "判断分段价值时，应看各段的接入对象。",
            ],
        ),
    ]
    for i, idx in enumerate(SPINES):
        x = 45 + 540 * i
        j = load(next(ROOT.glob(idx + "_*")) / "annotation.json")
        obj = j["image"]
        size = min(486 / obj["width"], 450 / obj["height"])
        ox = x + (486 - obj["width"] * size) / 2
        oy = 259 + (450 - obj["height"] * size) / 2
        b.text(x, 220, idx + "    " + rows[i][0], 20, NAVY, "bd")
        important = SPINES[idx]
        for n in sorted(j["spaces"], key=lambda n: n["id"] in important):
            colour = (
                "#E2EAED"
                if n["type"] not in ("landscape", "courtyard", "vertical_core")
                else PURPLE if n["type"] == "vertical_core" else "#B8D89B"
            )
            if n["id"] in important:
                colour = GOLD if n["id"] == important[0] else TEAL
            path = b.pdf.beginPath()
            for a, (px, py) in enumerate(n["polygon_px"]):
                (path.lineTo if a else path.moveTo)(ox + size * px, HEIGHT - oy - size * py)
            path.close()
            b.pdf.setFillColor(HexColor(colour))
            b.pdf.setStrokeColor(HexColor("#FFFFFF"))
            b.pdf.setLineWidth(0.55)
            b.pdf.drawPath(path, stroke=1, fill=1)
        heading(b, x, 774, rows[i][1], rows[i][2], 498)
    for i, (text, colour) in enumerate(
        [("入口大厅", GOLD), ("选取的街段与联络", TEAL), ("交通核", PURPLE), ("庭院或绿化", "#B8D89B")]
    ):
        b.rect(47 + 290 * i, 973, 22, 15, colour)
        b.text(78 + 290 * i, 987, text, 14, GREY)
    b.text(
        45,
        1051,
        "应用到 M 时，先核对初诊、专科、检查与取药之间的分配次序。原例中的急诊、住院和行政联系不能直接移植。",
        17,
        INK,
        "bd",
    )
    b.footer(
        "据《标注试样》02、06、09 的 annotation.json 重绘。原图坐标各自等比缩放，图间无统一公制比例。轮廓仅按已有标注显示。"
    )


def baseline(b, data):
    b.header("03A 对照  /  两种检查接入方式如何影响回诊", "同种子 23   ·   旧平面只读复核")
    for i, (k, title, lines) in enumerate(
        [
            (
                "B23",
                "乙    经专科分配到检查",
                [
                    "内科患者从本科候诊出发，经专科分配到采血，再原路回诊。",
                    "诊区与检查有直接联络，公众从门厅到检查也须经过专科。",
                ],
            ),
            (
                "C23",
                "丙    从大厅直达检查",
                [
                    "内科与检查之间改经大厅。首次去检查的方向更直接，",
                    "从诊区回检查的患者却与初诊和挂号人流再次相遇。",
                ],
            ),
        ]
    ):
        x = 46 + i * 812
        b.text(x, 181, title, 21, NAVY, "bd")
        b.plan(data[k], x, 224, 6.95, trips=["T01"])
        heading(b, x, 870, "内科初诊行程  T01", lines, 735)
    b.text(
        44,
        1014,
        "04 仍沿用原委托的房表、医疗服务和入口。新增的选择包括科内是否经诊廊接入、后场怎样联系药房，以及是否围院成环。",
        16,
    )
    b.text(
        44,
        1064,
        "蓝线经过已验证的门及服务窗，按房间中心和门前点示意，起止于建筑入口。它不代表实测步行轨迹。",
        15,
        GREY,
    )
    b.footer("基线取 03A 封存的乙 23 和丙 23。新生方案未使用旧坐标、候选或人工指定的平面位置。")


def journeys(b, data):
    row = data["perimeter53b"]
    b.header("同一座楼，四类人怎样使用？", "庭院组团   /   53 b   ·   从实际门表复算")
    traces = [
        ("T03", "外科初诊", ["经分诊、挂号到外科。", "CT 后原路回诊，取药可", "沿院北转向治疗一侧。"]),
        ("T10", "医护", ["由北口更衣进专科区。", "从内科工作间到诊室", "仍须借道内科候诊。"]),
        ("T11", "清洁补给", ["从南侧补给口到清洁", "接收和医材库。再沿", "后勤联系到药房后场。"]),
        ("T12", "污物外运", ["治疗、采血与污物暂存", "共用后勤联系。与补给", "入口分开，室内仍交汇。"]),
    ]
    for i, (key, title, lines) in enumerate(traces):
        x = 45 + 812 * (i % 2)
        y = 177 + 466 * (i // 2)
        detail = row["summary"]["itineraries"][key]
        colour = ROUTES[detail["role"]]
        b.plan(row, x, y, 4.62, trips=[key])
        b.text(x + 536, y + 72, title, 20, colour, "bd")
        b.text(x + 536, y + 105, key, 14, GREY)
        for j, line in enumerate(lines):
            b.text(x + 536, y + 151 + 28 * j, line, 15, INK)
        b.line(x + 536, y + 237, x + 730, y + 237, colour, 2)
        b.text(
            x + 536,
            y + 270,
            f'{dict(T03="复诊后再取药", T10="工作与候诊交叠", T11="清洁入库后再分配", T12="三处污物汇入一条通道")[key]}',
            13,
            GREY,
        )
    b.footer(
        "线条示意各行程经过的实际开口和空间中心。往返重叠段只显示一次。检查了角色通行，未评价拥堵、转运净空与时段分流。"
    )


def failed(b, root):
    path = root / "matrix/axial23"
    trial = load(path / "trial-1-4.json")
    candidates = [trial["initial"]] + [r["review"] for r in trial["repairs"] if r.get("review")]
    r = min(candidates, key=lambda t: t.get("enclosure", {}).get("unassigned_m2", 1e9))
    (gap,) = r["gaps"]
    row = dict(intent=load(path / "intent-1.json")["intent"], plan=r["plan"] | dict(columns=[]))
    b.header("医院街 23  /  未完成的科室边界", "失败证据   ·   第 2 组科内关系   /   第 5 轮")
    b.text(45, 164, "以下为未验收的试排，不能作为建筑方案交付。", 18, RED, "bd")
    scale = 8.4
    b.plan(row, 44, 224, scale)
    x, y, u, v = gap["bounds"]
    b.rect(44 + x * scale, 224 + (85 - v) * scale, (u - x) * scale, (v - y) * scale, RED)
    b.line(44 + u * scale, 224 + (85 - v) * scale, 1020, 335, RED, 1.4)
    heading(
        b,
        1037,
        263,
        "四个界面留下未分配区",
        [
            "门诊大厅和专科街与药事咨询 J05、设备机房 Y01",
            "相遇。修订后仍有 4.2 × 1.5 米未分配空间。",
            "该处未预留庭院，净宽也无法形成合格院落。",
        ],
        550,
    )
    heading(
        b,
        1037,
        498,
        "同一意图的不同结果",
        [
            "种子 53 沿街分配到各科，并转接检查回诊。",
            "种子 23 两组科内接入选择已用尽十轮搜索。",
            "部分轮次在预算内没有取得位置，不能据此断定",
            "医院街与场地矛盾。此图尚未进入最终布柱和复核。",
        ],
        550,
    )
    heading(
        b,
        1037,
        758,
        "怎样读这次差异",
        [
            "即使公共联系相同，科室次序、开口朝向和诊廊",
            "选择也会变化。两个种子只说明观察到的差异。",
            "同一个方案出现多个可行结果，不增加成功格数。",
        ],
        550,
    )
    b.footer("红色区域为本次留下的最小未分配区。围合检查未通过的几何不进入角色路径、柱网质量与方案选择比较。")


def export(root, output):
    metrics = load(root / "metrics.json")["facts"]
    data = dict(plans(root))
    for k, row in data.items():
        row["summary"] = metrics[k]
    b = Atlas(output)
    overview(b, data)
    examples(b)
    baseline(b, data)
    for key, (title, notes) in NOTES.items():
        row = data[key]
        b.sheet(row, title, f'{key}    /    科内关系 {row["phase"]+1}    ·    协调轮次 {row["turn"]+1}', notes)
    journeys(b, data)
    failed(b, root)
    b.close()


if __name__ == "__main__":
    export(ACCEPTANCE / sys.argv[1], Path(sys.argv[2]))
