"""Literal spatial requirements, indexed by clause. No inferred clinical or geometric defaults."""
import re
from unicodedata import normalize


COUNT = r"(?:\d{1,4}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])"
DIGITS = "零一二三四五六七八九"
AREA = r"\d+(?:\.\d+)?"
OUTDOOR = {"内庭": "courtyard", "内院": "courtyard", "庭院": "courtyard", "后院": "rear_yard"}
SPACE = re.compile(rf"({COUNT})[处个](?:约?{AREA}m2的?)?({'|'.join(OUTDOOR)}|[\u4e00-\u9fff]{{0,8}}?景观)")
QUALIFIED = re.compile(r"建议|宜设|可选|可考虑|待定|无需|无须|不设|不保留|取消|不要求|不必")
CAPACITY = re.compile(r"(?:^|,)([\u4e00-\u9fffA-Za-z0-9_-]{1,40}?)(?:仅保留规模)?,"
                      r"(?:未核实用途前|用途未核实前|用途未确认前)(?:不分配|不计入|不得计入)接诊能力")
OBSERVATION = re.compile(rf"(?:共安排|合计|本层共|本层设置)({COUNT})个(?:短时)?观察位")
PER_ROOM = re.compile(rf"(?:^|,)([^,、]{{1,40}}?)各(?:设置|设)({COUNT})个(?:短时)?观察位")
INDOOR = re.compile(rf"(?:合计|总计|共)({COUNT})个室内(?:单元|空间)")
ROOMS = re.compile(rf"房间级单元(?:共|合计)?({COUNT})个")
OTHER = re.compile(rf"另有({COUNT})个室内(?:交通|公共|服务)[\u4e00-\u9fff]{{0,10}}单元")
WAITING = re.compile(rf"(?:^|,)({COUNT})[处个]([^,、]{{0,26}}?(?:等候|候诊|等待)[区厅室]?)"
                     r"(?:各有|均有|各自有)明确服务对象(?=,|$)")


def number(word):
    if word.isdigit():
        return int(word)
    word = word.replace("两", "二")
    if "十" not in word:
        return DIGITS.index(word)
    tens, units = word.split("十")
    return 10 * DIGITS.index(tens or "一") + DIGITS.index(units or "零")


def standalone(text):
    """Consume only a whole spatial clause, never suppress another instruction."""
    text = text.replace("平方米", "m2")
    if CAPACITY.fullmatch(text) or WAITING.fullmatch(text):
        return True
    if text.startswith(("保留", "须保留", "需保留", "必须保留")):
        return bool(SPACE.search(text) and re.fullmatch(
            rf"(?:必须|须|需)?保留X(?:[、和与及]X)*(?:的采光与休憩功能)?(?:,合计(?:参考)?约?{AREA}m2)?",
            SPACE.sub("X", text)))
    return False


def observation_split(text, source):
    """Accept a complete, explicitly itemized list following an observation total."""
    if "其中" not in text:
        return []
    rules = []
    for section in text.split("其中", 1)[1].split(",", 1)[0].split("、"):
        match = re.fullmatch(rf"(.+?)(各)?({COUNT})个", section)
        if not match:
            return []
        names = re.split("[和及与]", match[1]) if match[2] else [match[1]]
        for name in names:
            if not name:
                return []
            rules.append(dict(source=source, service=name, count=number(match[3])))
    return rules


def collect(parts):
    spaces, references, exclusions, observations, counts = {}, [], [], [], []
    allocations = []
    waiting, review = [], []
    conflicts = []
    for i, clause in enumerate(parts):
        text = re.sub(r"\s+", "", normalize("NFKC", clause)).replace("平方米", "m2")
        requirement = WAITING.search(text)
        if requirement and not QUALIFIED.search(text):
            waiting.append(dict(source=i, count=number(requirement[1]), function=requirement[2]))
        if re.search(r"不必穿过|避开|分别到达|分开.{1,40}路径|独立工作联系", text) and "从" not in text:
            review.append(i)
        for match in CAPACITY.finditer(text):
            exclusions.append(dict(source=i, function=match[1]))
        match = INDOOR.search(text)
        if match and not QUALIFIED.search(text):
            item = dict(source=i, total=number(match[1]))
            rooms, other = ROOMS.search(text), OTHER.search(text)
            if rooms and other:
                item.update(rooms=number(rooms[1]), other=number(other[1]))
                if item["rooms"] + item["other"] != item["total"]:
                    conflicts.append("indoor_count")
            counts.append(item)
        observation = OBSERVATION.search(text)
        if not observation and "观察位" in text:
            observation = re.search(rf"观察位,合计({COUNT})个(?:,|$)", text)
        if observation and not QUALIFIED.search(text):
            observations.append(dict(source=i, count=number(observation[1])))
            allocations.extend(observation_split(text[observation.end():], i))
        per_room = PER_ROOM.search(text)
        if per_room and not QUALIFIED.search(text):
            allocations.append(dict(source=i, each_function=per_room[1], count=number(per_room[2])))

        matches = list(SPACE.finditer(text))
        if not matches or QUALIFIED.search(text):
            continue
        kinds = list(dict.fromkeys(OUTDOOR.get(m[2], "landscape") for m in matches))
        if "保留" in text or "室外留白" in text or "不计入室内面积" in text:
            for m in matches:
                kind, count = OUTDOOR.get(m[2], "landscape"), number(m[1])
                if not count:
                    continue
                row = spaces.setdefault(m[2], dict(kind=kind, label=m[2], count=count, sources=[], uses=[]))
                if row["count"] != count:
                    conflicts.append("outdoor_count")
                if i not in row["sources"]:
                    row["sources"].append(i)
                for term, use in (("采光", "daylight"), ("休憩", "rest")):
                    if term in text and use not in row["uses"]:
                        row["uses"].append(use)
        areas = [a for fragment in text.split(",") if SPACE.search(fragment) or fragment.startswith("合计")
                 for a in re.findall(rf"({AREA})m2", fragment)]
        if len(areas) == 1 and (len(kinds) == 1 or "合计" in text):
            references.append(dict(source=i, kinds=kinds, area_m2=float(areas[0])))

    if len({row["total"] for row in counts}) > 1:
        conflicts.append("indoor_count")
    if len({row["count"] for row in observations}) > 1:
        conflicts.append("observation_count")
    result = dict(outdoor=list(spaces.values()), outdoor_areas=references, exclusions=exclusions,
                  observations=observations, observation_allocations=allocations, indoor_counts=counts,
                  waiting=waiting, circulation_review=review)
    return {k: v for k, v in result.items() if v}, sorted(set(conflicts))
