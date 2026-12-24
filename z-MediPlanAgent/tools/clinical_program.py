"""Frozen programme, clinical context and prediction shared by campus studies."""

from core.tools import Tool, SHORT_TEXT, ToolError, object_schema
from layout_engine.clinical_access import ROLE_SETS
from .group_brief import BRIEF, ORG, PROJECT, PROGRAM, STUDY, forecast, seq
from .campus import publish, analyst_tool, advice
from .clinical import classify, conditions, counters, reference
from .unit_study import comparisons


KNOWLEDGE = {
    "厅式": "南充友豪。围绕共享到达与分流组织短联系，核对大厅周边可用面。",
    "街巷式": "李庄同济。主次分级，分流到诊区，避免末端回折。",
    "医院街式": "杭州桐庐。用连续公共活动序列串起服务、候诊和中庭，核查端部距离。",
    "庭廊式": "厦大附属中山。围庭成环，利用内外界面，权衡绕行与采光。",
    "板块式": "上海东方。紧凑拼接，内部多通路，核查深处房间。",
    "组团式": "南通一院新院。相对独立业务体量，共享设施由公共系统衔接，检查转运。",
}
# Hand-read interior labels. These are evidence of co-occurrence, not dimensions.
CASES = {
    "02": "门诊、急诊、住院与候药各有厅，两处绿化庭院。",
    "10": "多处露天采光庭院与诊疗大厅、候片区、影像候诊并存。",
    "28": "医院街分南北段，中庭与门诊东西庭院共存。",
    "39": "急诊旁、医技与超声之间、门诊与儿科之间分别标注绿化庭院。",
    "75": "中央候诊厅与北侧、中央内庭院并存。",
}


def context(obs, data, role, *, cluster=False):
    p = data[PROJECT][1]
    obs["chapter_3_2"] = KNOWLEDGE
    obs["train_annotation"] = CASES
    b = data[BRIEF][1]
    if role in ("analyst", "topology"):
        # Group identical occurrences without concealing the instance IDs for decisions.
        roster = {}
        for k, r in p["rooms"].items():
            desc = r["name"].rstrip("0123456789")
            kind = b["clinical"]["rooms"][k]["kind"] if b and "clinical" in b else classify(r)[0]
            tag = f"{desc}/{kind}/{r['area']}㎡"
            roster.setdefault(tag, []).append(k)
        obs["room_types"] = {k: " ".join(v) for k, v in roster.items()}
        obs["ratio_reference"] = reference()[2].get("consultation", {})
        obs["service_keys"] = " ".join(p["services"])
        if role == "topology" and b and "clinical" in b:
            obs["counter_candidates"] = {
                k: p["rooms"][k]["name"] for k in sorted(counters(b["clinical"]))
            }
            obs["interface_note"] = (
                "links 只选最重要的少数房间对。全科室排成一条共墙链会导致对面无房。常规房间已经有独立走廊门，无需枚举。"
            )
    if b:
        obs["basis"] = b.get("criteria")
        if "clinical" in b:
            obs["priority"] = b["clinical"]["priority"]
            obs["requirements"] = b["clinical"].get("requirements", [])
        if role == "topology" and "prediction" in b:
            candidates = b["prediction"]["candidates"]
            local = [
                e
                for e in candidates
                if e["from_id"] in p["rooms"]
                and e["to_id"] in p["rooms"]
                and p["rooms"][e["from_id"]]["service"] == p["rooms"][e["to_id"]]["service"]
            ]
            obs["prediction"] = {
                k: b["prediction"].get(k) for k in ("model", "status", "nodes", "budget")
            }
            obs["access_logits"] = [
                [e["from_id"], e["to_id"], round(e["logit"], 3)]
                for e in candidates[:6]
                + [e for e in local if e not in candidates[:6]][:18]
                + [e for e in candidates[6:] if "SPINE" in (e["from_id"], e["to_id"])][:6]
            ]
    study = data[STUDY][1]
    if (
        study
        and study.get("history")
        and study["sources"][BRIEF] == data[BRIEF][0]
        and study["sources"][PROJECT] == data[PROJECT][0]
    ):
        obs["compare_only"] = comparisons(study)
        if not any(not r["errors"] for r in study["report"]):
            obs["recovery"] = (
                "当前组织全失败，仍有已验证意图。委派 Topology 指定 restore 版本后，务必委派 Layout 用对应 control 重算，再比较选案。"
            )
    if "care" in (obs.get("organization") or {}):
        o = obs["organization"]
        obs["organization"] = {k: v for k, v in o.items() if k != "care"}
        obs["unit_design"] = {
            k: o["care"][k] for k in ("align", "links", "windows", "centre") if k in o["care"]
        }
        obs["unit_design"]["lobby_doors"] = o["care"].get("lobby_doors", [])
    if data[ORG][1]:
        obs["design_reason"] = data[ORG][1]["decision"]
    obs["frozen"].pop("tasks", None)
    if cluster:
        obs[
            "delegation_scope"
        ] += " / reviewer {study_revision:n,candidate:n}。拓扑返修仍用 organize，重新委派，禁止 edit。"
        obs["sizing"] = {"span": advice(p)["span"], "lobby": p["brief"]["lobby"]}
        obs["interface_note"] = "每个开口须有真实共墙，serves 不生成门。"
        if role == "topology" and b:
            from .traffic_intent import internal_rooms

            obs["no_patient_door"] = sorted(internal_rooms(b))
        obs["train_readings"] = {
            "案例限定": "5个可判读片段，不作总体概率",
            "69": "共享厅与三诊，未见实体门证据",
            "28": "两机共控，患者与医护通道相接",
            "44": "共享发药面与后通道",
            "107": "洽谈后接多工作支路",
            "70": "两级候诊",
        }
        obs["required_stops"] = {t["id"]: [t["gate"], t["stops"]] for t in p["trips"]}
        if (
            role in ("topology", "layout", "lead")
            and obs.get("organization", {}).get("version") == "traffic/1"
        ):
            proposal = obs.pop("organization")
            obs["committed"] = proposal["claims"]
            obs["public_graph"] = [
                [e["a"], e["b"], e["type"]]
                for e in proposal["graph"]["relations"]
                if proposal["graph"]["nodes"][e["a"]]["group"] in ("public", "back")
            ]
            obs["free_text"] = proposal["free_text"]
        if study:
            obs["restorable"] = [
                v["revision"]
                for v in study.get("traffic_history", [])
                if v["sources"].get(BRIEF) == data[BRIEF][0]
            ]
        return obs
    return obs


def requirements(p, items):
    records = []
    for e in items:
        a, b = e["a"], e["b"]
        if a not in p["rooms"] or b not in p["rooms"] or a == b:
            raise ToolError("requirement", f"核对房号 {a} {b}")
        if e["level"] == "must" and e["source"] == "inference":
            raise ToolError("requirement", "推断只能作为偏好，请注明依据")
        if p["rooms"][a]["service"] != p["rooms"][b]["service"] and e["mode"] != "separate":
            raise ToolError("requirement", f"科内需求不能跨单元 {a} {b}")
        if e["mode"] in ROLE_SETS and not set(e["users"]) <= set(ROLE_SETS[e["mode"]]):
            raise ToolError(
                "role",
                f"{a} {b} 使用权限不匹配。work 仅 staff，supply 增加 logistics，disposal 增加 waste，patient 为患者和医护。",
            )
        records.append(dict(e))
    return records


def predict(mapped):
    from os import environ
    from .topology_gcn import DEFAULT_MODEL, MODELS

    model = environ.get("MEDIPLAN_ACCESS_MODEL", DEFAULT_MODEL)
    if model == "none":
        return dict(model=model, status="disabled", candidates=[])
    if model not in MODELS:
        raise ToolError("model", f"unsupported model {model}")
    public = dict(
        FOY=dict(kind="hall", zone="Z01", scope="shared_public_service"),
        SPINE=dict(kind="corridor", zone="Z14", scope="outpatient"),
    )
    try:
        r = forecast(mapped | public, model=model)
    except ToolError as exc:
        if exc.code not in ("prediction_failed", "prediction_unavailable"):
            raise
        return dict(model=model, status=exc.code, candidates=[])
    if r["model"] != model:
        raise ToolError("model", "prediction model changed")
    return r | dict(status="scored", public_nodes=public)


def basis(a, read):
    result = publish(a, read)
    p = result["problem"]
    spec = conditions(p, a["types"], a["priority"]) | {"version": 5}
    spec["requirements"] = requirements(p, a["requirements"])
    for e in spec["requirements"]:
        if e["mode"] == "patient" and counters(spec).intersection((e["a"], e["b"])):
            raise ToolError(
                "counter_access",
                f"{e['a']} {e['b']} 为窗口服务，请用 serves。patient 表示患者可穿门进入房间。",
            )
    mapped = {k: r | dict(kind=spec["rooms"][k]["kind"]) for k, r in p["rooms"].items()}
    prediction = predict(mapped)
    return result | dict(criteria=a["criteria"], clinical=spec, prediction=prediction)


def program_tool(p):
    analyst = analyst_tool(p)
    room = dict(type="string", pattern="^[A-Z]+[0-9]+$")
    override = object_schema(
        rooms=seq(room, 1, 30), kind={"enum": list(reference()[0]["space_types"])}, reason=SHORT_TEXT
    )
    criteria = object_schema(
        clinical=SHORT_TEXT, daylight=SHORT_TEXT, public_space=SHORT_TEXT, tradeoff=SHORT_TEXT
    )
    return Tool(
        PROGRAM.name,
        publishes=BRIEF,
        run=basis,
        parameters=object_schema(
            **analyst.parameters["properties"],
            criteria=criteria,
            requirements=seq(
                object_schema(
                    a=room,
                    b=room,
                    mode={"enum": ["serves", "work", "supply", "disposal", "patient", "separate"]},
                    users=seq({"enum": ["patient", "staff", "logistics", "waste"]}, 1, 4),
                    level={"enum": ["must", "prefer"]},
                    source={"enum": ["brief", "commission", "inference"]},
                    reason=SHORT_TEXT,
                ),
                1,
                64,
            ),
            priority={"enum": ["capacity", "daylight"]},
            types=seq(override, 0, 12),
        ),
        description="核对冻结清单，针对功能规模、医疗流程、采光与公共空间给出选形依据。",
    )
