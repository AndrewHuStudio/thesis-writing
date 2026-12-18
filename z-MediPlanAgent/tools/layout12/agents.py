"""V2 Layout12 scoped planning, frozen prediction and competing spatial intentions."""

from core.artifacts import Artifact
from core.tools import SHORT_TEXT, Tool, ToolError, object_schema
from tools.layout10.agents import BASE, LABEL, OBJECT, PAIRS, POSITIVE, current
from tools.layout10.partition import instances
from tools.topology_gcn import MODELS

from .program import develop


def many(schema, low=0, high=12):
    return {"type": "array", "items": schema, "uniqueItems": True, "minItems": low, "maxItems": high}


def artifact(keys, **fields):
    return Artifact(
        object_schema(sources=object_schema(**{k: POSITIVE for k in keys}), decision=SHORT_TEXT, **fields),
        dependencies=lambda value: list(value["sources"].items()),
    )


INTENT = object_schema(
    form={"enum": ["forum", "street", "court", "elbow", "cross", "gallery", "pocket"]},
    focus=LABEL,
    near=PAIRS,
)
INTENTS = many(INTENT, 1, 2)
PROGRAM_SPEC = artifact(["project"], case=OBJECT)
ORG_SPEC = artifact(["project", "program"], intents=INTENTS)


def plan_program(args, read):
    rev, client = current(read, "project")
    rooms = args["departments"]
    detailed = "schedule" in client
    if detailed and rooms:
        raise ToolError("fixed_schedule", "保留已有任务书，departments 用空数组。")
    inputs = client.copy()
    if not detailed:
        groups = {r["group"]: r["clinics"] for r in rooms}
        if not groups or len(groups) != len(rooms):
            raise ToolError("department_count", "请列出各个科室的诊室数，同科汇总。")
        if missing := set(client.get("services", ())) - groups.keys():
            raise ToolError("omitted_service", f"需满足这些已委托科室 {sorted(missing)}")
        if client.get("fixed_departments") and set(groups) != set(client["services"]):
            raise ToolError("scope", "委托已限定科室，不得把辅助用房扩成额外专科。")
        if client.get("departments") and groups != client["departments"]:
            raise ToolError("fixed_load", "保留客户明确给出的科室和诊室数。")
        inputs.update(departments=groups)
        for topic in ("imaging", "lab", "pharmacy", "seats_per_clinic"):
            if topic in client and client[topic] != args[topic]:
                raise ToolError("fixed_activity", f"{topic} 须保留客户条件 {client[topic]}。")
            inputs[topic] = args[topic]
    inputs["additional_entries"] = sorted(
        set(client.get("additional_entries", [])) | set(args["additional_entries"])
    )
    try:
        case = develop(inputs, use_priors=client.get("use_priors", True))
    except ValueError as exc:
        raise ToolError("invalid_commission", str(exc)) from exc
    n = case["brief"]["rooms"]
    if (band := client.get("band")) and not band[0] <= n <= band[1]:
        raise ToolError("scale", f"实体用房 {n} 间，须在 {band} 范围内。核对诊室和辅助用房数量。")
    return {"sources": rev, "decision": args["decision"], "case": case}


def propose(args, read):
    rev, project, brief = current(read, "project", "program")
    groups = {r["group"] for r in brief["case"]["schedule"] if r["kind"] == "hall"}
    intents = args["intents"]
    if len({i["form"] for i in intents}) < project.get("requested_intents", 1):
        raise ToolError("compare", "委托要求不同空间组织形式，保留不同 form。")
    for intent in intents:
        missing = {intent["focus"]}.union(*intent["near"]) - groups
        if missing:
            raise ToolError("unknown_group", f"未知临床分组 {sorted(missing)}。使用 {sorted(groups)}。")
        if any(a == b for a, b in intent["near"]):
            raise ToolError("same_group", "同一科室不能是自己的邻近对象。")
    return {"sources": rev, "decision": args["decision"], "intents": intents}


def prediction(store):
    def query(args):
        from .predict import predict

        rev, _, program = current(store.read, "project", "program")
        case = program["case"]
        names = {r["id"]: r["name"] for r in instances(case["schedule"])}
        try:
            raw = predict(case, args["model"])
        except (OSError, RuntimeError, ValueError) as exc:
            raise ToolError("advisory_unavailable", str(exc)) from exc
        pairs = sorted(raw["pairs"], key=lambda p: -p["score"])
        return {
            "sources": rev,
            "version": raw["version"],
            "pairs_total": len(pairs),
            "blocked": len(raw["blocked"]),
            "advisory_only": True,
            "meaning": "候选直接人员通行边的logit。未核准，非概率或共墙要求。",
            "head": [p | {"names": [names[p["a"]], names[p["b"]]]} for p in pairs[:8]],
        }

    return Tool(
        "predict_access",
        "可选。用已冻结的模型查看本委托候选直接通行关系及版本，仅供构思参考。",
        object_schema(model={"enum": list(MODELS)}),
        query,
    )


PROGRAM = Tool(
    "develop_program",
    "按服务量自主提出各科诊室数量，安排检验、影像、药房、每诊室候诊席和可选入口需求。"
    "实测训练先验与活动尺度工具推导任务书。已有完整清单请用空 departments，其余功能参数不改变清单。",
    object_schema(
        **BASE,
        departments=many(
            object_schema(group=LABEL, clinics={"type": "integer", "minimum": 1, "maximum": 24}), high=16
        ),
        lab={"type": "boolean"},
        imaging={"type": "boolean"},
        pharmacy={"type": "boolean"},
        seats_per_clinic={"type": "number", "minimum": 1, "maximum": 3},
        additional_entries=many({"enum": ["patient", "staff", "logistics", "waste"]}, high=4),
    ),
    plan_program,
    publishes="program",
)
ORGANIZE = Tool(
    "organize_care",
    "根据业务与场地提出空间构思。form 选 forum 围绕前厅、street 沿街、elbow 转折、court 围院倾向、cross 转向两翼、gallery 横向综合服务厅、pocket 用宽候诊组织分诊卫生间与检查。"
    'focus 选择优先排布的科室，near 填希望接近的临床科室对如 [["内科","眼科"]] 或 []。以实际试排为准。',
    object_schema(**BASE, intents=INTENTS),
    propose,
    publishes="organization",
)
