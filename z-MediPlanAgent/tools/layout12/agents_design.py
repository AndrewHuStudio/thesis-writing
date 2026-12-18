"""Measure each proposed organization and independently re-read a version-bound selection."""

from math import dist

from core.tools import Tool, ToolError, object_schema
from tools.layout10.agents import ARTIFACTS as LEGACY
from tools.layout10.agents import BASE, LABEL, OBJECT, current
from tools.layout10.agents_design import PRE, RETURN, VERDICT, select
from tools.layout_geometry.audit import fingerprint

from .agents import artifact
from .generate import explore
from .review import audit

FIELDS = (
    "rooms",
    "net_m2",
    "patient_m",
    "patient_max_m",
    "extended_m",
    "full_m",
    "staff_m",
    "staff_wait",
    "delivery_m",
    "clean_soiled_corridors",
    "clean_soiled_overlap_m",
    "open_stations",
    "stations",
    "lobby_m2",
    "main_first",
    "lobby_services",
    "lobby_usable",
    "direct_wait",
    "same_wait",
    "exposed",
    "traffic_share",
    "waste_public",
    "approach_m",
    "prior_gap",
    "design_cost",
)
REVIEW_SPEC = artifact(
    [*PRE, "study", "selection"],
    verdict=VERDICT,
    return_to=RETURN,
    metrics=OBJECT,
    selected=LABEL,
    geometry=LABEL,
    feedback={"type": "array", "items": OBJECT},
    issues={"type": "array", "items": LABEL},
)
STUDY_SPEC = LEGACY["study"]
SELECTION_SPEC = LEGACY["selection"]


def distances(plan, intent):
    # Treat near as a testable preference, never as a room-to-room opening.
    areas = {}
    for r in plan["rooms"]:
        if r["kind"] in {"lobby", "vestibule", "hall", "corridor"}:
            continue
        v = areas.setdefault(r["group"], [0, 0, 0])
        x, y, u, w = r["box"]
        v[0] += (x + u) * r["net"] / 2
        v[1] += (y + w) * r["net"] / 2
        v[2] += r["net"]
    pts = {k: [x / area, y / area] for k, (x, y, area) in areas.items()}
    return [
        [a, b, round(dist(pts[a], pts[b]), 2) if a in pts and b in pts else None] for a, b in intent["near"]
    ]


def build(args, read):
    rev, client, brief, org = current(read, *PRE)
    choices = args["choices"]
    if len(choices) < client.get("requested_intents", 1) or max(choices) > len(org["intents"]):
        raise ToolError("compare", "请同时试排委托要求的构思。使用已有编号，如 [1,2]。")
    plans, table, history, attempts = [], [], [], []
    for i in choices:
        intent = org["intents"][i - 1]
        case = brief["case"] | {"intent": intent}

        def capture(row, plan, report, choice=i):
            history.append({"choice": choice, "trial": row, "rejected": plan if not row["ok"] else None})

        result = explore(case, forms=[intent["form"]], limit=2, tries=2, seed=args["seed"], capture=capture)
        attempts.append(
            {
                "choice": i,
                "available": len(result["plans"]),
                "issues": [j["issues"][:3] for j in result["journal"] if not j["ok"]],
            }
        )
        for plan, report in zip(result["plans"], result["reports"], strict=True):
            plans.append(plan)
            m = report["metrics"]
            table.append(
                dict(
                    candidate=len(plans),
                    choice=i,
                    form=intent["form"],
                    focus=intent["focus"],
                    structure=m["structure"][:12],
                    group_distances_m=distances(plan, intent),
                    **{key: m[key] for key in FIELDS},
                    warnings=[f["issue"] for f in report["feedback"]],
                )
            )
    return {
        "sources": rev,
        "decision": args["decision"],
        "comparison": table,
        "plans": plans,
        "method": {"trials": attempts, "journal": history, "seed": args["seed"]},
    }


def assess(args, read):
    rev, client, program, _, study, chosen = current(read, *PRE, "study", "selection")
    plan = study["plans"][chosen["candidate"] - 1]
    if fingerprint(plan) != chosen["digest"]:
        raise ToolError("changed_plan", "选案与复验图纸版本不一致。")
    result = audit(program["case"], plan)
    issues = result["issues"].copy()
    if fingerprint(plan["metrics"]) != fingerprint(result["metrics"]):
        issues.append("inconsistent_measurements")
    actual = fingerprint([plan[k] for k in ("rooms", "doors", "furniture")])
    previous = read(["review"])["review"][1]
    if (
        client.get("require_retest")
        and result["metrics"].get("staff_wait")
        and (not previous or previous["geometry"] == actual)
    ):
        issues.append("retest_staff_wait")
    accepted = args["verdict"] == "accept"
    if accepted and issues:
        raise ToolError("rework", f"委托或实测要求返工，需发出 revise 并指定专业。{issues[:5]}")
    if accepted != (args["return_to"] == "none"):
        raise ToolError("review_owner", "通过使用 none，退回须指定负责角色。")
    if not accepted:
        issues.extend(args["concerns"])
        if not issues:
            raise ToolError("review_scope", "退回需明确问题、受影响空间和修订目标。")
    elif args["concerns"]:
        raise ToolError("review_scope", "通过时 concerns 留空，保留意见写入 decision。")
    return {
        "sources": rev,
        "decision": args["decision"],
        "verdict": args["verdict"],
        "issues": issues,
        "selected": chosen["digest"],
        "geometry": actual,
        "metrics": result["metrics"],
        "return_to": args["return_to"],
        "feedback": result["feedback"],
    }


EXPLORE = Tool(
    "explore_building",
    "按 organization 中构思序号进行试排，choices 为 [1] 或 [1,2]。seed 为变体起点。保留首轮与失败证据。",
    object_schema(
        **BASE,
        choices={
            "type": "array",
            "items": {"enum": [1, 2]},
            "minItems": 1,
            "maxItems": 2,
            "uniqueItems": True,
        },
        seed={"type": "integer", "minimum": 0, "maximum": 10000},
    ),
    build,
    publishes="study",
)
SELECT = Tool(
    "select_plan",
    "按当前 study 中 candidate 整数编号选案，比较优缺点。每次变更都需要重新审查。",
    object_schema(**BASE, candidate={"type": "integer", "minimum": 1}),
    select,
    publishes="selection",
)
ASSESS = Tool(
    "assess_plan",
    "从实体独立复算并发布研究审查。退回用 revise 和负责角色，concerns 列具体问题。"
    "认可用 accept、none、[]，仍有的局限在 decision 里保留。",
    object_schema(**BASE, verdict=VERDICT, return_to=RETURN, concerns={"type": "array", "items": LABEL}),
    assess,
    publishes="review",
)
