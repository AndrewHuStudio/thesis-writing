"""Model tool receipts and full-floor review plates. No inferred doors."""

import json
from .traffic_draw import sheet, plot
from .draw import TEAL, INK, RED, DIM
from .plates import note


def load(batch, key):
    return json.loads((batch / (key + ".json")).read_bytes())


def handoffs(c, batch):
    p = sheet(
        c,
        "07    /    真实模型调用",
        "三科关系交接   /   模型提交，程序实排",
        "研究者给出业务范围，模型修订各科图和开口关系。三个独立接口试验均在 30 m 方框内进行，不属于整栋选案。",
    )
    for i, (key, title, what, limits) in enumerate(
        [
            (
                "real3e/B-1",
                "内科",
                "B01 分配至五间诊室与一间处置室。B08 接候诊区，另有专用接口。",
                "先前把工作房接到每间诊室引发共墙冲突。返修取消无依据的全连，未形成贯通后廊。",
            ),
            (
                "real3i/G-0",
                "影像",
                "G01 服务五个检查空间。两机房各有控制室工作门。H01 连接控制室和阅片室。",
                "前次患者能进入标为医护的通道。模型改为工作门，实测患者图不再含 H01。",
            ),
            (
                "real3h/J-0",
                "药房",
                "J01 通过窗口服务 J02，开敞通往 J05。取药、调剂和药库均有后场接入。",
                "研究者指定 J01 可穿行，窗口不计通行分支。模型提交后场工作关系，患者图不含取药柜台内侧。",
            ),
        ]
    ):
        d = load(batch, key)["receipt"]
        x = 78 + i * 758
        p.text(x, 1320, title, 34, TEAL, True)
        plot(p, d | dict(site=dict(size=[30, 30])), (x, 600, 700, 655), True, False)
        p.text(x, 500, "已核开口   /   " + str(len(d["result"]["plan"]["doors"])), 24, INK, True)
        note(p, x, 443, what, 675, 24)
        note(p, x, 292, limits, 675, 22, DIM, 4)
    c.showPage()
