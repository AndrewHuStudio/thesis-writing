"""Hourly planning assumptions. No inference from beds, areas or free-form prose."""

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction

from core.tools import ToolError, SHORT_TEXT, object_schema
from .group_brief import NAME, seq

POSITIVE = dict(type="number", exclusiveMinimum=0)
NONNEGATIVE = dict(type="number", minimum=0)
CAPACITY = object_schema(
    basis=SHORT_TEXT,
    without_consult=NONNEGATIVE,
    demand=seq(
        object_schema(
            activity=NAME,
            first=NONNEGATIVE,
            returns=NONNEGATIVE,
            per_room_hour=POSITIVE,
            utilization=POSITIVE | {"maximum": 1},
        ),
        1,
        30,
    ),
)


# Optional data are explicitly simulations. Do not invent a day total to fill a form.
CAPACITY["properties"]["day"] = object_schema(
    floor_unique=POSITIVE, hour_share=POSITIVE | {"maximum": 1}
)
CAPACITY["properties"]["demand"]["items"]["properties"]["minutes"] = POSITIVE
CAPACITY["description"] = (
    "可提供 day.floor_unique 本层日独立到诊及 hour_share 峰小时份额，相乘向上取整为 peak_hour。"
    "无可信日量时省略 day，说明峰时依据。不要为通过校验下调到诊。minutes 可省，含周转，不等于全程停留。"
    "高峰独立到诊 peak_hour 不含陪同。capacity.basis 说明本层模拟量来源、时窗与分科依据。without_consult 为该小时仅检查等不问诊人数。demand 对每种问诊用途各列一次，activity 照录用途，first 为本小时新到且需问诊的人，returns 是同一小时所有额外回诊接触次数，包括早先来访者回科。不要把后续时段的回诊也算在本小时。per_room_hour 是每间每小时服务率，utilization 为利用率(0,1]。按分科核对供需，不能用其他科室闲置能力抵消不足。"
)


def quantity(value, field):
    if type(value) not in (float, int) or value < 0 or not Decimal(str(value)).is_finite():
        raise ToolError("capacity", f"{field} 需非负有限数值")
    return Fraction(str(value))


def assess(peak_hour, rooms, plan):
    """First contacts of this arrival cohort plus all recontacts served in this hour."""
    if not plan:
        raise ToolError("capacity", "本版没有分用途小时供需依据，请由 Analyst 核对后发布。")
    arrivals = quantity(peak_hour, "peak_hour")
    only = quantity(plan["without_consult"], "without_consult")
    units = defaultdict(list)
    for key, room in rooms.items():
        if room["kind"] == "consultation":
            units[room["activity"]].append(key)
    rows = {row["activity"]: row for row in plan["demand"]}
    if not units or units.keys() != rows.keys() or len(rows) != len(plan["demand"]):
        missing = sorted(units.keys() - rows.keys())
        extra = sorted(rows.keys() - units.keys())
        raise ToolError(
            "capacity_scope",
            f"每项问诊用途恰好一行。缺 {missing}，多 {extra}，勿重复。" f"可用 {sorted(units)}",
            affected_entities=sorted(units),
        )
    errors, affected, by_use = [], [], {}
    demand = supply = initial = Fraction()
    for key, ids in sorted(units.items()):
        row = rows[key]
        first, back, rate, util = [
            quantity(row[k], key + "." + k) for k in ("first", "returns", "per_room_hour", "utilization")
        ]
        if rate <= 0 or not 0 < util <= 1:
            raise ToolError("capacity", key + " 每室服务率须为正，利用率须大于0且不超过1")
        need, available = first + back, len(ids) * rate * util
        demand += need
        supply += available
        initial += first
        by_use[key] = dict(rooms=len(ids), contacts=float(need), capacity=float(available))
        if need > available:
            from math import ceil
            n = ceil(need / (rate * util))
            errors.append(f"{key} 需{float(need):g}次，{len(ids)}间供{float(available):g}次。"
                          f"按每接触{float(60 / rate):.2f}分钟与利用率{float(util):.3g}，当前假设下至少{n}间")
            affected.extend(ids)
    if initial + only != arrivals:
        errors.insert(
            0,
            f"各用途首次接触合计{float(initial):g}人 + 仅检查等{float(only):g}人"
            f"须等于本层独立到诊{peak_hour}人",
        )
    if errors:
        raise ToolError(
            "capacity",
            f"未发布。高峰小时需求{float(demand):g}次，能力{float(supply):g}次。"
            + "。".join(errors)
            + "。复核来访构成、同窗回诊、分科排班或房表，避免重复计数。",
            affected_entities=sorted(affected),
            retry_unchanged=False,
            precondition="hourly_demand",
        )
    for item in by_use.values():
        item["share"] = item["contacts"] / float(demand) if demand else None
    return dict(
        window_minutes=60,
        patients=peak_hour,
        contacts=float(demand),
        capacity=float(supply),
        by_activity=by_use,
        assumptions=plan,
    )


def verified(brief):
    p = brief["problem"]
    saved = p["brief"].get("consultation")
    if not saved or assess(p["brief"]["peak_hour"], p["rooms"], saved["assumptions"]) != saved:
        raise ToolError("capacity_source", "须由 Analyst 提交本版已核算的分科供需。")
    from .planning_balance import verify_ledger

    verify_ledger(p)
    return brief
