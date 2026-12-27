from compare import *
from record import HERE
from inventory import inputs


def pair(label,num,turn,index):
    pictures,checks = [],[]
    for v,tag in ((label,"前"),(num,"后")):
        path,m = draw_region(v,turn,index,f"193 房局部  ·  {tag}   /   第 {turn+1} 轮",prefix=f"{num}-")
        pictures.append(path)
        checks.append(dict(regional_summary=totals(read(OUT/v/"regions.json")),
                           example=dict(region=index,turn=turn,**m)))
    return pictures,checks


def second():
    pictures,checks = pair("01","02",0,11)
    assert checks[1]["example"]["closed_m2"]>0
    checkpoint("02","01","failed","各组团按轮次同步截取单一房型，无法在同一候诊区内混选。放开单元后，区域拼接未检闭孔，首轮恶化。",
        ["layout_engine/front_options.py","layout_engine/layer_search.py"],
        ["193 房正式入口，seed 17，单元原始候选不变，31 个单元有可并选的不同接房形式。",
         "复算首轮闭孔 0 → 10，次轮 5 → 0。首轮 7 个区域未过离线复核。整层 UNKNOWN。"],
        "在局部入选时排查真实狭缝及组团间闭孔，保留庭院可能性，回归首轮。",
        images=pictures,extra=checks,notes="图片为耳鼻喉科局部失败对照。选区为首个同编号、同轮有坐标的区域。")
    print(checks[1]["example"])


def third():
    pictures,checks = pair("02","03",0,11)
    assert all(not t["closed_holes"] for t in checks[1]["regional_summary"])
    a=checks[1]["example"]
    assert a["closed_m2"]==a["unassigned_m2"]==0 and not a["errors"]
    checkpoint("03","02","verified","局部判断只看 CP 坐标，组合闭孔仍标为 verified。现优先选择同类接房方式中较少深窄凹口的候选。闭合用途未明时不冻结为刚体，保留成员交整层重排。",
        ["layout_engine/front_options.py","layout_engine/regional_portfolio.py"],
        ["原四间围合测试误标 verified，修后两原单元均可移动；相关 12 项通过。",
         "193 房 seed 17。两轮分别 6、4 个可折叠区域，未通过闭孔检查的原始坐标也已留存，整层仍 UNKNOWN。"],
        "前置公共短跨和轴向控制，防止整层固定坐标后才发现公共界面不满足。",
        images=pictures,extra=checks,notes="verified 仅对应区域准入。入选区域数变动，局部累计面积不直接比较。")
    print(a)


def fourth():
    from record import result
    original = {str(n):result("01",n) for n in (46,80)}
    original["hall_test"] = dict(macro_length_m=4.8,required_m=15.6,full_check="INFEASIBLE")
    checkpoint("04","03","verified","宏观阶段未加载公共空间轴向、短跨等限制，复查时坐标已经冻结。未折叠时前置原有条件，末端仍按原图校验。",
        ["layout_engine/capacity_refinement.py","layout_engine/regional_portfolio.py"],
        ["test_capacity_respects_public_axis_before_freezing_room_poses 由失败转为通过，13 项相关测试通过。",
         "46、80 为未折叠任务，对照轮为 01。193 有折叠，保留末端原图核验。均未取得整层平面。"],
        "扣除墙柱突出后，部分实测 3m 诊廊只剩 2.92m。",
        extra=(original,dict(hall_test=dict(macro_min_length_m=15.6,short_axis_max_m=8.2,full_check="passed"))),
        notes="verified 仅对应控制前置的最小回归。无整层坐标，不画示意平面。")


def fifth():
    pictures,checks = pair("04","05",0,11)
    assert checks[0]["example"]["support_check"]["min_strip_m"] < 3
    assert checks[1]["example"]["support_check"]["min_strip_m"] >= 3
    checkpoint("05","04","verified","诊廊按净宽下限排墙，墙上两侧柱面各可能突出 80 mm。与候诊相接的诊廊先计入柱面余量，自由候选保留原下限。",
        ["layout_engine/front_options.py"],
        ["193 房正式入口，seed 17。耳鼻喉首轮独立试柱最窄直带 2.92→3.12 m。",
         "两轮 19 个局部接纳，闭孔 0。诊廊预留不能消除端柱阻挡，区域 13 首轮扣柱后仍有 2.12 m。"],
        "同轮耳鼻喉局部疑似凹隙回升至 17.68㎡，候诊双侧试放座椅后 2.7m，候诊面积有时远超目标。",
        images=pictures,extra=checks,notes="verified 仅指该诊廊留量生效。不能推论所有通行带或整层通过。")


def sixth():
    pictures,checks = pair("05","06",1,11)
    checkpoint("06","05","failed","候诊的目标净面积没有进入区域拼合，先按候诊角点建立相对半跨并加入面积偏差。按每条墙线累加的代价仍能压过唯一候诊的目标。",
        ["layout_engine/regional_portfolio.py"],
        ["193 房正式入口 seed 17。耳鼻喉次轮房间净面积绝对偏差合计 65.92→16.24㎡。",
         "两轮均有 11 个可折叠区域，但疑似凹隙合计分别 113.93 和 93.82㎡，仍有重复过大候诊。"],
        "按同一单位比较候诊面积、柱跨与通道尺度，避免轴线累计主导。",
        images=pictures,extra=checks,notes="区域集合有变化。局部改进不足以验证通用效果，整层 UNKNOWN。")


def seventh():
    pictures,checks = pair("06","07",0,15)
    for label,r in zip(("06","07"),checks):
        data = read(OUT/label/"regions.json")
        posts = read(OUT/label/"post_checks.json")
        halls = []
        for t in data:
            for z in t["regions"].values():
                if z["admitted"]:
                    a=z["audit"]
                    halls.extend(abs(a["room_target_delta_m2"][k]) for k in a["waiting_after_0_6m_each_side_m"])
        r.update(waiting_count=len(halls),waiting_mean_abs_error_m2=round(sum(halls)/len(halls),3),
                 offline_posts_checked=[sum(x["status"]=="local_posts_checked" for x in t["regions"].values())
                                        for t in posts])
    assert checks[1]["waiting_mean_abs_error_m2"] < checks[0]["waiting_mean_abs_error_m2"]
    checkpoint("07","06","verified","轴线偏移量改按墙线平均，候诊目标面积以等效移墙距离比较，座位后净宽作为软偏好。",
        ["layout_engine/regional_portfolio.py"],
        ["候诊连同诊廊联合调整的小型 CP 回归通过；193 房首轮内科 12 房 15 开口复核。",
         "整层两轮仍 UNKNOWN，区域数有变化，座椅假设与任务书净短边分列。"],
        "柱网试算只避让开口、优化柱偏移，端柱仍会切断实际直带。",
        images=pictures,extra=checks,notes="verified 仅对应候诊目标与墙线权重。独立柱位复核未全面通过。")
    print([r["waiting_mean_abs_error_m2"] for r in checks])


if __name__=="__main__":
    second()
    third()
    fourth()
    fifth()
    sixth()
    seventh()
