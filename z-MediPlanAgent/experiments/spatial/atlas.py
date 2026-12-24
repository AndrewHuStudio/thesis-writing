"""Re-read selected and rejected trials, cross-check dimensions and render all sheets."""

from pathlib import Path
import json
import sys
import pymupdf
from core.workspace import TEMP
from .drawing import Sheet, PATHS
from .evidence import ROOT, read, checked, selected, history

NAMES = {"S": "小型社区门诊", "M": "中型片区门诊", "L": "大型综合门诊"}


def published(label, size):
    state = read(ROOT / label / (size + ".result"))
    if state["status"] != "completed" or not state["delivery"]["current"]:
        raise ValueError("Incomplete delivery")
    return selected(label, size)


def build(file):
    book = Sheet(file)
    index = []

    def put(k, x, title, note, paths=False):
        book.draw(k, x, title, note, PATHS if paths else ())
        index.append(dict(size=k, title=title, note=note, id=x["check"]["plan_id"], rooms=x["p"]["rooms"]))

    def trial(run, size, rev, number):
        return checked(size, next(t for i, j, t in history(run, size) if (i, j) == (rev, number)))

    def controlled(k, method):
        z = read(ROOT / f"{k}-joint.json")
        return checked(k, z["records"]["C" if method == "C" else "AB"][z["choices"][method]])

    def extra(k, n):
        return checked(k, read(ROOT / f"{k}-sensitivity.json")[n])

    for size in "LMS":
        x = published("live5", size)
        rev, i = x["source"]
        notes = {
            "L": "内科分流门落在五官科候诊厅，儿科从东侧接驳点到门位需步行 54.17 m。",
            "M": "儿科从东侧直入候诊，医护及物资经药事单元进入，污物门接污物单元。",
            "S": "全科从东侧进入。主入口距离最短的候选，患者全程仍有折返。",
        }
        put(
            size,
            x,
            NAMES[size] + "   /   首层平面",
            f"四智能体选案   ·   第 5 批   /   第 {rev} 轮候选 {i}      {notes[size]}",
        )
    for size in "LMS":
        x = published("live5", size)
        put(
            size,
            x,
            NAMES[size] + "   /   四类行程",
            "对应前 3 页同场地选案。按实际入口、门洞和窗口逐段寻路，显示各类最长任务，往返重合处不平移。",
            True,
        )

    put(
        "L",
        published("live2", "L"),
        "几何失败后的重新组织   /   大型门诊",
        "第 2 批   ·   真实智能体   /   原组织未能成图。Topology 把老年、五官和采血检查从同一条街分出，调整后第 7 轮候选 1 落地。",
    )
    put(
        "L",
        published("live3", "L"),
        "东西两廊与共享检查   /   大型门诊",
        "第 3 批   ·   真实智能体   /   外科入口首达治疗廊。主厅净面积 737.69 ㎡，远超构思时提出的 110 ㎡ 下限。",
    )
    put(
        "M",
        trial("live2", "M", 1, 3),
        "几何调整前   /   中型门诊",
        "第 2 批   ·   真实智能体   /   第 1 轮候选 3，首次可行。患者全程均值 239.55 m。",
    )
    put(
        "M",
        published("live2", "M"),
        "几何调整后   /   中型门诊",
        "第 2 批   ·   真实智能体   /   第 2 轮候选 1。保留公共接入关系，调整展开方向与位置，患者均值降至 205.12 m。",
    )
    put(
        "S",
        trial("live5", "S", 2, 2),
        "同轮未选候选   /   小型门诊",
        "第 5 批   ·   第 2 轮候选 2   /   与第 3 页相比，患者均值少 39.02 m，污物均值多 46.72 m。",
    )
    put(
        "S",
        published("live2", "S"),
        "单一公众入口   /   小型门诊",
        "第 2 批   ·   真实智能体   /   主入口统一到达，医护物资和污物从北侧接入同一条门诊主街。",
    )

    for size in "LMS":
        if size == "M":
            old = controlled(size, "A")
            note = "A 与 B 同选候选 1。原引擎首个可行案在本组中也是患者平均全程最短者。"
        else:
            old = extra(size, 2)
            note = {
                "S": "原组团三次均卡在窗口面宽。补测重分收费、取药与其他服务的接入段，展示候选 3。",
                "L": "原组团三次均卡在内科面宽。补测把候诊改作廊边独立房间，展示候选 3，诊室与候诊不再直接连通。",
            }[size]
        put(size, old, "原引擎   /   " + NAMES[size], "脚本对照   ·   " + note)
        put(
            size,
            controlled(size, "C"),
            "联合求解   /   " + NAMES[size],
            "脚本对照 C   ·   候选 1。按实际绕行、候诊距离与全程比较。未使用智能体选案。",
        )
    for j, key in enumerate("AB"):
        put(
            "M",
            extra("M", j),
            "主入口条件变化   /   中型门诊",
            "入口敏感性补测   ·   脚本指定"
            + ("南侧 A" if key == "A" else "西侧 B")
            + " 为主到达，其他输入与求解参数保持一致，独立生成。",
        )
    matched = read(ROOT / "M-time.json")
    put(
        "M",
        checked("M", matched["rows"][matched["best"]]),
        "等时补测   /   中型门诊",
        "脚本对照 B   ·   以 C 组约 13 秒为预算。原引擎累计试排 15 次，选中第 15 案。与第 16 页联合求解图对照。",
    )
    for size in "LS":
        state = ROOT / "live6" / (size + ".result")
        if state.exists() and state.stat().st_size and read(state)["status"] == "completed":
            x = published("live6", size)
            put(
                size,
                x,
                "入口分工复验   /   " + NAMES[size],
                "第 6 批   ·   四智能体独立委托   /   提供分科与主入口行程对照能力，图中按最终实际指定的入口计算。",
            )
    book.close()
    with pymupdf.open(file) as pdf:
        assert len(pdf) == len(index)
        for i, (page, item) in enumerate(zip(pdf, index), 1):
            txt = page.get_text()
            assert item["id"][:16] in txt and item["title"].strip()[:3] in txt, (i, txt[:130])
            if i not in (4, 5, 6):
                missing = [k for k, r in item["rooms"].items() if r["name"] not in txt or k not in txt]
                if missing:
                    raise ValueError((i, missing))
            page.get_pixmap(matrix=pymupdf.Matrix(0.65, 0.65)).save(TEMP / f"spatial-{i}.png")
            item.pop("rooms")
    (ROOT / "sheets.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), "utf8")
    print(len(index), "verified")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else TEMP / "spatial.pdf")
