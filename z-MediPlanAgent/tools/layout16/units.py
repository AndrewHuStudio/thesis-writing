"""Programme sectors correspond to service faces rather than equivalently named rooms."""


def add_units(c, add):
    n = c["load"]
    if c["acute"]:
        g = "急诊中心"
        add(g, "urgent", "urg_triage", "triage", "急诊分诊", 22, 3)
        add(g, "urgent", "urgent_exam", "examination", "急诊诊察", 23, 3)
        add(g, "urgent", "urgent_treat", "treatment", "急诊处置", 27, 3)
        if n >= 55:
            add(g, "urgent", "urgent_lab", "laboratory", "急诊检验", 31, 3.6)
        add(g, "rescue", "rescue", "treatment", "抢救室", 48, 5.4)
        add(g, "rescue", "observe", "observation", "急诊留观", 57, 5.55)
        if n >= 88:
            add(g, "rescue", "urgent_nurse", "nurse_station", "急诊护士站", 24, 3.15)
    if c["imaging"]:
        g = "医学影像"
        if n >= 40:
            add(g, "scanners", "mr", "imaging", "磁共振检查", 55, 5.4)
        add(g, "scanners", "ct", "imaging", "CT 检查", 50, 5.1)
        add(g, "scanners", "dr", "imaging", "数字摄影", 40, 4.8)
        add(g, "control", "read", "office", "阅片报告", 24)
        add(g, "control", "change", "patient_preparation", "检查更衣", 16)
        add(g, "control", "sonography", "examination", "超声检查", 24, 3.3)
        if n >= 40:
            add(g, "control", "power", "equipment_room", "影像设备", 27, 3)
        if n >= 88:
            add(g, "control", "prep", "treatment", "造影准备", 25, 3)
    if c["inpatient"]:
        g = "住院联系"
        add(g, "admit", "admissions", "registration", "入出院办理", 28, 3.3)
        add(g, "admit", "liaison", "office", "住院联络", 23)
        add(g, "admit", "family", "service", "家属接待", 24)
        if n >= 50:
            add(g, "admit", "luggage", "storage", "轮椅存放", 18, 2.5)
        add(g, "transfer", "bed_lift", "vertical_core", "病床电梯", 39, 4.8)
        add(g, "transfer", "bed_stage", "observation", "转运等候", 37, 4)
        add(g, "transfer", "bed_nurse", "nurse_station", "转运护理站", 25, 3.1)
        if n >= 75:
            add(g, "transfer", "discharge", "office", "出院随访", 23)
    if c["lab"]:
        g = "检验中心"
        add(g, "sampling", "draw", "examination", "采血室", 26, 3.2)
        add(g, "sampling", "specimen", "registration", "标本接收", 20, 3.1)
        add(g, "sampling", "ecg", "examination", "心电检查", 22, 3)
        add(g, "sampling", "lab_wc", "toilet", "留样卫生间", 16)
        add(g, "bench", "biochem", "laboratory", "生化检验", 41, 4.2)
        add(g, "bench", "hematology", "laboratory", "临床检验", 38, 4)
        add(g, "bench", "reagents", "storage", "试剂库", 22)
        if n >= 60:
            add(g, "bench", "cold", "equipment_room", "样本冷藏", 19, 2.5)
    g = "便民服务"
    add(g, "family", "slow", "service", "老年服务", 22)
    add(g, "family", "parent", "service", "母婴照护", 18)
    add(g, "family", "accessible", "toilet", "无障碍卫生间", 14, 2.55)
    if n >= 18 or "儿科" in c["hospital"]:
        add(g, "family", "play", "service", "儿童活动", 29, 3)
    if c["pharmacy"]:
        add(g, "family", "counsel", "service", "用药咨询", 20)
    add(g, "central", "booking", "registration", "预约挂号", 22, 3.2)
    add(g, "central", "insurance", "registration", "收费结算", 21, 3.2)
    add(g, "central", "first_aid", "service", "综合问询", 19)
    if c["floors"] > 1:
        add(g, "central", "lift_bank", "vertical_core", "换乘电梯", 35, 4.2)
        add(g, "central", "exit", "vertical_core", "公共楼梯", 26, 3.6)
    else:
        add(g, "central", "health_info", "service", "健康教育", 27)
        add(g, "central", "public_wc", "toilet", "公共卫生间", 20)
    if n >= 35:
        g = "后勤运维"
        add(g, "support", "plant", "equipment_room", "设备机房", 35, 3.8)
        add(g, "support", "repair", "office", "运维值班", 19)
        add(g, "support", "delivery", "storage", "物资接收", 27)
        add(g, "support", "change_staff", "staff_support", "职工更衣", 22)
        if n >= 70:
            add(g, "support", "workshop", "office", "设备维修", 23)
            add(g, "support", "linen_store", "storage", "被服周转", 22)
