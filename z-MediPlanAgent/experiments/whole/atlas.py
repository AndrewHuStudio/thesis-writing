"""Verified ground floors, matched scale reviews and route comparisons."""

import json
import sys
from math import ceil
from pathlib import Path

from reportlab.lib.units import mm
from shapely import box, union_all

from experiments.coordination.atlas import BLUE, NAMES, PATHS, TEAL, Atlas

from .live import DATA
from .results import collect, summary


class Whole(Atlas):
    number = "01"
    method = "多智能体协同的建筑整体空间设计"

    def compare(self, k, a, b, topic, note, left, right, takeaway, *, focus=None):
        self.title(k, NAMES[k] + "    /    " + topic, note)
        bounds = union_all(
            [box(*r) for q in (a, b) for k0, r in q["plan"]["boxes"].items() if not focus or k0 in focus]
        ).bounds
        x, y, u, v = bounds
        margin = 8 if focus else 5
        ratio = ceil(max((u - x + margin) * mm * 1000 / 756, (v - y + margin) * mm * 1000 / 608) / 5) * 5
        for col, info, name, color in [(46, a, left, BLUE), (867, b, right, TEAL)]:
            data = summary(info)
            net = data["centres_min_net"]["FOY"][1]
            self.frame(col, info, bounds, name, f"入口厅净面积    {net:.2f} ㎡", color, ratio)
            dims = " × ".join(f"{x:.1f}" for x in data["hall_axes"])
            mass = " × ".join(f"{x:.1f}" for x in data["extents"])
            n = sum("FOY" in data["fronts"].get(k0, []) for k0 in ("N", "R", "P"))
            self.line_items(
                col,
                [
                    ("入口厅轴线尺寸    /    挂号、分诊、取药面厅", f"{dims} m    /    {n} 项"),
                    ("全楼轴线外包尺寸    /    轮廓转角", f"{mass} m    /    {data['corners']} 处"),
                    ("疑似余隙    /    短错台", f"{data['unassigned_m2']:.2f} ㎡    /    {data['steps']} 处"),
                    (
                        "患者室内全程均值    /    工作穿候诊",
                        f"{data['patient_m']:.2f} m    /    {data['work_via_wait']} 条",
                    ),
                    (
                        "污物与物资共段    /    污物与患者交叉",
                        f"{data['shared_pairs']} 对    /    {data['crossing_pairs']} 对",
                    ),
                ],
            )
        self.label(46, 111, takeaway, 14, TEAL, True, limit=1530)
        self.footer(ratio, [a, b])


def experiments(book, groups):
    l, m, s = [groups[k] for k in "LMS"]
    book.compare(
        "L",
        l["real4"],
        l["real5"],
        "Lead 选案的收益与误判",
        "早先独立运行 D2 的两个可行候选，未调用 GCN。橙红色标记疑似余隙。两版都存在工作流线穿候诊的问题。",
        "患者行程最短的候选 4",
        "Lead 选定的候选 5",
        "选案将余隙从 97.87 ㎡ 降至 20.41 ㎡，代价是患者均程增加 10.36 m。Lead 的文字说明误判了最短行程。",
    )
    book.compare(
        "L",
        l["real5"],
        l["cleaned"],
        "组团共墙与剩余空隙",
        "离线对照。保持入口、房间归属和公共联系，重开相邻墙线与房间尺寸。橙红色标记待协调位置。",
        "智能体选案",
        "边界协调后",
        "余隙归零，患者均程增加 0.08 m，仍有 6 处短错台。余隙按墙线和剩余空间几何识别，外轮廓的用途还需审阅。",
        focus={k for v in l["real5"]["proof"]["boundary"]["voids"] for k in v["spaces"]},
    )
    book.compare(
        "L",
        l["Lock94"],
        l["R3"],
        "局调保留比例的影响",
        "同一离线底图、邻域、半径与种子。两组均使用本轮面积和比例约束，仅左侧额外恢复原轴线扣墙面积 94% 的下限。",
        "保留旧下限",
        "按活动策划重新定尺",
        "取消保留下限后，入口厅再缩小 19.79 ㎡，短错台增加 2 处。右图大厅仍高于策划目标 165 ㎡，检查厅仍有 282.44 ㎡。",
        focus={"$hall", "IMG", "N", "P", "U", "R", "SUP2"},
    )
    book.use(
        "M",
        m["V6"],
        m["CV6"],
        "仅经主入口",
        "增加东侧儿科入口",
        "离线同图增设家庭落客入口。家庭任务缩短 17.33 m，儿科患者仍需往返主厅办理业务，全体患者均程增加 6.66 m。",
        "patient",
    )
    book.compare(
        "M",
        m["CO10"],
        m["CV6"],
        "物资与工作联系",
        "离线保持全部处置工作门。右图为库房增加通往检查联系廊的工作门，为员工用房增加通往工作厅的门。两图均保留儿科入口。",
        "共用后台联系廊",
        "增设两个受控工作门",
        "共段路线对数由 12 降至 4。污物与患者仍有 13 对交叉，检查联系廊承接了物资通行，尚未实现独立的洁污组织。",
    )
    book.compare(
        "S",
        s["O4B"],
        s["RXB"],
        "药房与取药界面",
        "两版均从本轮策划离线生成，保留处置至工作带的受控门。右图把药房调至取药窗口旁，设内部直通门，重新解算全楼。",
        "调剂与取药相隔",
        "调剂与取药直通",
        "患者均程增加 5.00 m，污物均程从 32.08 m 降至 21.98 m。两版同时改变了其他房间位置，不能把全部变化归因于一道门。",
    )
    for k, source, note in [
        (
            "L",
            "closed",
            "外科处置直达工作厅。穿候诊少 2 条，物资与污物共段减少 10 对。此时尚未缩小入口大厅。",
        ),
        ("M", "CW0", "三个处置室直接接入分流廊，穿候诊少 4 条，仍有 5 条。后台门与儿科入口保持不变。"),
        ("S", "W0", "处置室增加通往工作带的门，穿候诊由 3 条降至 1 条，仍有医护经过候诊。"),
    ]:
        g = groups[k]
        book.use(
            k,
            g[source],
            g["Doors0" if k == "L" else "final"],
            "离线同图    /    常规门",
            "增加处置工作门",
            note,
        )


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    groups = collect()
    book = Whole(folder / "测试平面图.pdf")
    notes = {
        "L": "D6 选案离线调整。协调组团边界，缩短大厅，外科处置增设直达工作厅的受控门。调剂与取药仍相隔。",
        "M": "D3 策划离线重组。增设东侧儿科分流，调剂与取药直通，三处诊疗单元经分流廊接入。四智能体选案见第 5 页。",
        "S": "D3 策划离线重组。主厅面向三项服务，处置室可直达工作带，调剂与取药直通。四智能体选案见第 6 页。",
    }
    for k, g in groups.items():
        info = g["final"]
        book.draw(
            k, info, NAMES[k] + "    /    首层评阅图", notes[k] + f"    室内 {len(info['routes'])} 条行程。"
        )
    for k, g in groups.items():
        book.draw(
            k,
            g["live"],
            NAMES[k] + "    /    四智能体原选案",
            {
                "L": "D6    Lead 选定第 3 次试排的候选 2。Topology 未明确采纳预测边，否决 12 条。内科和大厅之间留有狭缝。",
                "M": "D6    Lead 选定第 2 次试排的候选 4。采纳的两条候选联系已落实。公共服务节点与诊疗街分开，工作交通仍穿候诊。",
                "S": "D5    Lead 选定第 5 次试排的候选 3。采纳的四条候选联系已落实。取药设置在另一联系廊。",
            }[k],
        )
    book.compare(
        "S",
        groups["S"]["initial"],
        groups["S"]["local"],
        "Layout 的自主局调",
        "D5 真实反馈。Layout 引用当前工作图调用共墙协调工具，保持入口服务目标和全部房间归属。",
        "初排",
        "Layout 协调后",
        "余隙消除，污物入口仍误入另一工作空间。Topology 据此重组，后续选案落实了首达目标，但又出现 4.29 ㎡ 余隙。",
    )
    book.compare(
        "M",
        groups["M"]["initial"],
        groups["M"]["live"],
        "上一版候选怎样被遗漏",
        "D6 真实回执。两版同一组织。旧保留机制按生成顺序截取，左图没有进入 Lead 最后可选的清单。",
        "第一次试排的候选 3",
        "Lead 最终选案",
        "新逻辑在同一组织下优先保留首达准确、各项指标突出的旧案。离线重放已保留左图，尚不能推定 Lead 会改选。",
    )
    for k, g in groups.items():
        book.compare(
            k,
            g["live"],
            g["closed"],
            "组团边界的联合调整",
            "橙红色为几何工具定位的疑似余隙。右图直接复算左图，保持策划、组团归属、入口目标、原有工作门与参考柱网。",
            "四智能体原选案",
            "离线协调共墙后",
            {
                "L": "沿内科和大厅服务面逐段核对共墙。此图仍保留较大的大厅，后续调整见第 1 页。",
                "M": "大面积凹口已消除。仅协调墙体未减少工作穿候诊，另见第 2 页的重组方案。",
                "S": "协调墙体后患者均程仍为 75.86 m，交通空间占比接近一半。第 3 页的离线方案合并了若干重复的接入空间。",
            }[k],
        )
    for k, g in groups.items():
        book.compare(
            k,
            g["reference"],
            g["final"],
            "公共空间和整体轮廓",
            "两日采用相同场地和任务书，各自独立生成。12 月 21 日图纸只用于本页对照。建筑外包尺寸不含预留庭院。",
            "12 月 21 日    /    03 选案",
            "12 月 22 日    /    离线评阅图",
            {
                "L": "服务面回到大厅，横向展开依旧明显。外科处置可直达工作厅，后台入口仍共用一个工作节点。",
                "M": "入口厅由细长条形变为较宽的集散空间。患者仍需由儿科返回主厅，诊区共用分流廊承担多类工作交通。",
                "S": "共享大厅缩小并承担三项服务。处置室能直接进入工作带，外轮廓短错台仍有 1 处。",
            }[k],
        )
    book.use(
        "S",
        groups["S"]["missed"],
        groups["S"]["reserved"],
        "D7    原选案首达大厅",
        "离线重算    直达全科候诊",
        "同一任务书与分流目标。B 口改为首达候诊后，患者还要去大厅办理业务。室内均程由 58.71 m 增至 76.33 m，几何也有变化。",
        "patient",
    )
    experiments(book, groups)
    for k, g in groups.items():
        book.draw(
            k,
            g["final"],
            NAMES[k] + "    /    室内实际流线",
            {
                "L": "注意工作厅与医疗街的共用路径。各绘一条最长任务，全部行程参与统计。",
                "M": "关注儿科回程及穿越分流廊的工作路线。各绘一条最长任务，全部行程参与统计。",
                "S": "关注候诊与工作带之间的处置室。各绘一条最长任务，全部行程参与统计。",
            }[k],
            PATHS,
        )
    book.close()
    ids = {k: g["final"]["check"]["plan_id"] for k, g in groups.items()}
    (DATA / "pages.json").write_text(json.dumps({"first": ids, "pages": book.page}), "utf8")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
