"""Compile bounded, literal programme requirements from the immutable project only.

A source number indexes the non-empty clauses in the original commission. Neither
a proposed room schedule nor any user-supplied mapping is an input to this module.
"""
import re
from unicodedata import normalize

from core.data import fingerprint


ACTORS = {"患者": "patient", "医护": "staff", "医护人员": "staff", "洁物": "clean",
          "污物": "dirty", "标本": "specimen", "药品": "medicine"}
FIELDS = {"日量": "daily", "每日": "daily", "日接诊量": "daily", "首诊峰时": "first_peak",
          "首诊": "first_peak", "其他峰时": "other_peak", "其他": "other_peak"}
TERM = r"[\u4e00-\u9fffA-Za-z0-9_-]{1,40}"
METRIC = re.compile(r"(日接诊量|日量|每日|首诊峰时|首诊|其他峰时|其他)"
                    r"(?:为|:)?([0-9]{1,9}(?:\.[0-9]{1,6})?)(?:人次|人)?")
NUMBER = r"[0-9]{1,4}|[一二两三四五六七八九十]"
COUNT = re.compile(rf"({TERM}?)(至少|不少于|共|为)?({NUMBER})(?:间|室)")
PREFIX = re.compile(r"^(?:门诊|本层)?(?:必须增设|必须设置|必须设|须设置|需设置|必设|另设|增设|新增|"
                    r"应设置|应设|应提供|提供|设置|需设|须设|设有|含|包括|要求|设(?!备))[:]?")
SOFT = re.compile(r"建议|推荐|宜设|可选|可考虑|暂按|假设|估算|暂估|未知|待核|待定|待确认|未给|未定|约(?=\d)|参考")
ACTION = re.compile(r"必须|必设|另设|增设|新增|要求|设置|应设|需设|须设|应提供|至少|不得|禁止|务必")
# Geometry, outdoor connections and project background stay in the original
# project for the corresponding checks; they do not define indoor activity.
CONTEXT = re.compile(r"^(?:.{0,20}医院门诊$|模拟设计委托|所属.{0,25}医院|医院总建筑面积|"
                     r"本层面积|本次拟设计的.{0,16}面积|仅模拟委托|合成场地|以下尺寸|"
                     r"各边退线|第\d+边为|[a-zA-Z_-]+为.{0,16}接驳|场地预留)")


def clauses(commission):
    return [part.strip() for part in re.split(r"[。；;\n]+", commission) if part.strip()]


def _loads(text):
    first = METRIC.search(text)
    if not first:
        return None
    name = text[:first.start()].rstrip(":")
    if not re.fullmatch(TERM, name):
        return None
    targets = {}
    cursor = first.start()
    while cursor < len(text):
        match = METRIC.match(text, cursor)
        if not match or FIELDS[match[1]] in targets:
            return None
        targets[FIELDS[match[1]]] = float(match[2])
        cursor = match.end()
        if text[cursor:cursor + 1] == ",":
            cursor += 1
    return dict(kind="load", name=name, targets=targets)


def _journey(text):
    match = re.fullmatch(r"(.+?)从(.+)", text)
    if not match or match[1] not in ACTORS:
        return None
    stops = re.split(r"(?:依次)?(?:再到|再至|到|至|经|→)", match[2])
    if len(stops) >= 2 and all(re.fullmatch(TERM, item) for item in stops):
        return dict(kind="route", actor=ACTORS[match[1]], stops=stops)


def _functions(text):
    """A list names uses, not room types or fixed coordinates. Parentheses
    enumerate the individual services of a shared group."""
    explicit = PREFIX.match(text)
    if explicit:
        text = text[explicit.end():]
    count = COUNT.fullmatch(text)
    if count:
        word = count[3].replace("两", "二")
        n = int(word) if word.isdigit() else "一二三四五六七八九十".index(word) + 1
        if n and not ACTION.search(count[1]):
            return [dict(kind="function", name=count[1], count=n,
                         minimum=count[2] in ("至少", "不少于"))]
        return None
    if ACTION.search(text) or re.search(r"至少|不得|除外|不设|可不|替代|\d+(?:间|室|组)", text):
        return None
    if not (explicit or "、" in text or text.endswith("科门诊") or text.startswith("共享")):
        return None
    names = text.removesuffix("空间").split("、")
    if all(x.removesuffix("门诊").endswith("科") for x in names):
        return [dict(kind="department", name=x.removesuffix("门诊")) for x in names]
    # Flatten only non-nested enumerations; preserve their source clause.
    text = re.sub(r"[^、()]+\(([^()]+)\)", r"\1", text.removesuffix("空间"))
    result = []
    for phrase in text.split("、"):
        group = re.fullmatch(r"(.+?组)(.+)", phrase)
        attributes = dict(department=group[1]) if group else {}
        phrase = group[2] if group else phrase
        terms = re.split(r"[与及]", phrase)
        if len(terms) > 1:
            # A list of uses does not prescribe separate rooms.
            attributes["joint"] = phrase
        for term in terms:
            if not re.fullmatch(TERM, term):
                return None
            result.append(dict(kind="function", name=term, **attributes))
    return result


def bind(project, version):
    """Use the same identity as launch and the original snapshot's version.
    Unknown syntax remains visible locally and prevents certification.
    """
    result = dict(project=fingerprint({"project": project}), version=version, hard=[],
                  advice=[], assumptions=[], pending=[], context=[], unresolved=[])
    targets = {}
    for index, clause in enumerate(clauses(project["commission"])):
        text = re.sub(r"\s+", "", normalize("NFKC", clause))
        if (CONTEXT.match(text) and not ACTION.search(text) and not METRIC.search(text)
                and not any(actor + "从" in text for actor in ACTORS) and not COUNT.search(text)):
            key = "context"
            if "暂按" in text:
                key = "assumptions"
            elif "策划目标" in text or ("面积" in text and "约" in text):
                key = "advice"
            result[key].append(index)
            continue
        qualifier = SOFT.search(text)
        if qualifier:
            rest = text[qualifier.end():]
            # Never let a soft clause absorb a separate hard instruction.
            one_estimate = qualifier.start() == 0 and _loads(rest)
            before = text[:qualifier.start()]
            if (ACTION.search(before) or METRIC.search(before) or COUNT.search(before) or "从" in before or
                    (not one_estimate and re.search(r"[,、]", text)) or
                    re.search(r"必须|必设|不得|须设|应设", rest) or ACTION.search(rest, 1)):
                result["unresolved"].append(index)
            elif re.search(r"未知|待核|待定|待确认|未给|未定", text):
                result["pending"].append(index)
            elif re.search(r"假设|暂按|估算|暂估", text):
                result["assumptions"].append(index)
            else:
                result["advice"].append(index)
            continue
        quantity = _loads(text)
        trip = _journey(text)
        if quantity:
            current = targets.setdefault(quantity["name"], {})
            if any(field in current and current[field] != value for field, value in quantity["targets"].items()):
                result["unresolved"].append(index)
                continue
            current.update(quantity["targets"])
        if quantity or trip:
            items = [quantity or trip]
        elif METRIC.search(text) or "从" in text or re.search(r"日量|每日|峰时|首诊", text):
            items = None
        else:
            items = _functions(text)
        if not items:
            result["unresolved"].append(index)
        else:
            result["hard"].extend(dict(item, source=index) for item in items)

    result["unprovided"] = {
        item["name"]: sorted({"daily", "first_peak", "other_peak", "hours", "service_rate"}
                             - targets.get(item["name"], {}).keys())
        for item in result["hard"] if item["kind"] in ("department", "load")}
    return result
