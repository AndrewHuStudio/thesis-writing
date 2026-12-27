"""One read-only query boundary. All grouping happens here, never in a generator."""
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from statistics import median, quantiles

from jsonschema import Draft202012Validator

from core.tools import ToolError
from tools.access_policy import digest

GEOMETRY = {
    "space": ("original_polygon", "用原类型或 hall/wait、hall/arrival。面积比参照同图；质心分数按标注包围盒，非朝向。"),
    "unit_shape": ("membership_union", "svg 或 primary 多成员并集。可能不连片，不代表真实科室边界。"),
    "coverage": ("indoor_coverage", "室内标注并集，非建筑外墙。交通含所有厅和走廊，含候诊。"),
    "open_shape": ("courtyard_review", "仅露天复核类。距离按室内总面积平方根归一，不能推断门或通行。"),
}
ORGANIZATION = {
    "interface": ("reviewed_plus_primary", "按原用途查已判直连；内外、共享按历史主归属推断，无人员权限。"),
    "access": ("reviewed_pair", "用类型对 a|b。仅已判对，未知不列负例。same_primary 为推断。"),
    "waiting": ("name_and_reviewed_links", "厅名候诊线索，直连或隔一个厅廊的诊室数，不证明服务范围或人数。"),
    "unit": ("membership", "svg 原观察区与 primary 回顾主归属分查。可指定包含的用途，不代表正式科室。"),
    "entrance": ("original_entrance_and_reviewed_links", "入口原类型。跳数从所接节点起，忽略授权，未达不填，非实际流线。"),
    "network": ("reviewed_graph", "厅与走廊诱导图。分支、环、名称可共存。共享按主归属，未记录不等于没有。"),
    "courtyard": ("review_ledger", "复核表的背景类别，不限庭院。不得将挑空、绿化、待判及未标当作露天院。"),
}
TOPICS = ORGANIZATION | GEOMETRY
QUERY = {
    "type": "object", "required": ["topic"], "additionalProperties": False,
    "properties": {
        "topic": {"enum": list(TOPICS)},
        "label": {"type": "string", "minLength": 1, "maxLength": 100},
        "contains": {"type": "array", "uniqueItems": True, "minItems": 1, "maxItems": 10,
                     "items": {"type": "string", "minLength": 1, "maxLength": 48}},
        "sample_class": {"enum": ["A", "B", "C"]},
        "min_rooms": {"type": "integer", "minimum": 1},
        "max_rooms": {"type": "integer", "minimum": 1},
    },
}


def permitted(arm):
    if arm not in ("A", "B", "C", "D"):
        raise ToolError("history_arm", "Unknown study arm")
    return {k: v for k, v in TOPICS.items()
            if (k in GEOMETRY and arm in ("C","D")) or (k in ORGANIZATION and arm in ("B","D"))}


def summary(rows, key, cases):
    by_source = defaultdict(list)
    for row in rows:
        if key in row["values"]:
            by_source[cases[row["sid"]]["source"]].append(row["values"][key])
    v = sorted(median(a) for a in by_source.values())
    q = quantiles(v, n=4, method="inclusive") if len(v) > 1 else v*3
    all_values = [x for group in by_source.values() for x in group]
    result = dict(n=len(all_values), sources=len(v), raw_range=[min(all_values), max(all_values)],
                  source_quantiles=[round(x, 6) for x in (v[0], *q, v[-1])])
    if key in {"reviewed_positive", "same_primary", "target_hall"}:
        result["true_count"] = sum(all_values)
        result["mean_of_source_fractions"] = round(sum(sum(g)/len(g) for g in by_source.values())/len(v), 6)
    return result


class Archive:
    """An explicitly selected build, immutable for one runtime. Never loads study or model outputs."""

    def __init__(self, directory, *, exclude_sources=()):
        raw = (directory / "observations.json.gz").read_bytes()
        self.version = hashlib.sha256(raw).hexdigest()
        index = json.loads((directory / "sources.json").read_bytes())
        if self.version != index["sha256"]:
            raise ToolError("history_digest", "Historical data changed; recheck the source manifest")
        data = json.loads(gzip.decompress(raw))
        if (data["version"] != "historical-prior/1"
                or any(index.get(k) != v for k,v in data.items() if k != "tables")
                or index["records"] != {k:len(v) for k,v in data["tables"].items()}):
            raise ToolError("history_version", "Wrong historical evidence version or source map")
        self.cases = data["cases"]
        self.tables = data["tables"]
        if isinstance(exclude_sources, (str, bytes)):
            raise ToolError("history_exclusion", "Supply a collection of source groups")
        self.excluded = frozenset(exclude_sources)
        if not self.excluded <= {r["source"] for r in self.cases.values()}:
            raise ToolError("history_exclusion", "Unknown source group, exclude by group not plan ID")

    def search(self, query, *, arm="D"):
        error = next(Draft202012Validator(QUERY).iter_errors(query), None)
        if error:
            raise ToolError("history_query", "Use only a supported historical query and conditions")
        topic = query["topic"]
        if topic not in permitted(arm):
            raise ToolError("history_arm", "This evidence family is not enabled for the current run")
        label = query.get("label")
        units = topic in ("unit", "unit_shape")
        if units and label not in ("svg", "primary"):
            raise ToolError("history_basis", "Choose svg or primary separately")
        if arm == "C" and units and (label != "svg" or "contains" in query):
            raise ToolError("history_basis", "Geometry-only arm accepts unconditioned svg shape only")
        if not units and "contains" in query:
            raise ToolError("history_condition", "Member conditions apply to units only")
        if topic in ("space", "interface", "access") and not label:
            raise ToolError("history_type", "Specify the purpose or purpose pair")
        if topic == "access":
            parts = label.split("|")
            if len(parts) != 2 or not all(parts):
                raise ToolError("history_pair", "Specify two types separated by |")
            label = "|".join(sorted(parts))
        low, high = query.get("min_rooms", 1), query.get("max_rooms", float("inf"))
        if low > high:
            raise ToolError("history_range", "Historical size interval is empty")
        eligible = {k for k, case in self.cases.items() if case["source"] not in self.excluded
                    and low <= case["rooms"] <= high
                    and case["sample_class"] == query.get("sample_class", case["sample_class"])}
        required = set(query.get("contains", ()))
        rows = [r for r in self.tables[topic] if r["sid"] in eligible
                and (not label or label == r["label"]) and required <= r.get("types", {}).keys()]
        basis, meaning = TOPICS[topic]
        cases = sorted({r["sid"] for r in rows})
        sources = {self.cases[s]["source"] for s in cases}
        metrics = {k: summary(rows, k, self.cases) for k in sorted({k for r in rows for k in r["values"]})}
        if rows and topic == "courtyard":
            counts = Counter(r["sid"] for r in rows)
            key = "records_per_matching_plan"
            metrics[key] = summary([dict(sid=s, values={key:n}) for s,n in counts.items()], key, self.cases)
        result = dict(status="available" if rows else "no_evidence", query=query, archive=self.version,
                      basis=basis, meaning=meaning, selected_plans=len(eligible), observations=len(rows),
                      cases=cases, sources=len(sources), metrics=metrics,
                      confidence="证据强弱按来源数、观察层次和条件判断。无校准概率。"
                                 "五数为各来源中位数的最小、四分位、中位、四分位、最大。"
                                 "仅供比较；不得引入尺寸、位置或必需关系。")
        for field in ("label", "status", "target_kind", "roof"):
            if rows and field in rows[0]:
                result[field + "_counts"] = dict(sorted(Counter(r[field] for r in rows).items()))
        if units and rows:
            result["basis"] = "observed_svg" if label == "svg" else "retrospective_primary"
        if topic == "unit" and rows:
            kinds = sorted({k for r in rows for k in r["types"]})
            result["composition"] = {k: [sum(k in r["types"] for r in rows),
                                         sum(r["types"].get(k, 0) for r in rows)] for k in kinds}
            result["composition_units"] = "[出现该用途的单元数，成员总数]。原观察区可重叠。"
        # No outlines, individual fractions or source names leave the local store.
        result["evidence"] = "H" + digest(result)[:24]
        return result
