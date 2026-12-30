"""Read tab-separated planning tables without treating all narrative as a room list.

The immutable text remains authoritative. Only a recognised column heading opens
a table. Each value links to the original clause, not a reformatted transcript.
"""
import re
from unicodedata import normalize

from . import commission_narrative as narrative
from .journeys import narrative_steps


def compact(text):
    text = re.sub(r"\s+", "", normalize("NFKC", text))
    return re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text)


def _header(cells):
    if len(cells) == 3:
        group, subject, _ = cells
        if group in ("功能分区", "科室", "功能组团") and re.search("房间|用房|设施", subject):
            return "uses"
        if group in ("场景", "使用场景") and re.search("路线|流线|行程", subject):
            return "scenarios"
        if group in ("项目", "指标") and re.search("规模|数量|指标值", subject):
            return "scale"
    if len(cells) == 4:
        if "参考" in cells[1] and "参考" in cells[2]:
            return "reference"
        if cells[0] == "方位" and "退距" in cells[2]:
            return "site"


def _named_uses(items):
    """Restore a shared noun for short coordinated modifiers, retaining the source phrase."""
    for item in items:
        joint = item.get("joint")
        name = item["name"]
        if joint and joint.startswith(name) and name.endswith("科") and joint.endswith("科诊室"):
            item["name"] = name + "诊室"
            yield item
            continue
        if joint and joint.startswith(name) and len(name) <= 2:
            for suffix in ("卫生间", "用房", "休息区"):
                if joint.endswith(suffix) and not name.endswith(("室", "区", "厅", "间", "库", "梯")):
                    item["name"] = name + ("区" if suffix == "休息区" else suffix)
                    break
        yield item


def _quoted_uses(items, raw, source):
    """A normalised room use may have no literal occurrence on its own."""
    named = []
    for item in _named_uses(items):
        label = item.get("joint", item["name"])
        if label not in raw:
            # Preserve spaces in the original short phrase, never an arbitrary
            # cell or the neighbouring instructions. Reject ambiguous rewrites.
            match = re.search(r"\s*".join(map(re.escape, label)), raw)
            if not match:
                return []
            item["literal"] = match[0]
        named.append(dict(item, source=source))
    return named


def table_functions(contract):
    """Expose only the verified checklist in the original source order."""
    sources = set(contract.get("spatial", {}).get("function_sources", ()))
    for item in contract.get("hard", ()):
        if item["kind"] == "function" and item["source"] in sources:
            quote = item.get("literal", item.get("joint", item["name"]))
            yield dict(source=item["source"], zone=item["zone"], name=item["name"], quote=quote)


def _scene(label, route, sources):
    actors = []
    text = label + route
    for term, actor in (("洁物|清洁物", "clean"), ("污物|污洗", "dirty"),
                        ("医护|医生|护士", "staff"), ("标本", "specimen"), ("药品", "medicine")):
        if re.search(term, text):
            actors.append(actor)
    if re.search("患者|就诊|复诊|急症|患儿|病人", text):
        actors.append("patient")
    if not actors:
        return None
    count = len(actors)
    branches = re.search(r"分别(?:说明|绘制|标明)([^,。]+)", route)
    if branches:
        count = max(count, len(re.split("[、及和]", branches[1])))
    return dict(source=sources[0], review_sources=sources[1:], actors=actors, count=count)


def _visits(text, source, metric):
    # A stated whole-department total never becomes a floor total. This also
    # preserves work outside the commission, without making it a new service.
    for piece in re.split(r"[,;]|(?<=人次)(?:、|(?=首层|本层|门诊部))", text):
        piece = re.sub(r"^(?:其中)?(?:首层|本层)按(?=[\u4e00-\u9fff])", "", piece)
        match = re.search(r"(?:^|其中)(门诊部|首层|本层|[\u4e00-\u9fff]{1,24}?)(约)?(\d+)人次(另计)?", piece)
        if not match:
            continue
        label, approx, number, separate = match.groups()
        label = label.removeprefix("其中")
        scope = {"门诊部": "outpatient", "首层": "single_storey", "本层": "single_storey"}.get(label, "department")
        if separate:
            scope = "external"
        row = dict(source=source, metric=metric, scope=scope, value=int(number),
                   estimated=bool(approx) or "估算" in text)
        if scope in ("department", "external"):
            row["name"] = label
        yield row


# Explicit obligations that require the existing literal parser must never be
# consumed by a heading, a prose prefix, or an adjacent cell.
RESTRICTED = re.compile(
    r"必须|禁止|不允许|不设|至少.{0,8}(?:间|室)|不得(?!占用)|须设|应设|应提供(?!连续的步行)"
    r"|[0-9一二两三四五六七八九十]+(?:间|个房间)|每日\d|日量\d|(?:患者|医护|洁物|污物|标本|药品)从")
HEADING = re.compile(
    r"(?:[一二三四五六七八九十]+、.{1,32}|[图表]\d+.{1,60}|.{1,50}设计任务书"
    r"|〔PDF第[0-9]+页(?:为附图,图面另核)?〕|设计分工|主要设计依据|提交成果|.{1,12}(?:用房估算|接待安排))")
BACKGROUND = re.compile(
    r"我方拟|设计范围见|请结合场地|.{1,15}人口密集|项目拟选址|根据.{1,25}统计|本项目核心服务人口"
    r"|规模依据|本项目取约|服务人口、|用地.{1,5}角|.{1,10}设计范围由|其余.{1,20}用地|退距均由"
    r"|图中粗实线|设计单位可调整|实际工程|本次仅提交|.{1,30}由院区另行统筹|首层应同时满足"
    r"|表中数量|请根据开诊|院方不指定|场地关系图|可直接使用|首层平面图|另附流线图|文件要求"
    r"|设计范围外|.{0,25}按《|.{0,25}分别执行《")
REVIEW = re.compile(
    r"到院患者|.{1,16}应能在本层|请分别估算|.{1,10}候诊区按|若有.{1,35}同时等候|另行考虑"
    r"|排队|交叉|候诊|等候|流线|转运|入口|分诊|分流|接驳|步行|落客|交通|通道|门禁|取药"
    r"|采血|回诊|轮椅|药品|后勤|污物|洁物|到达|离院|转诊|推床|通行|人群|车位|路口")


def extract(commission, clauses, functions, journey):
    """Return classifications, mandatory uses and non-certified scenario evidence."""
    lines = commission.split("\n")
    if not any(_header([compact(c) for c in line.split("\t")]) for line in lines if "\t" in line):
        return {}, [], {}
    categories, uses, scenarios, demand = {}, [], [], []
    narratives = []
    review = set()
    table = None
    continued = False
    cursor = 0
    for line in lines:
        parts = clauses(line)
        indices = list(range(cursor, cursor + len(parts)))
        cursor += len(parts)
        if not parts:
            continue
        cells = [compact(c) for c in line.split("\t")]
        kind = _header(cells)
        if kind:
            table = kind
            categories[indices[0]] = "context"
            continued = False
            continue
        if len(cells) == 1:
            table = None
        first = indices[0]
        if table == "uses" and len(cells) == 3:
            # The first two cells share a clause in tab-separated input.
            name, value, _ = cells
            value = value.rstrip("。")
            if (not name or "。" in value or RESTRICTED.search(value)
                    or RESTRICTED.search(cells[-1]) and len(indices) == 1):
                categories[first] = "unresolved"
            elif re.search("建议|推荐|宜设|可选|可考虑|待定|待核|参考", value):
                # Mixed lists do not tell us which proposed uses are mandatory.
                categories[first] = "unresolved"
            else:
                items = functions("设置" + value)
                if not items or any(item["kind"] != "function" for item in items):
                    categories[first] = "unresolved"
                else:
                    named = _quoted_uses(items, line.split("\t")[1], first)
                    # A functional zone identifies a source row. It need not be a service pool.
                    uses.extend(dict(item, zone=name) for item in named)
                    categories[first] = "uses" if named else "unresolved"
            review.update(indices)
        elif table == "scenarios" and len(cells) == 3:
            route = cells[1].rstrip("。")
            literal = journey(route)
            row = _scene(cells[0], route, indices)
            if (row and route and (literal or not RESTRICTED.search(route))
                    and not (RESTRICTED.search(cells[-1]) and len(indices) == 1)):
                if literal:
                    row["actors"] = [literal["actor"]]
                    row["count"] = 1
                    uses.append(dict(literal, source=first, scenario_source=first))
                else:
                    row["review_required"] = True
                    if row["count"] == 1:
                        narratives.append((row, route))
                scenarios.append(row)
                categories[first] = "context"
            else:
                categories[first] = "unresolved"
            review.update(indices)
        elif table == "reference" and len(cells) == 4 and re.search(r"\d", cells[1]):
            if not RESTRICTED.search(cells[-1]):
                categories[first] = "advice"
                review.add(first)
        elif table == "site" and len(cells) == 4 and re.fullmatch("[东南西北]{1,2}侧", cells[0]):
            access_limit = re.fullmatch(r"[东南西北]{1,2}侧不设(?:车行|人行|机动车)(?:出入口|入口|出口)", cells[-1].split("。", 1)[0])
            if not RESTRICTED.search(cells[-1]) or (access_limit and not any(RESTRICTED.search(c) for c in cells[:-1])):
                categories[first] = "context"
                review.update(indices)
        elif table == "scale" and len(cells) in (2, 3):
            if cells[0] in ("日均就诊量", "日门诊量", "日均门诊量") or continued:
                continued = len(cells) == 2 and cells[0].startswith("日")
                text = cells[1] if continued else ",".join(cells[1:] if len(cells) == 3 else cells)
                values = list(_visits(text, first, "daily"))
                if values and not RESTRICTED.search(text):
                    demand.extend(values)
                    categories[first] = "assumptions"
            elif re.fullmatch(r".{0,16}(?:床位|用地|建筑面积|设计范围)", cells[0]):
                if not RESTRICTED.search(cells[-1]):
                    categories[first] = "context"
        elif len(cells) > 1:
            categories[first] = "unresolved"

        for idx, part in zip(indices, parts):
            text = compact(part)
            if idx in categories:
                continue
            category = narrative.note(text)
            if category:
                categories[idx] = "context"
                if category == "review":
                    review.add(idx)
                continue
            if table == "uses" and categories.get(first) == "uses" and idx != first:
                parking = narrative.PARKING.fullmatch(text)
                if parking and not narrative.OPERATING.search(parking[1]) and parking[2] in part:
                    uses.append(dict(kind="function", zone=cells[0], source=idx, name=parking[2]))
                    categories[idx] = "uses"
                    review.add(idx)
                    continue
            if RESTRICTED.search(text):
                continue
            if table == "scale" and text.endswith("人次另计"):
                values = list(_visits(text, idx, "daily"))
                if values:
                    demand.extend(values)
                    categories[idx] = "context"
                    continue
            if re.search("最忙一小时|高峰小时", text):
                values = list(_visits(text, idx, "peak"))
                if values:
                    demand.extend(values)
                    categories[idx] = "assumptions"
                    continue
            if HEADING.fullmatch(text) or BACKGROUND.match(text):
                categories[idx] = "context"
            elif (REVIEW.search(text) and (table or re.search("请|应|按|另行|若有|可在", text))
                  and not re.search("设有|增设|另设|需设|设置|需提供|要求", text)):
                categories[idx] = "context"
                review.add(idx)
            elif table == "scale" and re.search("床位|城市|支路|面积|建设|规模|范围|庭院", text):
                categories[idx] = "context"
            elif table == "site" and re.search("医技|道路|绿带|院区", text):
                categories[idx] = "context"
    functions = list(dict.fromkeys(item["name"] for item in uses if item["kind"] == "function"))
    for scene, route in narratives:
        steps = narrative_steps(route, functions)
        if steps:
            scene["ordered_uses"] = steps
    sources = [i for i, category in categories.items() if category == "uses"]
    spatial = dict(scenarios=scenarios, demand=demand, circulation_review=sorted(review),
                   function_sources=sources)
    return categories, uses, {key: rows for key, rows in spatial.items() if rows}


def daily_scope(contract):
    """Count floor visits and named subsets, never an external or repeat service."""
    floor, estimates, duplicate = set(), {}, set()
    for row in contract.get("spatial", {}).get("demand", ()):
        if row["metric"] != "daily":
            continue
        if row["scope"] == "single_storey":
            floor.add(row["value"])
        elif row["scope"] == "department":
            name = row["name"]
            if name in estimates:
                duplicate.add(name)
            estimates[name] = row
    for name in duplicate:
        del estimates[name]
    total = next(iter(floor)) if len(floor) == 1 else None
    balanced = total and not duplicate and sum(row["value"] for row in estimates.values()) == total
    return total, estimates, balanced
