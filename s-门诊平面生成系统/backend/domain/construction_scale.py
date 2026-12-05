"""Translate a stated construction scale into a first-floor area budget in metres."""
from math import ceil, isfinite
import re
from unicodedata import normalize

from domain.inputs import DesignError
from domain.quantities import NUM, number


def empty_schedule(program):
    return not program or (isinstance(program, dict) and program.get("rooms") == [] and
                           not any(value for key, value in program.items() if key != "rooms"))


def ordinary_outpatient_request(state):
    """Recognize an empty-brief, ordinary outpatient schedule request without losing extra requirements."""
    if not state.get("building_setback") or not empty_schedule(state.get("program")):
        return False
    if any(state.get(k) for k in ("floor", "brief", "boundary", "upload")):
        return False
    message = normalize("NFKC", state.get("message") or "").strip().rstrip("。")
    return bool(re.fullmatch(rf"(?:请)?(?:按)?普通门诊(?:单区)?(?:首层|一层)(?:建筑面积|面积|建面)?"
                             rf"\s*({NUM})\s*(?:m2|平方米)[,，\s]*(?:请)?(?:拟定|拟|编制)(?:一份)?"
                             rf"(?:可编辑的)?(?:空间|房间)?清单", message, re.IGNORECASE))


def positive(value, label):
    if type(value) not in (int, float) or not isfinite(value) or value <= 0:
        raise DesignError(f"{label}须为正数。")
    return value


def scale_from_request(request):
    if "construction_scale" in request:
        raw = request["construction_scale"]
        if not isinstance(raw, dict):
            raise DesignError("建设规模须注明首层或全楼的建筑面积。")
        return raw
    text = normalize("NFKC", request.get("message") or "")
    # Only match an explicitly scoped floor/building area, e.g. 首层建筑面积250平方米.
    pattern = rf"(首层|一层|全楼|整栋|全院)(?:总)?(?:建筑面积|建面|面积)?[为约暂按按取是：:\s]*({NUM})\s*(?:平方米|m2)"
    matches = re.findall(pattern, text, re.IGNORECASE)
    share = re.search(r"(?:首层|一层)(?:面积)?(?:暂)?(?:占|按)(?:全楼|总建面|总面积)?\s*(\d+(?:\.\d+)?)\s*%", text)
    if len(matches) > 1:
        floors = {number(value) for label, value in matches if label in {"首层", "一层"}}
        totals = {number(value) for label, value in matches if label not in {"首层", "一层"}}
        if len(totals) == len(floors) == 1:
            total = positive(totals.pop(), "全楼建筑面积")
            first = positive(floors.pop(), "首层建筑面积")
            return dict(scope="whole_building", area_m2=total, first_floor_share=first / total)
        raise DesignError("出现多个建设面积，请明确本次采用的全楼与首层预算。")
    if len(matches) == 1:
        label, value = matches[0]
        scale = dict(scope="first_floor" if label in {"首层", "一层"} else "whole_building", area_m2=number(value))
        if share and scale["scope"] == "whole_building":
            scale["first_floor_share"] = float(share[1]) / 100
        return scale
    return None


def allocate_scale(scale, buildable):
    if scale.get("scope") != "whole_building" or "first_floor_share" in scale:
        return scale
    # A changeable design assumption when no floor allocation has yet been given.
    floors = max(3, ceil(positive(scale.get("area_m2"), "全楼建筑面积") / buildable))
    return dict(scale, first_floor_share=1 / floors, assumed_equal_floors=floors,
                allocation_note=f"缺少楼层分配，暂按 {floors} 个等面积楼层估算，首层占 1/{floors}，请核对。")


def floor_area(scale, buildable):
    scope = scale.get("scope")
    if scope == "beds":
        raise DesignError("床位数不能单独换算首层面积，请补充首层面积或全楼面积和首层分配依据。")
    scale = allocate_scale(scale, buildable)
    area = positive(scale.get("area_m2"), "建设面积")
    if scope == "first_floor":
        gross = area
    elif scope == "whole_building":
        share = positive(scale.get("first_floor_share"), "全楼面积分配给首层的比例")
        if share > 1:
            raise DesignError("首层面积比例须在 0 到 1 之间。")
        gross = area * share
    else:
        raise DesignError("请注明建设规模为全楼建筑面积还是首层建筑面积。")
    if gross > buildable + .01:
        raise DesignError(f"面积预算冲突：首层 {gross:g} m² 超过退线可建范围 {buildable:g} m²。")
    return gross


def room_budget(scale, limits, rooms, corridor, reserve):
    scale = allocate_scale(scale, limits["buildable_area_m2"])
    gross = floor_area(scale, limits["buildable_area_m2"])
    if any(type(v) not in (int, float) or not isfinite(v) or v < 0 for v in (corridor, reserve)):
        raise DesignError("交通及墙体机动预留面积须为非负数。")
    low, high = (sum(r[key] for r in rooms) if all(r[key] is not None for r in rooms) else None
                 for key in ("min_area_m2", "max_area_m2"))
    mid = (low + high) / 2 if low is not None and high is not None else None
    if sum(r["min_area_m2"] or 0 for r in rooms) + corridor + reserve > gross + .01:
        raise DesignError("面积预算冲突：房间净面积下限与交通、墙体机动预留之和超过首层建面。")
    return dict(scale=scale, gross_m2=gross, **limits, net_min_m2=low, net_max_m2=high,
                net_mid_m2=mid, circulation_allowance_m2=corridor, wall_reserve_m2=reserve,
                unallocated_m2=round(gross - corridor - reserve - mid, 2) if mid is not None else None)
