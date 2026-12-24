"""Render verified plans and paired views, with a common transform for each comparison."""

import json
import sys
from math import ceil
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from shapely import Polygon, box, union_all

from experiments.spatial.drawing import (
    INK,
    LINE,
    MUTED,
    PAPER,
    PATHS,
    RED,
    TEAL,
    H,
    Sheet,
    W,
    space_title,
)
from tools.group_brief import STUDY

from .results import DATA, alternate_walks, evaluate, study, trio

NAMES = {"L": "大型综合门诊", "M": "中型片区门诊", "S": "小型社区门诊"}
BLUE = "#34558B"


class Atlas(Sheet):
    number = "03"
    method = "拓扑与几何协同生成"
    historical = False

    def panel(self, roles):
        super().panel(roles)
        if roles:
            return
        cols = self.info["proof"]["columns"]
        y = 805 - min(126, 26 * len(self.tags))
        self.label(
            1284,
            y - 516,
            f"主厅净面积 {self.info['check']['clear']['$hall']:.1f} ㎡    柱位 {cols['count']} 处    门柱冲突 {len(cols['door_hits'])} 处",
            10,
            INK,
        )
        self.label(1284, y - 536, "蓝色虚线为增设的受控工作门。柱位仅作方案参考。", 10, MUTED)

    def geometry(self, analysis):
        super().geometry(analysis)
        for d in self.info["plan"]["doors"]:
            if (
                d["kind"] == "staff"
                and d["a"] in self.info["org"].get("work_doors", {})
                and d["b"] != self.info["plan"]["access"][d["a"]]
            ):
                x, y = self.xy(*d["point"])
                span = d["width"] * self.sc / 2
                dx, dy = (0, span) if d["axis"] == 0 else (span, 0)
                self.line((x - dx, y - dy), (x + dx, y + dy), BLUE, 2.1, [2, 1])

    def title(self, k, name, note):
        self.page += 1
        self.rect(44, H - 94, 64, 62, TEAL)
        self.label(76, H - 79, k, 35, PAPER, True, "center")
        self.label(130, H - 60, name, 25, INK, True)
        self.label(130, H - 87, note, 12, MUTED, limit=1130)
        self.label(W - 48, H - 56, "MediPlan   /   " + self.number, 18, TEAL, True, "right")
        self.label(W - 48, H - 85, self.method + "     ·     配对复核", 12, MUTED, False, "right")
        self.line((44, H - 115), (W - 48, H - 115), INK, 1)

    def footer(self, ratio, group):
        self.line((44, 79), (W - 48, 79), LINE)
        self.label(48, 43, f"A2     1 ∶ {ratio}      正北向上   ↑", 12, INK, True)
        self.label(
            422, 43, "轴线几何    " + "    /    ".join(x["check"]["plan_id"][:14] for x in group), 11, MUTED
        )
        self.label(1550, 43, "同一坐标与比例，未改动原始几何", 11, TEAL, True, "right")
        self.label(W - 48, 43, f"{self.page:02d}", 15, INK, True, "right")
        self.c.showPage()

    def frame(self, x, info, bounds, caption, sub, color, ratio, path=None):
        self.info = info
        self.sc = mm * 1000 / ratio
        a, b, c, d = bounds
        self.ox = x + 384 - self.sc * (a + c) / 2
        self.oy = 681 - self.sc * (b + d) / 2
        self.label(x, 1022, caption, 20, color, True)
        self.label(x + 762, 1022, sub, 13, INK, True, "right", 460)
        self.rect(x, 375, 768, 618, "#F6F8F8", LINE, 1)
        self.c.saveState()
        clip = self.c.beginPath()
        clip.rect(x + 1, 376, 766, 616)
        self.c.clipPath(clip, stroke=0, fill=0)
        self.label_viewport = (x, 375, x + 768, 993) if not path else None
        self.geometry(bool(path))
        self.label_viewport = None
        if path:
            col = PATHS[path["role"]][0]
            self.c.saveState()
            self.c.setStrokeAlpha(0.85)
            self.poly(path["points"], col, 2.7)
            self.c.restoreState()
            for num, stop in enumerate(path["stops"][1:-1], 1):
                r = info["plan"]["boxes"][stop]
                self.tag(*self.xy((r[0] + r[2]) / 2, (r[1] + r[3]) / 2), num, col, 6.5)
            self.tag(*self.xy(*path["points"][0]), "门", col, 8)
        else:
            for region in info["proof"]["boundary"]["voids"]:
                poly = self.c.beginPath()
                for ring in [region["outline"], *region["holes"]]:
                    poly.moveTo(*self.xy(*ring[0]))
                    for point in ring[1:]:
                        poly.lineTo(*self.xy(*point))
                    poly.close()
                self.c.setFillColor(HexColor("#D95336"))
                self.c.drawPath(poly, fill=1, stroke=0)
        self.c.restoreState()

    def line_items(self, x, rows):
        for i, (name, val) in enumerate(rows):
            y = 316 - i * 36
            self.label(x, y, name, 13, MUTED)
            self.label(x + 756, y, val, 14, INK, True, "right", 464)
            self.line((x, y - 11), (x + 758, y - 11), LINE, 0.5)

    def boundary(self, k, a, b, regions, location, note):
        changed = [key for key, r in a["plan"]["boxes"].items() if b["plan"]["boxes"][key] != r]
        original = union_all([Polygon(r["outline"], r["holes"]) for r in regions])
        focus = (
            original
            if regions
            else union_all([box(*q["plan"]["boxes"][key]) for key in changed for q in (a, b)])
        )
        x, y, u, v = focus.bounds
        if k == "L" and regions and "SPINE" in regions[0]["spaces"]:
            # Include the service unit to the left as well as the entire street frontage.
            x = min(x, a["plan"]["boxes"]["W5"][0])
            y += 10
            v += 10
        margin = max(6, (u - x) * 0.32)
        ratio = ceil(max((u - x + margin) * mm * 1000 / 760, (v - y + margin) * mm * 1000 / 610) / 5) * 5
        self.title(
            k,
            NAMES[k] + "    /    " + location,
            (
                "红色为识别到的余隙。左右图在同一块原始区域内复算未覆盖面积。"
                if regions
                else "按相邻空间实际共墙端点复核。小于 0.60 m 的端点偏差记为短错台。"
            )
            + "下表统计全楼，最终选案延续了右图的房间边界。",
        )
        for col, q, title, color in [(46, a, "A    初排局部", RED), (867, b, "B    联合调整后", TEAL)]:
            bd = q["proof"]["boundary"]
            occupied = union_all([box(*r) for r in q["plan"]["boxes"].values()])
            sub = (
                f"原区域剩余 {original.difference(occupied).area:.2f} ㎡"
                if regions
                else f"短错台 {len(bd['short_steps'])} 处"
            )
            # Keep unrelated pockets out of the highlight. Never alter room outlines.
            marked = q
            if q is a:
                marked = q | {"proof": q["proof"] | {"boundary": bd | {"voids": regions}}}
            self.frame(
                col,
                marked,
                (x, y, u, v),
                title,
                sub,
                color,
                ratio,
            )
            self.line_items(
                col,
                [
                    (
                        "外墙外扩后未归属空腔",
                        f"{len(bd['wall_cavities_m2'])} 处    /    {sum(bd['wall_cavities_m2']):.2f} ㎡",
                    ),
                    ("共墙轴线总长（含洞口）", f"{bd['shared_m']:.1f} m"),
                    (
                        "轴线余隙合计   /   短错台",
                        f"{bd['unassigned_m2']:.2f} ㎡    /    {len(bd['short_steps'])} 处",
                    ),
                    ("任务净面积合计", f"{q['check']['net']:.2f} ㎡"),
                    ("全楼交通面积占比", f"{q['check']['traffic_ratio']:.2%}"),
                ],
            )
        self.label(
            46,
            111,
            note,
            15,
            TEAL,
            True,
            limit=1490,
        )
        self.footer(ratio, [a, b])

    def use(self, k, b, c, left, right, note, role=None):
        self.title(
            k,
            NAMES[k] + "    /    同一任务的实际通行",
            note + "   /   蓝色虚线表示增设的受控工作门，圆点表示停靠顺序。",
        )

        def wait(x, r):
            return sorted({key for key in r["cells"] if x["p"]["rooms"].get(key, {}).get("kind") == "hall"})

        pairs = [
            (r, s)
            for r, s in zip(b["routes"], c["routes"], strict=True)
            if r["role"] in ((role,) if role else ("staff", "logistics", "waste"))
        ]
        first, last = max(
            pairs,
            key=lambda rs: (
                bool(wait(b, rs[0])) != bool(wait(c, rs[1])),
                abs(rs[0]["indoor"] - rs[1]["indoor"]),
                bool(wait(b, rs[0])),
            ),
        )
        assert first["id"] == last["id"]
        bounds = union_all([box(*r) for x in [b, c] for r in x["plan"]["boxes"].values()]).bounds
        a, l, d, u = bounds
        ratio = ceil(max((d - a + 5) * mm * 1000 / 755, (u - l + 5) * mm * 1000 / 606) / 5) * 5
        for col, x, title, r, color in [
            (46, b, left, first, BLUE),
            (867, c, right, last, TEAL),
        ]:
            sub = f"{PATHS[r['role']][1]}    {r['id']}    /    {r['indoor']:.2f} m"
            self.frame(col, x, bounds, title, sub, color, ratio, r)
            m = x["proof"]["movement"]
            self.line_items(
                col,
                [
                    ("图示行程经过的候诊空间", "、".join(wait(x, r)) or "无"),
                    ("全部穿候诊工作任务", f"{len(m['through_wait'])} 条"),
                    (
                        "污物与物资共段路线对数   /   去重长度",
                        f"{m['shared_pairs']} 对    /    {m['shared_unique_m']:.2f} m",
                    ),
                    (
                        "污物与患者交叉路线对数   /   按对计交点",
                        f"{m['waste_patient_pairs']} 对    /    {m['waste_patient_points']} 个",
                    ),
                    (
                        "患者室内全程均值   /   最长",
                        f"{x['metrics']['patient_m']:.2f} m    /    {x['usage']['journeys']['patient']['max']:.2f} m",
                    ),
                ],
            )
        self.label(
            46,
            115,
            "图示任务    "
            + "   →   ".join(
                "实际门位" if t == "@" else t + "  " + c["plan"]["names"][t] for t in last["stops"]
            ),
            13,
            TEAL,
            True,
            limit=1490,
        )
        self.footer(ratio, [b, c])

    def bypass(self, k, b, c):
        self.title(
            k,
            NAMES[k] + "    /    工作门能否绕开候诊",
            "离线复核。同一张 C6 实验图、同一项工作任务。右图只在路径计算中排除候诊通行，不改门位。该路径未被智能体选用。",
        )

        def routes(x):
            rows, errors = alternate_walks(x)
            return {r["id"]: r for r in rows}, len(rows) + len(errors)

        old, total = routes(b)
        available, _ = routes(c)
        work = {r["id"]: r for r in c["routes"] if r["role"] in ("waste", "logistics", "staff")}
        key = min(
            available.keys() - old.keys(), key=lambda x: (available[x]["indoor"] - work[x]["indoor"], x)
        )
        before, after = work[key], available[key]
        bounds = union_all([box(*r) for r in c["plan"]["boxes"].values()]).bounds
        a, l, d, u = bounds
        ratio = ceil(max((d - a + 5) * mm * 1000 / 755, (u - l + 5) * mm * 1000 / 606) / 5) * 5
        waits = {k for k, r in c["p"]["rooms"].items() if r["kind"] == "hall"}
        for col, title, r, color in [
            (46, "实际最短路径", before, BLUE),
            (867, "排除候诊的试算路径", after, TEAL),
        ]:
            sub = f"{PATHS[r['role']][1]}    {key}    /    {r['indoor']:.2f} m"
            self.frame(col, c, bounds, title, sub, color, ratio, r)
            self.line_items(
                col,
                [
                    ("经过候诊", "、".join(sorted(waits & set(r["cells"]))) or "无"),
                    ("相对原最短路径", f"{r['indoor'] - before['indoor']:+.2f} m"),
                    ("原定停靠点", "  →  ".join("门" if k == "@" else k for k in r["stops"])),
                    ("实际通行顺序", "  →  ".join(k.replace("$hall", "主厅") for k in r["cells"])),
                ],
            )
        self.label(
            46,
            116,
            f"全楼 {total} 条工作任务中，排除候诊后仍可走通的任务从 B 的 {len(old)} 条增加到 C6 的 {len(available)} 条。既定选路下，两图各有 {b['metrics']['work_via_wait']} 条工作任务经过候诊。",
            15,
            TEAL,
            True,
            limit=1500,
        )
        self.footer(ratio, [c, c])


def build(folder, labels):
    folder.mkdir(exist_ok=True, parents=True)
    book = Atlas(folder / "测试平面图.pdf")
    groups = {k: trio(k, label) for k, label in zip("LMS", labels, strict=True)}
    for label, (k, (a, b, c)) in zip(labels, groups.items(), strict=True):
        metrics = c["metrics"]
        selection = "回退至 B" if b["check"]["plan_id"] == c["check"]["plan_id"] else "发布前协同推敲"
        book.draw(
            k,
            c,
            NAMES[k] + "    /    首层选案",
            f"{label}    {selection}     ·     患者室内全程均值 {metrics['patient_m']:.2f} m     ·     工作穿候诊 {metrics['work_via_wait']} 条     ·     首达不符 {metrics['mismatches']} 项",
        )
    for _, b, c in groups.values():
        assert b["plan"]["boxes"] == c["plan"]["boxes"]
    for k, indices, location, note in [
        (
            "L",
            [0],
            "医疗街南侧与五官科东侧",
            "原横缝宽 1.80 m，竖缝宽 3.40 m。南侧七间房形成 44.70 m 连续共墙，五官科整体东移 3.40 m，东侧形成 16.00 m 共墙。",
        ),
        (
            "L",
            [1],
            "后台保障与儿科",
            "调整后台保障厅和更衣、清洁用房边界。原先向北延伸的细缝与厅旁空腔一起闭合。",
        ),
        (
            "M",
            [0, 1],
            "医疗街两端",
            "内科候诊与医技南界对齐，医疗街东端与儿科相接。西侧有实际入口的凹入保留。",
        ),
        (
            "M",
            [2],
            "药房与儿科",
            "取药、调剂药房的北界向北调整 0.10 m，同时调整儿科处置与诊室分界。红色细缝按实际比例绘制。",
        ),
        (
            "S",
            [],
            "全科诊室的墙端",
            "采血检查开间增加 0.20 m，两间诊室随之东移。原有五处短错台消除四处，诊室 2 与全科候诊之间新增一处 0.20 m 错台。",
        ),
    ]:
        a, b, _ = groups[k]
        book.boundary(k, a, b, [a["proof"]["boundary"]["voids"][i] for i in indices], location, note)

    def first_m(label):
        db, _, _, _ = study(label, "M")
        proposal = db.read_revision(STUDY, 2)[0]
        return evaluate("M", proposal["trials"][0], proposal["intent"])

    book.use(
        "L",
        *groups["L"][1:],
        "B    固定组织",
        "C    最终选案",
        "内科处置增设通向诊区交通街的工作门。两条任务避开候诊，污物与患者交叉的路线对数增加。",
    )
    book.use(
        "M",
        first_m(labels[1]),
        groups["M"][2],
        "C    首轮试改",
        "C    选案回退至 B",
        "首轮同时改变医护入口、儿科分流与外科处置工作门，穿候诊任务和洁污共段对数均增加。复核后回退。",
    )
    book.use(
        "S",
        *groups["S"][1:],
        "B    固定组织",
        "C    最终选案",
        "关闭主厅通向药房与公共支持联系廊的两条联系后，患者绕行增加，工作穿候诊未减少。",
        "patient",
    )
    book.use(
        "M",
        first_m("C6"),
        trio("M", "C6")[2],
        "C6    首轮试改",
        "C6    误选记录",
        "前一次实验。右图关闭外科候诊与首达厅的通道，污物绕行，患者均程增加。最终图见第 2 页。",
    )
    book.bypass("S", *trio("S", "C6")[1:])
    for k, (a, b, c) in groups.items():
        targets = c["proof"]["mismatches"]
        roles = {"staff": "医护物资", "waste": "污物"}

        def title(key, c=c):
            if key in c["p"]["rooms"] or key not in c["plan"]["names"]:
                return c["plan"]["names"].get(key, key)
            return space_title(c["plan"], key)

        issues = "   /   ".join(
            f"{roles.get(name, name.replace('split:', ''))}首达 {title(r['space'])}，目标 {title(r['target'])}"
            for name, r in targets.items()
        )
        issue_notes = {
            "L": "撤销外科、老年分流并更改医护和污物首达目标。原首达偏差未实质修复。",
            "M": "回退时保留外科候诊至首达厅的额外通道。儿科分流仍有绕行。",
            "S": "各入口首达符合目标。医护、物资、污物仍各有一条任务经过全科候诊。",
        }
        book.draw(
            k,
            c,
            NAMES[k] + "    /    室内流线",
            "C    " + "   /   ".join(filter(None, [issues, issue_notes[k]])),
            PATHS,
        )
    for k, (a, b, c) in groups.items():
        book.draw(
            k,
            a,
            NAMES[k] + "    /    本轮基准",
            "A    冻结引擎重新生成     ·     与前 3 页同场地、同尺度。图内数据按本轮统一口径复算。",
        )
    book.close()
    index = {"labels": labels, "plans": {k: [x["check"]["plan_id"] for x in g] for k, g in groups.items()}}
    (DATA / "pages.json").write_text(json.dumps(index, indent=2), "utf8")


if __name__ == "__main__":
    build(Path(sys.argv[1]), sys.argv[2:])
