"""Recomputable hour and area ledger. Never invent a normative rate or a grossing factor."""
from collections import defaultdict
from fractions import Fraction
from math import ceil

from core.tools import ToolError
from layout_engine.programme_area import policy
from layout_engine.validation import fingerprint


def rational(value):
    if type(value) not in (int, float):
        raise ToolError("capacity", "需求核算只接受有限数字")
    try:
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        raise ToolError("capacity", "需求核算只接受有限数字") from None


def ledger(p):
    brief = p["brief"]
    q = brief["consultation"]
    inputs = q["assumptions"]
    if not str(inputs.get("basis", "")).strip():
        raise ToolError("capacity_source", "说明本层峰时人数、时段与分科推导依据。缺数据时明确模拟假设。")
    forecast = inputs.get("day")
    peak = rational(brief["peak_hour"])
    if peak <= 0:
        raise ToolError("capacity", "峰时人数应为正")
    if forecast is not None:
        daily, ratio = (rational(forecast[k]) for k in ("floor_unique", "hour_share"))
        if not 0 < ratio <= 1 or daily <= 0 or ceil(daily * ratio) != peak:
            raise ToolError("capacity", "本层日独立到诊 × 峰小时份额向上取整应等于 peak_hour，不能混用全院门诊量。")
    rows = {}
    for record in inputs["demand"]:
        name = record["activity"]
        units = q["by_activity"][name]["rooms"]
        f, r, rate, util = [rational(record[k]) for k in ("first", "returns", "per_room_hour", "utilization")]
        minutes = Fraction(60) / rate
        if "minutes" in record and rational(record["minutes"]) * rate != 60:
            raise ToolError("capacity", name + " 单次占室分钟与每室小时率不符，含周转时间，非全程停留时间。"
                            "无法整除时只填小时率，系统反推分钟。")
        need = f + r
        per_room = 60 * util / minutes
        rooms_needed = ceil(need / per_room)
        rows[name] = dict(
            first=float(f), returns=float(r), contacts=float(need), utilization=float(util),
            minutes=round(float(minutes), 5), rooms=units, required=rooms_needed,
            spare=round(float(units * per_room - need), 6),
            minutes_ceiling=round(float(60 * units * util / need), 5) if need else None,
            rooms_if_one_extra_contact=ceil((need + 1) / per_room),
        )
    policy_data = policy(p)
    by_service = defaultdict(lambda: [0, Fraction(), Fraction(), Fraction(), Fraction()])
    below = []
    for k, room in p["rooms"].items():
        lo, hi = map(rational, room["range_m2"])
        target = rational(room["area"])
        minimum = rational(policy_data["rooms"][k]["minimum"])
        if not 0 < lo <= target <= hi:
            raise ToolError("planning_range", f"{k} 正面积区间及策划中值不一致。", affected_entities=[k])
        if hi < minimum:
            below.append(dict(
                room=k, activity=room["activity"], places=room["places"], target_upper=float(hi),
                screening_minimum=float(minimum), difference=float(minimum-hi),
                owner="Analyst 复核工位和区间，Layout 保留当前功能下界",
            ))
        values = by_service[room["service"]]
        for i, val in enumerate([1, lo, target, hi, minimum]):
            values[i] += val
    count, low, middle, high, floor = map(sum, zip(*by_service.values()))
    lobby = rational(brief["lobby"])
    lobby_floor = policy_data["lobby"]["minimum"]
    gross = list(map(rational, p["gross"]))
    if not 0 < gross[0] <= gross[1]:
        raise ToolError("planning_range", "本层面积范围有误")
    if p.get("commission09", {}).get("floor_m2") and list(p["commission09"]["floor_m2"]) != list(p["gross"]):
        raise ToolError("planning_range", "楼层面积与本版委托不一致")
    # The operative envelope is the existing engine limit. A conflict calls
    # for review of the inputs, not a claim that a statutory limit was breached.
    if floor + lobby_floor > gross[1]:
        raise ToolError("planning_capacity", f"当前功能与门厅筛查下界 {float(floor+lobby_floor):g} ㎡ 已超出"
                        f"本次求解上界 {float(gross[1]):g} ㎡，未计其他交通与墙体。请复核人数、设备或委托范围。")
    def nums(v):
        return [round(float(t), 4) for t in v]
    room_bands = (low, middle, high)
    area = dict(
        rooms=count, room_bands=nums(room_bands), lobby_target=float(lobby), floor_range=nums(gross),
        free_after_lobby=nums([gross[1] - lobby - z for z in room_bands]),
        screen_minimum=float(floor), lobby_screen=lobby_floor,
        screened_room_target=sum(max(r["area"],policy_data["rooms"][k]["minimum"]) for k,r in p["rooms"].items()),
        free_after_screen=float(gross[1] - floor - lobby_floor), conflicts=below,
        not_yet_costed="新增交通、墙体、柱与几何损耗。负的目标余量只提示调整，不据此拒绝。",
    )
    people = peak * (1 + rational(brief["escorts"]))
    lobby_people = ceil(people * brief["dwell_minutes"] / 60)
    if brief["occupants"] != lobby_people or abs(rational(brief["room_net"]) - middle) > Fraction(1, 10000):
        raise ToolError("planning_source", "门厅同时人数或策划净面积与本版房表不一致")
    basis = dict(
        commission={k: p["commission09"][k] for k in ("beds", "total_m2", "floor_m2")},
        evidence="床位与规模来自委托。无实测客流、排班、设备表。不得按床位直接换算问诊量。",
        method="本层日独立人数与峰小时份额的模拟推算" if forecast else "本层直接峰小时假设，缺独立总量依据，须复核",
        duration="分钟含占室与周转。房数下界为向上取整(接触次数 × 单次分钟 ÷ 60 ÷ 利用率)。",
        capacities="时长由小时率反推。每科多一次接触只作敏感性试算，非要求加房。",
        area="面积区间和门厅为弹性目标。筛查下界取当前功能与设备规则，未经项目规范核实。",
    )
    return dict(version="planning/14b", basis=basis, by_activity=rows, area=area, lobby_people=lobby_people,
                screening_source=fingerprint(policy_data["rooms"]))


def verify_ledger(p):
    saved = p["brief"].get("balance")
    if saved is not None and saved != ledger(p):
        raise ToolError("planning_source", "房间、客流或面积来源已改变，请重核本版任务书。")
