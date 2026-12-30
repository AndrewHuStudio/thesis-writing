"""Optional scale suggestions for offline study, in metres and m². No regulatory status.

Room use and support needs govern the default interval. A verified, scale-free
reference distribution may affect the preferred dimensions only. This module
never edits the room record or changes the site's structural conditions.
"""

import math
import re

# Use, minimum/maximum area, preferred short and long dimensions (m), short-side minimum,
# optional compatible reference group. These are design hypotheses, not code minima.
profiles = {
    "other": (10, 24, 3.25, 4.35, 2.7, None),
    "shared": (5, 360, 2.7, 13, 1.45, None),
    "lobby": (20, 320, 7, 10, 1.45, None),
    "wc": (4.5, 13, 2.2, 3.1, 1.60, "toilet"),
    "utility": (3.0, 11, 1.9, 2.65, 1.48, None),
    "store": (5, 17, 2.3, 3.6, 1.6, "storage"),
    "plant": (9, 28, 3.5, 4.6, 2.7, None),
    "consult": (10, 22, 3.35, 4.35, 2.95, "consultation"),
    "therapy": (12, 26, 3.7, 4.8, 3.0, "treatment"),
    "exam": (12, 27, 3.7, 4.6, 2.95, "examination"),
    "imaging": (21, 46, 4.8, 6.0, 3.4, "imaging"),
    "scanner": (31, 65, 5.9, 7.4, 4.65, "imaging"),
    "rehab": (28, 78, 6.1, 8.2, 4.5, "rehabilitation"),
    "resus": (32, 84, 6.6, 8.0, 4.8, "resuscitation"),
    "observation": (15, 42, 4.15, 5.9, 3.15, "observation"),
    "waiting": (19, 72, 5.2, 7.3, 3.3, None),
    "public": (12, 42, 3.9, 5.7, 2.9, None),
    "pharmacy": (21, 58, 5.4, 7.0, 3.3, "pharmacy"),
    "nurse": (8, 23, 3.2, 4.2, 2.4, "nurse_station"),
    "desk": (5, 18, 2.4, 3.7, 1.65, None),
    "office": (10, 24, 3.25, 4.35, 2.7, "office"),
    "conference": (16, 43, 4.6, 6.1, 3.35, "conference"),
    "core": (12, 35, 3.5, 5.5, 2.8, None),
    "reserve": (9, 26, 3.4, 4.25, 2.7, None),
}
rules = [
    ("reserve", "预留功能"),
    ("utility", "洗手区|洁具|污洗间|开水|弱电|强电|盥洗室|垃圾暂存间"),
    ("wc", "卫生间|儿厕"),
    ("store", "二级库|药品库|库房|被服|存放间|资料室|无菌库|暂存|洗衣房"),
    ("plant", "设备|机房|新风|风机"),
    ("scanner", "磁共振|计算机断层|肠道造影"),
    ("imaging", "影像检查|放射|钼靶|数字肠胃|断层扫描|导管室"),
    ("exam", "骨密度|超声|心电|听力|检验|采样"),
    ("rehab", "康复训练|输液大厅"),
    ("resus", "抢救"),
    ("observation", "留观|观察|病房|输液室"),
    ("waiting", "候诊|等待|取药厅"),
    ("pharmacy", "药房|发药室"),
    ("nurse", "护士站"),
    ("desk", "台$|接待处|打印|缴费|收费处|取片|登记|建卡"),
    ("conference", "会议|示教|开放行政"),
    ("office", "办公室|员工|院长|行政|办公|休息|主任|值班|阅片|生活区|更衣"),
    ("therapy", "治疗|处置|操作|换药|配液|雾化|洗胃|清创|皮试|注射|配药"),
    ("core", "交通核|楼梯|电梯厅"),
    ("public", "门厅|走廊|过道|咖啡|缓冲区|前厅|门斗"),
    ("consult", "诊室|诊疗|咨询|隔间|谈话|门诊"),
]


def dimension_proposal(row, carries_flow, references=None):
    name = row["function"]
    if carries_flow:
        kind = "lobby" if re.search("入口厅|大厅$|门厅|前厅", name) else "shared"
    else:
        kind = next((typ for typ, pattern in rules if re.search(pattern, name)), "other")
    low, high, a, b, minimum, group = profiles[kind]
    evidence = (references or {}).get(group)
    if evidence is not None:
        ratio = evidence["proportions"]
        if not (0 < ratio <= 1 and evidence["median"] > 0 and evidence["cases"] > 0):
            raise ValueError("reference_dimensions")
        target = 14.5 * evidence["median"]
        a = 0.8 * a + 0.2 * math.sqrt(target * ratio)
        b = 0.8 * b + 0.2 * math.sqrt(target / ratio)
    if kind == "observation" and row.get("observation_places", 0) > 1:
        low = max(low, 21)
        b *= 1.32
    return dict(
        kind=kind,
        area_band=[low, high],
        min_side=minimum,
        goal_mm=[round(a * 1000), round(b * 1000)],
        reference=group if evidence else None,
    )
