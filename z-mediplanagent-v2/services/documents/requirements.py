"""Compile bounded, literal programme requirements from the immutable project only.

A source number indexes the non-empty clauses in the original commission. Neither
a proposed room schedule nor any user-supplied mapping is an input to this module.
"""
from fractions import Fraction
import re
from unicodedata import normalize

from infrastructure.data import fingerprint
from . import commission_tables, program_facts


ACTORS = {"患者": "patient", "医护": "staff", "医护人员": "staff", "洁物": "clean",
          "污物": "dirty", "标本": "specimen", "药品": "medicine"}
FIELDS = {"日量": "daily", "每日": "daily", "日接诊量": "daily", "首诊峰时": "first_peak",
          "首诊": "first_peak", "其他峰时": "other_peak", "其他": "other_peak",
          "开诊": "hours", "每人次": "minutes", "每工位每小时": "hourly_per_position"}
UNITS = {"hours": ("小时",), "minutes": ("分钟",), "hourly_per_position": ("人次", "人")}
TERM = r"[\u4e00-\u9fffA-Za-z0-9_-]{1,40}"
METRIC = re.compile(r"(" + "|".join(FIELDS) + r")(?:为|:)?([0-9]{1,9}(?:\.[0-9]{1,6})?)(人次|人|小时|分钟)?")
NUMBER = r"[0-9]{1,4}|[一二两三四五六七八九十]"
COUNT = re.compile(rf"({TERM}?)(至少|不少于|共|为)?({NUMBER})(?:间|室)")
# Only generic project descriptions may precede the verb. A department or
# a location qualifier could change the scope of every service that follows.
PREFIX = re.compile(r"^(?:(?:[小中大]型)?(?:综合(?:医院)?)?门诊部?|本层)?"
                    r"(?:必须增设|必须设置|必须设|须设置|需设置|必设|另设|增设|新增|"
                    r"应设置|应设|应提供|提供|设置|需设|须设|设有|含|包括|要求|设(?![备计]))[:]?")
SOFT = re.compile(r"建议|推荐|宜设|可选|可考虑|暂按|假设|估算|暂估|未知|待核|待定|待确认|未给|未定|约(?=\d)|参考")
ACTION = re.compile(r"必须|必设|另设|增设|新增|要求|设置|应设|需设|须设|应提供|至少|不得|禁止|务必")
# Geometry, outdoor connections and project background stay in the original
# project for the corresponding checks; they do not define indoor activity.
CONTEXT = re.compile(r"^(?:设计一(?:座|处|所|个)(?:单层|多层)?(?:[小中大]型)?(?:社区|综合(?:医院)?)?门诊部?$|"
                     r".{0,20}医院门诊$|模拟设计委托|所属.{0,25}医院|医院总建筑面积|"
                     r"(?:本层|首层)(?:建筑)?面积|本次拟设计的.{0,16}面积|仅模拟委托|合成场地|以下尺寸|"
                     r"各边退线|第\d+边为|[a-zA-Z_-]+为.{0,16}接驳|场地预留)")


# A supplementary permission to estimate does not supply a value. Consume
# only a complete grant and its reporting instructions, never an arbitrary tail.
TRIAL_GRANT = re.compile(
    r"(?:委托方|院方|建设单位|业主|我方)?(?:授权|同意|允许)(?:由)?"
    r"(?:设计团队|设计人员|设计方|设计单位|项目组)?(?:自行|自主|先行)?(?:试算|估算|测算)")
TRIAL_FIELD = (r"(?:各项|各类|各科|各科室|各服务点的?)?(?:开诊(?:时长|时间|小时数)|"
               r"服务(?:效率|率|时长)|单工位服务率|每人次(?:服务|接诊)?(?:时长|用时))")
TRIAL_FIELDS = re.compile(rf"{TRIAL_FIELD}(?:[、与及和,]{TRIAL_FIELD})*")
TRIAL_NOTE = re.compile(
    r"[,并及后]?(?:(?:提出|形成|列明|列出|说明|注明|标注|标明|以)(?:可复核的?)?"
    r"(?:(?:规划|设计|测算)?假设(?:和依据)?|(?:估算|计算|试算)?依据|待核(?:实)?|待确认)"
    r"|和待(?:核|确认)(?:状态)?|继续(?:完成|推进)?(?:本次|本轮)?(?:设计|方案)(?:交接|工作)?)")


def _trial_category(text):
    grant = TRIAL_GRANT.match(text)
    if not grant:
        return None
    fields = TRIAL_FIELDS.match(text, grant.end())
    if not fields:
        return "unresolved"
    offset = fields.end()
    while offset < len(text):
        note = TRIAL_NOTE.match(text, offset)
        if not note:
            return "unresolved"
        offset = note.end()
    return "assumptions"


def clauses(commission):
    return [part.strip() for part in re.split(r"[。；;\n]+", commission) if part.strip()]


def planning_measures(commission):
    """Preserve the stated scope. A single floor has no implied elevation or allocation."""
    measures = []
    for i, original in enumerate(clauses(commission)):
        cells = original.split("\t")
        if len(cells) >= 3 and re.fullmatch(r".{0,16}(?:床位|建筑面积|设计范围)", cells[0].strip()):
            original = "".join(cells[:2])
        text = re.sub(r"\s+", "", normalize("NFKC", original))
        text = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text)
        match = re.search(r"(\d+)(?:张住院床位|床)(?=\W|$|(?:综合)?医院)", text)
        if match:
            measures.append(dict(source=i, metric="beds", value=int(match[1]), unit="床",
                                 estimated="约" in text, approved_capacity=None))
        for fragment in text.replace("平方米", "m2").split(","):
            area = re.search(r"(\d+(?:\.\d+)?)(?:[–—~至-](\d+(?:\.\d+)?))?m2", fragment)
            if not area or ("面积" not in fragment and "单层" not in fragment) or program_facts.SPACE.search(fragment):
                continue
            scope = ("hospital" if any(t in fragment for t in ("医院总建筑面积", "全院总建筑面积")) else
                     "outpatient" if "门诊部建筑面积" in fragment else
                     "single_storey" if any(t in fragment for t in ("单层", "本层", "首层")) else "unspecified")
            measures.append(dict(source=i, metric="area", scope=scope, unit="m²",
                                 lower=float(area[1]), upper=float(area[2] or area[1]),
                                 estimated=any(t in fragment for t in ("约", "暂按")), floor=None))
    return measures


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
        field, value = FIELDS[match[1]], float(match[2])
        if match[3] not in UNITS.get(field, (None, "人次", "人")):
            return None
        if (field in UNITS and not value) or (field == "hours" and value > 24):
            return None
        targets[field] = value
        cursor = match.end()
        if text[cursor:cursor + 1] == ",":
            cursor += 1
    return dict(kind="load", name=name, targets=targets)


def _journey(text):
    match = re.fullmatch(r"(.+?)从(.+)", text)
    if not match or match[1] not in ACTORS:
        return None
    parts = re.split(r",(?:避开|不得穿过|不得经过|禁止穿越)", match[2], maxsplit=1)
    avoid = parts[1].split("、") if len(parts) == 2 else []
    if any(not re.fullmatch(TERM, item) or ACTION.search(item) or COUNT.search(item) for item in avoid):
        return None
    stops = re.split(r"(?:依次)?(?:再到|再至|到|至|经|→)", parts[0])
    if len(stops) >= 2 and all(re.fullmatch(TERM, item) for item in stops):
        return dict(kind="route", actor=ACTORS[match[1]], stops=stops, **({"avoid": avoid} if avoid else {}))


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
    text = text.removeprefix("共享").replace(",以及", "、")
    result = []
    for phrase in text.split("、"):
        group = re.fullmatch(r"(.+?组)(.+)", phrase)
        attributes = dict(department=group[1]) if group else {}
        phrase = group[2] if group else phrase
        terms = re.split(r"[与及]|(?<=[\u4e00-\u9fff]{2})和(?=[\u4e00-\u9fff]{2})", phrase)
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
    exclusions = []
    commission = "\n".join([project["commission"], *(row["text"] for row in project.get("supplements", ()))])
    parts = clauses(commission)
    original_count = len(clauses(project["commission"])) if project.get("supplements") else len(parts)
    categories, uses, table_facts = commission_tables.extract(project["commission"], clauses, _functions, _journey)
    result["hard"].extend(uses)
    for index, clause in enumerate(parts):
        if index in categories:
            category = categories[index]
            if category != "uses":
                result[category].append(index)
            continue
        text = re.sub(r"\s+", "", normalize("NFKC", clause))
        if index >= original_count and (category := _trial_category(text)):
            result[category].append(index)
            continue
        if program_facts.standalone(text):
            result["context"].append(index)
            continue
        if (re.fullmatch(r"##(?:功能空间|床位规模|建筑面积)", text)
                or (re.fullmatch(r"#[^#]{0,80}任务(?:书)?", text) and not ACTION.search(text))):
            result["context"].append(index)
            continue
        excluded = re.fullmatch(r"不设([\u4e00-\u9fff]{2,28})(?:\(0(?:床|间|室)\))?", text)
        if excluded:
            exclusions.append(excluded[1])
            continue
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
            combined = current | quantity["targets"]
            inconsistent_rate = ("minutes" in combined and "hourly_per_position" in combined and
                                 Fraction(str(combined["minutes"])) * Fraction(str(combined["hourly_per_position"])) != 60)
            if inconsistent_rate or any(field in current and current[field] != value
                                        for field, value in quantity["targets"].items()):
                result.setdefault("load_conflicts", {}).setdefault(quantity["name"], []).append(index)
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

    if uses:
        result["hard"].sort(key=lambda item: item["source"])
    if exclusions:
        result["exclusions"] = exclusions
        result["conflicts"] = sorted(set(exclusions) & {r.get("name") for r in result["hard"]})
    spatial, conflicts = program_facts.collect(parts)
    for key, rows in table_facts.items():
        if key == "circulation_review":
            rows = sorted(set(rows).union(spatial.get(key, ())))
        spatial[key] = rows
    if spatial:
        result["spatial"] = spatial
    if conflicts:
        result.setdefault("conflicts", []).extend(conflicts)
    if "source_sha256" in project:
        result["source_lines"] = [i for i, line in enumerate(commission.split("\n"), 1)
                                  for _ in clauses(line)]
    measures = planning_measures(commission)
    if measures or "source_sha256" in project:
        result["measures"] = measures
        for item in result["measures"]:
            if item["metric"] == "area" and item["lower"] > item["upper"]:
                result.setdefault("conflicts", []).append("area_range")
    if "supplements" in project:
        result["source_versions"] = [v for v, part in enumerate(
            [project["commission"], *(row["text"] for row in project["supplements"])], 1)
            for _ in clauses(part)]
    result["unprovided"] = {}
    departments = {item["name"] for item in result["hard"] if item["kind"] == "department"}
    for name in sorted(departments | targets.keys()):
        known = targets.get(name, {}).keys()
        missing = {"daily", "first_peak", "other_peak", "hours"} - known
        if not {"minutes", "hourly_per_position"} & known:
            missing.add("service_rate")
        result["unprovided"][name] = sorted(missing)
    return result
