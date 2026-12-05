"""Review the selected site and agree on a basis for conceptual topology in chat."""

import copy
import math
import re
from itertools import pairwise

from shapely.geometry import LineString, Point

from domain.floor_draft import entry_boundary, floor_review_hash, marked_entries, positive, refresh
from domain.inputs import DesignError
from domain.site_capacity import site_context


LABELS = {
    "location": r"项目地点|项目位置|地点|位置|地址|地区",
    "access": r"周边及道路|周边道路|周边环境|外部条件|周边|道路|外部交通",
    "hospital_type": r"医院类型|项目类型|医院性质|类型",
    "beds": r"住院床位数|住院床位|床位数|床位",
    "scope": r"首层功能|首层范围|服务范围|功能",
    "floor_area_m2": r"首层目标建筑面积|首层建筑面积|首层面积|目标面积",
}
FIELD = re.compile(rf"(?:^|[\s，,。；;])({'|'.join(p for pattern in LABELS.values() for p in pattern.split('|'))})\s*[:：]\s*")
AREA = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:m²|m2|㎡|平方米|平米|平|平方)", re.I)
BED_COUNT = re.compile(r"([0-9][0-9,]*|[零〇一二两三四五六七八九十百千万]+)\s*(?:张\s*)?床")
HOSPITAL = re.compile(r"综合医院|综合性医院|(?:[^，。；\s]{0,12})专科医院|社区卫生服务中心|独立门诊(?:部)?|门诊中心|门诊部")
ACCEPT = re.compile(r"(?:确认(?:以上|这版|这些)?(?:依据|信息|需求|设定|条件)?|没问题|都可以|没意见|同意|可以|对|是|都对|好的?|OK)[。！!.\s]*", re.I)
UNKNOWN = re.compile(r"(?:(?:这些|周边|场地|地点|资料|信息|我|目前|暂时)\s*)*(?:没有(?:资料|信息)?|不详|未知|不清楚|未定|待定|暂无|不知道|待核验)[。！!.\s]*")
LOCATION = re.compile(r"(?:位于|坐落于|项目在|场地在)\s*([^，,。；;\n]+)")
ACCESS = re.compile(r"(?:东|西|南|北)(?:面|侧|边|向)?.{0,12}(?:路|街|落客|车行|人行|入口|出口)")
SCOPE = re.compile(r"首层(?:主要)?(?:包括|设置|布置|安排|包含|有)\s*([^。；;\n]+)")
PROVISIONAL = re.compile(r"暂按概念|先按概念|先做概念|允许场地条件暂缺|暂按未知周边")
BEDLESS = re.compile(r"不设(?:置)?(?:住院|床位)|无(?:住院|床位)|仅(?:做|设)?门诊|只(?:做|设)?门诊")
QUESTIONS = {
    "location": "项目位于哪个城市或片区？请告诉我项目地点。地点暂缺时，可以回复「先按概念」，我会把场地资料缺口留在拓扑依据里。",
    "access": "主要道路、车行和落客分别从哪一侧接入？可以直接描述「周边及道路：东侧城市道路，北侧巷道」。缺少这部分信息时，也可以回复「先按概念」。",
    "hospital_type": "这是一所什么类型的医院？例如综合医院、某类专科医院、社区卫生服务中心或独立门诊。",
    "beds": "医院计划设置多少张住院床位？仅做门诊时，可以回复「不设住院」。",
    "scope": "首层要组织哪些功能？请说明门诊之外是否纳入急诊、检查、住院到达或后勤，也可以补充日门诊量。",
    "floor_area_m2": "首层目标建筑面积是多少？例如「首层面积：2800 平方米」。",
}


def bed_number(text):
    if BEDLESS.search(text):
        return 0
    match = BED_COUNT.search(text)
    token = match[1] if match else text.strip()
    if token.replace(",", "").isdecimal():
        return int(token.replace(",", ""))
    digits = dict(zip("零一二三四五六七八九", range(10))) | {"两": 2, "〇": 0}
    units = {"十": 10, "百": 100, "千": 1000}
    if not token or any(c not in digits and c not in units for c in token):
        return None
    if all(c in digits for c in token):
        return int("".join(str(digits[c]) for c in token))
    total, digit = 0, 0
    for c in token:
        if c in digits:
            digit = digits[c]
        else:
            total += (digit or 1) * units[c]
            digit = 0
    return total + digit


def area_number(text):
    match = AREA.search(text)
    number = (match[1] if match else text.strip()).replace(",", "")
    if re.fullmatch(r"\d+(?:\.\d+)?", number):
        value = float(number)
        if math.isfinite(value) and value > 0:
            return value
    return None


def answer_fields(text, asked):
    answers = {}
    parts = list(FIELD.finditer(text))
    for i, field in enumerate(parts):
        end = parts[i + 1].start() if i + 1 < len(parts) else len(text)
        value = text[field.end():end].strip(" ，,。；;\n")
        key = next(key for key, pattern in LABELS.items() if re.fullmatch(pattern, field[1]))
        if not value or UNKNOWN.fullmatch(value):
            continue
        if key == "beds":
            value = bed_number(value)
        elif key == "floor_area_m2":
            value = area_number(value)
        if value is not None:
            answers[key] = value
    if BED_COUNT.search(text) or BEDLESS.search(text):
        if (beds := bed_number(text)) is not None:
            answers.setdefault("beds", beds)
    if match := HOSPITAL.search(text):
        answers.setdefault("hospital_type", match[0])
    if match := LOCATION.search(text):
        answers.setdefault("location", match[1].strip())
    if access := [part.strip() for part in re.split(r"[，,。；;\n]", text) if ACCESS.search(part)]:
        answers.setdefault("access", "；".join(access))
    if match := SCOPE.search(text):
        answers.setdefault("scope", match[1].strip())
    if not parts and not UNKNOWN.fullmatch(text) and not ACCEPT.fullmatch(text) and not PROVISIONAL.search(text):
        if asked == "beds":
            if (value := bed_number(text)) is not None:
                answers.setdefault(asked, value)
        elif asked == "floor_area_m2":
            if (value := area_number(text)) is not None:
                answers.setdefault(asked, value)
        elif asked in ("location", "access", "hospital_type", "scope"):
            answers.setdefault(asked, text.strip())
    return answers


def entry_groups(site):
    ring = site["setback"]["ring_m"]
    edges = [LineString(pair) for pair in pairwise(ring)]
    groups = {}
    entries = marked_entries(site)
    for row in entries:
        point = Point(row["point_m"])
        i = min(range(len(edges)), key=lambda n: edges[n].distance(point))
        groups.setdefault(i + 1, []).append(row["name"])
    return groups, entries


def area_relation(values, geometry, account):
    goal = values.get("floor_area_m2")
    if not positive(goal):
        return None
    limit = geometry["buildable_area_m2"]
    if goal > limit:
        return f"首层目标 **{goal:,.2f} m²** 超过退线内范围 **{limit:,.2f} m²**。请调整首层面积，或说明哪些功能可以安排到其他楼层。"
    net = account.get("scheduled_net_m2")
    if positive(net) and goal < net:
        return f"首层目标 **{goal:,.2f} m²** 低于当前房间净面积合计 **{net:,.2f} m²**。请调整目标，或先修订首层房间清单。"
    return None


def site_analysis(values, geometry, groups):
    land, limit = geometry["site_area_m2"], geometry["buildable_area_m2"]
    area = f"用地红线内约 **{land:,.2f} m²**，建筑退线内约 **{limit:,.2f} m²**（占用地 {limit / land:.1%}）。退线面积是可排布范围，首层实际建筑面积需结合建筑占地和场地条件再定。"
    if positive(values.get("floor_area_m2")):
        target = values["floor_area_m2"]
        if target <= limit:
            area += f" 按当前首层目标 **{target:,.2f} m²**，账面比退线范围少 **{limit - target:,.2f} m²**。这部分空间要结合落客、步行通道及后勤接入再安排。"
        else:
            area += f" 当前首层目标 **{target:,.2f} m²** 已超出这个范围。"
    if groups:
        positions = "；".join(f"退线第 {i} 边有{'、'.join(names)}" for i, names in groups.items())
        entries = f"按 Rhino 退线折线顺序，{positions}。"
        shared = ["、".join(names) for names in groups.values() if len(names) > 1]
        if shared:
            entries += f" {'；'.join(shared)}位于同一侧，建议先核对各自接入道路，再判断是否需要分开落客或独立到达。"
        else:
            entries += " 入口落在不同边，可先分别组织到达，再依据实际道路与场地通行能力核对分流。"
    else:
        entries = "当前入口位置仍待补充，下面的分析先用于核对场地和运营条件。"
    return f"{area}\n\n{entries}"


def project_review(draft, request):
    site = draft["site"]
    entry_boundary(site)
    geometry = site_context({"floor": draft})
    groups, entries = entry_groups(site)
    project = draft["project"]
    prior = request.get("dialogue") or {}
    if not isinstance(prior, dict) or not isinstance(prior.get("values", {}), dict):
        raise DesignError("场地讨论记录已失效，请重新分析场地。")
    values = copy.deepcopy(prior.get("values") or {
        "location": project.get("location"), "hospital_type": project.get("hospital_type"),
        "beds": project.get("beds"), "floor_area_m2": draft["budget"].get("total_m2"),
        "access": (project.get("site_review") or {}).get("access"),
        "scope": (project.get("site_review") or {}).get("scope"),
    })
    text = request.get("text") or ""
    if not isinstance(text, str) or len(text) > 2000:
        raise DesignError("请输入 1–2,000 字的场地或医院条件。")
    text = text.strip()
    for field in ("location", "hospital_type", "scope", "access"):
        if not isinstance(values.get(field), str) or re.fullmatch(r"(?:暂无|未定|待定|未知|不详|待确认|待补充|待核验)", values[field].strip()):
            values[field] = None
    asked = prior.get("asked")
    assumed_site = prior.get("assumed_site") is True or bool(PROVISIONAL.search(text))
    if text and not ACCEPT.fullmatch(text):
        values.update(answer_fields(text, asked))
    if not positive(values.get("floor_area_m2")):
        values["floor_area_m2"] = None
    if type(values.get("beds")) is not int or values["beds"] < 0:
        values["beds"] = None
    state = dict(values=values, assumed_site=assumed_site)

    def respond(message, phase, field=None, **extra):
        return dict(status="site_dialogue", message=message, dialogue=state | dict(phase=phase, asked=field), **extra)

    analysis = site_analysis(values, geometry, groups) if not prior else ""
    site_missing = [key for key in ("location", "access") if not values.get(key)]
    required = ([] if assumed_site else site_missing) + [
        key for key in ("hospital_type", "beds", "scope", "floor_area_m2") if values.get(key) is None]
    if required:
        key = required[0]
        return respond("\n\n".join(filter(None, [analysis, QUESTIONS[key]])), "collect", key)
    if issue := area_relation(values, geometry, draft["area_account"]):
        return respond(issue + "\n\n可以在聊天里输入新的首层面积。", "collect", "floor_area_m2")
    names = "、".join(row["name"] for row in entries) or "待确认"
    missing = "、".join({"location": "项目地点", "access": "周边道路及接入"}[key] for key in site_missing)
    caveat = f"\n- 待核验：{missing}，本轮作为概念阶段的缺口保留。" if missing else ""
    summary = (f"我会按这版信息组织首层概念拓扑：\n\n"
               f"- 项目：{values['hospital_type']}，住院床位 {values['beds']} 张。\n"
               f"- 场地：{values.get('location') or '待核验'}。{values.get('access') or '周边接入待核验'}。"
               f"退线内约 {geometry['buildable_area_m2']:,.2f} m²。\n"
               f"- 首层目标：{values['floor_area_m2']:,.2f} m²；功能范围为{values['scope']}。\n"
               f"- 空间清单：沿用当前 {len(draft['departments'])} 个部门、{len(draft['spaces'])} 项空间要求。"
               "如果床位或服务范围与房间清单不一致，应先修订清单。\n"
               f"- 到达依据：{names}。先组织患者到达、医护及后勤关系，再核对各流线需要分开的地方。"
               f"{caveat}")
    if prior.get("phase") != "review" or not ACCEPT.fullmatch(text):
        return respond("\n\n".join(filter(None, [analysis, summary, "请回复「确认」或直接告诉我哪一项需要改。"])), "review")
    facts = {field: values.get(field) for field in ("location", "hospital_type", "beds")}
    if any(project.get(field) != value for field, value in facts.items()):
        draft["approvals"].pop("standards", None)
    project.update(facts)
    draft["budget"]["total_m2"] = values["floor_area_m2"]
    draft["approvals"].pop("release", None)
    refresh(draft)
    project["site_review"] = dict(input_hash=floor_review_hash(draft), scope=values["scope"], access=values.get("access"),
                                  floor_area_m2=values["floor_area_m2"], source="建筑师聊天确认", pending=site_missing)
    return respond(summary + "\n\n建议下一步开始**概念拓扑**，先核对各功能、分区和流线之间的关系。"
                   "回复「开始概念拓扑」即可。正式交接前还需要核查面积账及适用规范。", "ready", draft=draft)
