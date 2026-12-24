"""Render only the preflight evidence. Input site has no generated building."""

from pathlib import Path
import json, sys, io
import pymupdf
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor

W = Path(__file__).resolve().parents[2] / "workspace/acceptance/13-1224"


def load(key):
    return json.loads((W / (key + ".json")).read_bytes())


cfg = load("config")
bill = load("prices")
g = load("check1/gate")
sim = load("check1/simulation")
project = load("commission")["project"]
site = project["layout_site"]
rates = {r["key"]: r["platform"] for r in bill["periods"][0]}
assert bill["key_unlimited"] and not bill["wallet"]["has_cap_evidence"]
assert not g["attempts"] and g["status"] == "blocked_before_dispatch"
assert not g["versions_after"]["floor_layout"] and "rooms" not in project
for font, file in [("b", "msyhbd"), ("r", "msyh")]:
    pdfmetrics.registerFont(TTFont(font, "C:/Windows/Fonts/" + file + ".ttc", subfontIndex=0))
width, height = 800, 1080
buf = io.BytesIO()
q = Canvas(buf, pagesize=(width, height))
q.setTitle("MediPlan 13 | 真实模型验收前的费用核验")
ink = "#143249"
grey = "#4F6978"
teal = "#006D63"
rust = "#9D402B"
pale = "#EEF5F4"


def txt(x, y, words, size=18, color=ink, bold=False):
    font = "b" if bold else "r"
    assert x + pdfmetrics.stringWidth(words, font, size) <= 775, words
    q.setFillColor(HexColor(color))
    q.setFont(font, size)
    q.drawString(x, height - y, words)


def rect(x, y, w, h, fill):
    q.setFillColor(HexColor(fill))
    q.rect(x, height - y - h, w, h, fill=1, stroke=0)


def line(x, y, u, v, c=teal, t=1):
    q.setStrokeColor(HexColor(c))
    q.setLineWidth(t)
    q.line(x, height - y, u, height - v)


def head(n, title, note):
    txt(40, 53, "MEDIPLAN   /   13      •      2026.12.24", 16, teal, True)
    txt(548, 53, f"免费预检    /    未出图      0{n}", 16, rust, True)
    txt(40, 112, title, 33, ink, True)
    txt(41, 155, note, 17, grey)
    line(40, 180, 760, 180, teal, 2)


def end(note):
    line(40, 1009, 760, 1009, "#B3C9C9")
    txt(40, 1046, note, 15, grey)
    q.showPage()


def block(y, h, a, b):
    txt(40, y, h, 21, teal, True)
    txt(41, y + 37, a, 18)
    txt(41, y + 69, b, 18)


head(1, "停在首次模型请求之前", "300 床中型综合医院门诊  /  下图仅展示匿名委托中的场地与来向。")
rect(40, 202, 720, 378, "#F4F7F7")


def pos(pt):
    return 112 + pt[0] * 3.32, 536 - pt[1] * 3.32


def outline(z, colour):
    pts = list(map(pos, z["polygon"]["exterior"]))
    for a, b in zip(pts, pts[1:]):
        line(*a, *b, colour, 2)


outline(site["boundary"], ink)
for z in site["buildable_areas"]:
    outline(z, "#74ABA1")
for a in site["entrance_anchors"]:
    x, y = pos(a["point"])
    line(*pos(a["road_point"]), x, y, rust, 3)
    q.setFillColor(HexColor(rust))
    q.circle(x, height - y, 5, stroke=0, fill=1)
    dx, dy = dict(main=(-58, -15), staff=(14, -7), logistics=(-40, 37), waste=(-15, 37))[a["id"]]
    txt(x + dx, y + dy, a["label"], 15, rust, True)
txt(94, 250, "北 ↑", 15, ink, True)
txt(193, 380, "委托场地   /   未布局", 20, teal, True)
txt(209, 413, "110 × 85 米外包", 17, grey)
for j, label in enumerate(["深蓝    场地边界", "青绿    可建范围", "砖红    室外来向"]):
    txt(545, 266 + 36 * j, label, 17, ink)
txt(545, 414, "策划楼面", 16, teal, True)
txt(545, 450, "1500–2500 ㎡", 21, ink, True)
txt(545, 497, "初始房表为空", 17, grey)
txt(545, 529, "未指定建筑形制", 17, grey)
block(
    640,
    "01    真实入口已完成首包准备",
    "用项目命令行导入匿名委托，装配 brief09、结构工具和 Frequency。",
    f"Lead 首包 {g['first_bytes']:,} 字节，仅有系统与任务消息，可委派或结束。未发送。",
)
block(
    788,
    "02    预算依据不足，预检主动停止",
    "当前令牌没有独立限额，账户未见可用授信，仍缺少不可透支的证明。",
    "工作库仅有 project r1。未产生分析任务书、拓扑、试排或 floor_layout。",
)
rect(40, 916, 720, 65, pale)
txt(59, 956, "付费请求  0        任务步数  0 / 68        平面  0        本次模型费用  ¥0", 19, teal, True)
end("实际调用链未启动，唯一冷启动机会保留。场地锚点只表示来向，不是已生成的建筑入口。")

head(2, "为什么当前不能保证 10 元封顶", "Tokease   /   " + cfg["model"] + "   /   只读核价，无模型请求")
rect(40, 203, 720, 152, pale)
for i, (key, label) in enumerate([("input", "输入"), ("output", "输出"), ("cache_read", "缓存读")]):
    x = 63 + 225 * i
    txt(x, 245, label, 17, teal, True)
    txt(x, 288, "¥" + str(rates[key]), 25, ink, True)
txt(63, 331, "指定渠道常规时段每百万 token 报价。官方文档明确不含分组倍率。", 17, grey)
block(
    409,
    "01    账户和请求仍有不确定项",
    "令牌接口返回 unlimited_quota=true。没有证据证明可用独立额度不超过 10 元。",
    "max_tokens=9000，已请求关闭思考。输入和全部可计费输出上界仍未核实。",
)
block(
    552,
    "02    只用假设费率验证拒绝机制",
    "假设每次输入 19.2 万、含推理输出 9000 个 token，按 0.70 和 2.80 元每百万，",
    "倍率取 1 且无附加费。每次预留 0.1596 元。假设值不用于批准真实请求。",
)
held = sim["negative"]["next"]["reserved_micro"] / 1e6
assert held == 9.8952 and sim["negative"]["next"]["reason"] == "fee_limit"
rect(40, 665, 720, 20, "#E3E9E9")
rect(40, 665, 720 * held / 10, 20, teal)
txt(40, 723, "第 62 次模拟预留后  ¥9.8952", 17, teal, True)
txt(390, 723, "第 63 次将达到 ¥10.0548，提前拒绝", 17, rust, True)
block(
    797,
    "03    恢复测试所需的最小证据",
    "可核实的独立硬限额，含不透支、不自动充值和结算不超支的保证。或提供",
    "有效倍率、完整计费量、失败与部分响应、重试、最低扣费及舍入的有界规则。",
)
txt(41, 937, "当前项目的上下文上限按字节计。语言模型工作步数、报文字节和平台", 17, grey)
txt(41, 970, "计费 token 是三个不同口径。仅凭本次模拟，不能证明真实最坏费用。", 17, grey)
end("依据 Tokease 定价、令牌与账户只读接口及本机配置。详细来源与验证方法见 README。")
q.save()
dest = W / sys.argv[1]
dest.mkdir()
raw = buf.getvalue()
(dest / "report.pdf").write_bytes(raw)
with pymupdf.open(stream=raw, filetype="pdf") as doc:
    for j, page in enumerate(doc):
        page.get_pixmap(matrix=pymupdf.Matrix(1.1, 1.1)).save(str(dest / f"round{j+1:02}.png"))
print(len(raw))
