"""Versioned professional outputs for a Layout10 research commission."""

from math import isfinite

from core.artifacts import Artifact
from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema

KINDS = [
    "consultation",
    "registration",
    "pharmacy",
    "pharmacy_counter",
    "hall",
    "laboratory",
    "examination",
    "imaging",
    "nurse_station",
    "treatment",
    "office",
    "toilet",
    "auxiliary_room",
    "storage",
    "staff_support",
    "sterile_supply",
    "waste_handling",
]
STRATEGIES = ["balanced", "compact", "flow", "daylight"]
M2 = {"type": "number", "minimum": 12, "maximum": 60}
LABEL = {"type": "string", "minLength": 1, "maxLength": 80, "pattern": r"\S"}
POSITIVE = {"type": "integer", "minimum": 1}
ROW = object_schema(group=LABEL, name=LABEL, kind={"enum": KINDS}, count=POSITIVE, area=M2)
PAIRS = {
    "type": "array",
    "maxItems": 12,
    "items": {
        "type": "array",
        "items": LABEL,
        "minItems": 2,
        "maxItems": 2,
        "uniqueItems": True,
    },
}
OBJECT = {"type": "object"}
ARTIFACTS = {}


def output(key, *sources, **properties):
    schema = object_schema(
        sources=object_schema(**{k: POSITIVE for k in sources}), decision=SHORT_TEXT, **properties
    )
    ARTIFACTS[key] = Artifact(schema, dependencies=lambda data: list(data["sources"].items()))


def current(read, *keys):
    state = read(list(keys))
    versions = {k: rev for k, (rev, _) in state.items()}
    for key in keys:
        rev, value = state[key]
        if not rev:
            raise ToolError("missing_source", f"Missing {key}. Ask its responsible specialist to produce it.")
        for source, revision in value.get("sources", {}).items():
            if versions[source] != revision:
                raise ToolError("stale_source", f"Regenerate {key}. Its {source} is obsolete.")
    return versions, *(state[k][1] for k in keys)


def expand(rows):
    result = []
    for row in rows:
        if len(row) != 5:
            raise ToolError("invalid_row", "Expected [groups,name,kind,count,area].")
        groups, name, kind, count, area = row
        if not all(isinstance(s, str) and s.strip() for s in (groups, name, kind)):
            raise ToolError("invalid_row", "Provide non-empty strings for groups, name and kind.")
        if kind not in KINDS or type(count) is not int or not 1 <= count <= 250:
            raise ToolError("invalid_row", f"Check {name} type or count. Supported kinds: {KINDS}")
        low, high = (36, 60) if kind == "hall" else (12, 38)
        if type(area) not in (float, int) or not isfinite(area) or not low <= area <= high:
            raise ToolError("invalid_area", f"{name} needs {low}–{high} m² per room in this experiment.")
        names = [s.strip() for s in groups.split("|")]
        if not all(names) or len(names) != len(set(names)):
            raise ToolError("invalid_groups", "Use distinct group labels separated by |.")
        for group in names:
            result.append({"group": group, "name": name.strip(), "kind": kind, "count": count, "area": area})
    return result


def program(args, read):
    versions, case = current(read, "project")
    if "schedule" in case:
        if args["rows"]:
            raise ToolError(
                "client_schedule", "For a detailed client schedule use rows=[] to retain it exactly."
            )
        rows = case["schedule"]
    else:
        rows = expand(args["rows"])
    kinds = {r["kind"] for r in rows}
    if not {"hall", "consultation"} <= kinds:
        raise ToolError("incomplete_schedule", "Include waiting (hall) and consultation rooms.")
    n = sum(r["count"] for r in rows if r["kind"] != "hall")
    halls = sum(r["count"] for r in rows if r["kind"] == "hall")
    if not 1 <= n <= 250 or halls > 30:
        raise ToolError("unsupported_count", "Limit this study to 250 rooms plus up to 30 waiting areas.")
    low, high = case.get("band", (1, 250))
    if not low <= n <= high:
        raise ToolError("wrong_scale", f"Received {n} rooms. Client requires {low}–{high} excluding halls.")
    groups = {r["group"] for r in rows if r["kind"] == "consultation"}
    if missing := set(case.get("services", ())) - groups:
        raise ToolError(
            "missing_service", f"Use exact department labels for consultation groups: {sorted(missing)}"
        )
    if missing := set(case.get("kinds", ())) - kinds:
        raise ToolError("missing_service", f"Client service types missing: {sorted(missing)}")
    return {
        "sources": versions,
        "decision": args["decision"],
        "schedule": rows,
        "rooms": n,
        "halls": halls,
        "net_m2": sum(r["count"] * r["area"] for r in rows),
    }


def organize(args, read):
    versions, case, brief = current(read, "project", "program")
    names = {r["name"] for r in brief["schedule"]}
    pairs = list(case.get("required", []))
    for pair in args["required"]:
        if set(pair) - names:
            raise ToolError("unknown_room", f"Both names must occur in program. Available: {sorted(names)}")
        if pair not in pairs and pair[::-1] not in pairs:
            pairs.append(pair)
    return {
        "sources": versions,
        "decision": args["decision"],
        "required": pairs,
        "strategy": args["strategy"],
    }


output(
    "program",
    "project",
    schedule={"type": "array", "items": ROW, "minItems": 1},
    rooms=POSITIVE,
    halls=POSITIVE,
    net_m2={"type": "number", "exclusiveMinimum": 0},
)
output("organization", "project", "program", required=PAIRS, strategy={"enum": STRATEGIES})

BASE = {"expected_revision": REVISION, "decision": SHORT_TEXT}
PROGRAM = Tool(
    "develop_program",
    "确定功能组团、房间数量、面积与假设。逐行 [组名,房名,类型,每组数量,单间净面积]，"
    "一行可用 | 分隔多个组名，适用于各组相同的需求。数量正整数，普通房12至38㎡，候诊厅36至60㎡。"
    "至少有候诊厅与诊室。类型仅限 " + ", ".join(KINDS) + "。有客户完整清单时用空数组原样确认。",
    object_schema(
        **BASE,
        rows={
            "type": "array",
            "maxItems": 250,
            "items": {
                "type": "array",
                "minItems": 5,
                "maxItems": 5,
                "items": {"type": ["string", "number"]},
            },
        },
    ),
    program,
    publishes="program",
)
ORGANIZE = Tool(
    "organize_care",
    '决定组团关系、流线和策略。required只列额外必须共墙的房名对，如 [["药房","取药区"]]。'
    "客户明示的硬条件自动保留。无新增硬约束用空数组，设计偏好与理由请在decision中说明。",
    object_schema(**BASE, required=PAIRS, strategy={"enum": STRATEGIES}),
    organize,
    publishes="organization",
)
