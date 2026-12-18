"""Translate topology proposals into measured alternatives and bounded rework."""

from collections import Counter, defaultdict
from itertools import zip_longest
from math import dist
from statistics import median

from core.tools import Tool, ToolError, object_schema
from tools.layout10.agents import BASE, LABEL, current
from tools.layout10.agents_design import PRE, proposal, select
from tools.layout10.routes import midpoint

from .search import solve

CHOICES = {
    "type": "array",
    "items": {"enum": [1, 2]},
    "uniqueItems": True,
    "minItems": 1,
    "maxItems": 2,
}


def measured(plan, intent):
    """Measure the preference against placed rooms. Do not infer compliance from input."""
    rooms = plan["rooms"]
    groups = defaultdict(list)
    waiting_only = defaultdict(list)
    halls = []
    for room in rooms:
        if room["kind"] == "corridor":
            continue
        center = midpoint(room["box"][:2], room["box"][2:])
        if room["kind"] == "hall":
            halls.append(center)
            waiting_only[room["group"]].append((center, room["net"]))
        else:
            groups[room["group"]].append((center, room["net"]))

    def centroid(items):
        total = sum(a for _, a in items)
        return [sum(p[i] * a for p, a in items) / total for i in (0, 1)]

    centers = {name: centroid(items) for name, items in (waiting_only | groups).items()}
    low = [min(r["box"][k] for r in rooms) for k in (0, 1)]
    high = [max(r["box"][k] for r in rooms) for k in (2, 3)]
    focus = centers[intent["focus"]]
    ratios = [(p - a) / (b - a) for p, a, b in zip(focus, low, high, strict=True)]
    entry = next(
        (midpoint(*d["segment"]) for d in plan["doors"] if "topology:lobby:1" in d["spaces"]), None
    )
    return {
        "method": plan["params"]["method"],
        "focus": intent["focus"],
        "hall_only_groups": sorted(waiting_only.keys() - groups.keys()),
        "relative_xy": [round(v, 3) for v in ratios],
        "group_distances_m": [[a, b, round(dist(centers[a], centers[b]), 2)] for a, b in intent["near"]],
        "hall_from_door_m": round(median(dist(pt, entry) for pt in halls), 2)
        if entry and halls
        else None,
    }


def explore(args, read):
    versions, case, program, org = current(read, *PRE)
    ids = args["choices"]
    if any(i > len(org["intents"]) for i in ids):
        raise ToolError("unknown_concept", "只能选择当前 organization.intents 中已有构思，编号从1起。")
    trials, results, history = [], [], {}
    for i in ids:
        intent = org["intents"][i - 1]
        journal = {}
        options = solve(
            case["project"],
            program["schedule"],
            required=org["required"],
            strategy=org["strategy"],
            seed=args["seed"],
            intent=intent,
            journal=journal,
        )
        rejected = Counter(
            issue for attempt in journal.get("attempts", ()) for issue in attempt.get("issues", ())
        )
        trials.append(
            {
                "choice": i,
                "available": len(options),
                "failure": None if options else journal.get("failure", "no_feasible_geometry"),
                "issues": [list(item) for item in rejected.most_common(4)],
            }
        )
        results.append([(i, plan) for plan in options])
        history[str(i)] = journal

    # Keep the archived ranking interleaved. Present a labelled table per intent in the model context.
    candidates = [item for row in zip_longest(*results) for item in row if item]
    study = proposal(
        args,
        versions,
        program,
        [plan for _, plan in candidates],
        strategy=org["strategy"],
        seed=args["seed"],
        trials=trials,
        journal=history,
    )
    for row, (i, plan) in zip(study["comparison"], candidates, strict=True):
        row.update(
            choice=i,
            reference=f"I{i}-C{row['candidate']}",
            measured=measured(plan, org["intents"][i - 1]),
            structure=plan["metrics"]["structure"][:12],
        )
    return study


def select_reference(args, read):
    _, case, _, _, study = current(read, *PRE, "study")
    attempted = {trial["choice"] for trial in study["method"]["trials"]}
    if len(attempted) < case.get("requested_intents", 1):
        raise ToolError("missing_study", "委托要求比较两个构思，请先同种子试算两者，保留失败结果。")
    option = next((row for row in study["comparison"] if row["reference"] == args["reference"]), None)
    if not option:
        raise ToolError("unknown_reference", "使用当前实测表完整编号，例如 I1-C1。请勿拼接不同候选。")
    if option["n_issues"]:
        raise ToolError("blocking_findings", "当前候选仍有阻塞项，请重新试算。")
    return select(dict(args, candidate=option["candidate"]), read)


EXPLORE = Tool(
    "explore_building",
    "选择一个或两个已发布构思的编号进行几何试算，编号从1开始。使用同一个非负整数种子。"
    "查看各构思结果 method.trials 和 study 实测，失败后可改搜索种子或请 Topology 调整构思。",
    object_schema(**BASE, seed={"type": "integer", "minimum": 0, "maximum": 2147483647}, choices=CHOICES),
    explore,
    publishes="study",
)
SELECT = Tool(
    "select_plan",
    "按实测表 reference 完整编号选案。系统自动附上该行全部实测数值，decision 只需说明空间取舍与不足。",
    object_schema(**BASE, reference=LABEL),
    select_reference,
    publishes="selection",
)
