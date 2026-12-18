"""Topology's versioned spatial proposals, isolated from the Layout10 baseline."""

from dataclasses import replace

from core.tools import Tool, ToolError, object_schema
from tools.layout10.agents import ARTIFACTS as BASELINE
from tools.layout10.agents import BASE, LABEL, PAIRS, STRATEGIES, organize

INTENT = object_schema(
    method={"enum": ["auto", "growth", "slicing"]},
    public={"enum": ["central", "entry", "distributed"]},
    focus=LABEL,
    side={"enum": ["north", "south", "east", "west", "center"]},
    near=PAIRS,
)
INTENTS = {"type": "array", "items": INTENT, "minItems": 1, "maxItems": 2, "uniqueItems": True}
_ORG = BASELINE["organization"]
ORGANIZATION = replace(_ORG, schema=object_schema(**_ORG.schema["properties"], intents=INTENTS))


def spatial_proposals(args, read):
    organization = organize(args, read)
    state = read(["project", "program"])
    program = state["program"][1]
    if len(args["intents"]) < state["project"][1].get("requested_intents", 1):
        raise ToolError("missing_concept", "本委托要求两个组织构思，请同时给出。")
    groups = {row["group"] for row in program["schedule"]}
    concepts = set()
    for intent in args["intents"]:
        near = {frozenset(pair) for pair in intent["near"]}
        unknown = {intent["focus"]}.union(*near) - groups
        if unknown:
            raise ToolError(
                "unknown_group",
                f"未知组团 {sorted(unknown)}，可用组团 {sorted(groups)}。",
                affected_entities=sorted(unknown),
            )
        if len(near) != len(intent["near"]):
            raise ToolError("duplicate_group_pair", "同一组团关系请勿正反重复指定。")
        key = (intent["focus"], intent["side"], intent["public"], frozenset(near), intent["method"])
        if key in concepts:
            raise ToolError("duplicate_concept", "两个意图重复，请调整空间关系或生成方法。")
        concepts.add(key)
    return organization | {"intents": args["intents"]}


ORGANIZE = Tool(
    "organize_care",
    "提出一至两个整体构思。focus 用原组团名，side 指其目标方位，near 是希望邻近的组团对，"
    "public 指中央、入口或分散的公共空间构思。method 可选生长 growth、递归分区 slicing 或两者 auto。"
    "以上为偏好。required 只列额外必须共墙的房名对，客户原要求自动保留。strategy 仅影响评分。",
    object_schema(**BASE, required=PAIRS, strategy={"enum": STRATEGIES}, intents=INTENTS),
    spatial_proposals,
    publishes="organization",
)
