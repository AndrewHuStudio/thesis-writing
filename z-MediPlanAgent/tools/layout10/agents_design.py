"""Experimental Layout10 generation, local edits, professional selection and review."""

from collections import Counter
from math import isfinite

from core.tools import Tool, ToolError, object_schema
from tools.layout_geometry.audit import fingerprint

from .agents import BASE, LABEL, OBJECT, POSITIVE, current, output

PRE = ("project", "program", "organization")
LIST = {"type": "array", "items": OBJECT}
ISSUES = {"type": "array", "items": {"type": "string"}}
VERDICT = {"enum": ["accept", "revise"]}
RETURN = {"enum": ["analyst", "topology", "layout", "none"]}
output("study", *PRE, plans=LIST, comparison=LIST, method=OBJECT)
output("selection", *PRE, "study", candidate=POSITIVE, digest=LABEL, summary=OBJECT)
output("review", *PRE, "study", "selection", verdict=VERDICT, issues=ISSUES, metrics=OBJECT, return_to=RETURN)


def discrepancies(rows, rooms):
    expected, actual = Counter(), Counter()
    issues = []
    if len({r["id"] for r in rooms}) != len(rooms):
        issues.append("duplicate_room_id")
    for row in rows:
        expected[row["group"], row["name"], row["kind"], row["area"]] += row["count"]
    for r in rooms:
        if r["kind"] == "corridor":
            continue
        actual[r["group"], r["name"], r["kind"], r["target"]] += 1
        if not isfinite(r["net"]) or abs(r["net"] - r["target"]) > 0.010001:
            issues.append("area:" + r["id"])
    for tag, delta in (("missing", expected - actual), ("extra", actual - expected)):
        for (group, name, kind, area), count in delta.items():
            issues.append(f"{tag}:{group}/{name}/{kind}/{area}×{count}")
    return issues


def proposal(args, versions, program, plans, **method):
    summary = []
    for index, plan in enumerate(plans, 1):
        errors = [*plan["issues"], *discrepancies(program["schedule"], plan["rooms"])]
        values = {k: v for k, v in plan["metrics"].items() if type(v) in (float, int, bool) or v is None}
        summary.append(
            {"candidate": index, "metrics": values, "n_issues": len(errors), "issues": errors[:10]}
        )
    return {
        "sources": versions,
        "decision": args["decision"],
        "plans": plans,
        "comparison": summary,
        "method": method,
    }


def explore(args, read):
    from .search import solve

    versions, case, program, org = current(read, *PRE)
    journal = {}
    plans = solve(
        case["project"],
        program["schedule"],
        required=org["required"],
        strategy=org["strategy"],
        seed=args["seed"],
        journal=journal,
    )
    return proposal(
        args, versions, program, plans, strategy=org["strategy"], seed=args["seed"], journal=journal
    )


def select(args, read):
    versions, _, _, _, study = current(read, *PRE, "study")
    index = args["candidate"] - 1
    if not 0 <= index < len(study["plans"]):
        raise ToolError("missing_candidate", "No such candidate. See study comparison or seek rework.")
    plan = study["plans"][index]
    return {
        "sources": versions,
        "decision": args["decision"],
        "candidate": index + 1,
        "digest": fingerprint(plan),
        "summary": study["comparison"][index],
    }


def assess(args, read):
    from .review import check

    versions, case, program, org, study, selection = current(read, *PRE, "study", "selection")
    plan = study["plans"][selection["candidate"] - 1]
    if fingerprint(plan) != selection["digest"]:
        raise ToolError("different_geometry", "Regenerate selection against current study")
    values, errors = check(case["project"], plan, org["required"])
    issues = list(
        dict.fromkeys([*errors, *plan["issues"], *discrepancies(program["schedule"], plan["rooms"])])
    )
    if not plan.get("doors") or not plan.get("walls"):
        issues.append("missing_construction_geometry")
    if issues and args["verdict"] == "accept":
        raise ToolError("blocking_findings", "Issue a review requesting rework: " + ", ".join(issues[:8]))
    if (args["verdict"] == "accept") != (args["return_to"] == "none"):
        raise ToolError("review_owner", "Return to a specialist for revision; use none only for acceptance.")
    return {
        "sources": versions,
        "decision": args["decision"],
        "verdict": args["verdict"],
        "issues": issues,
        "metrics": values,
        "return_to": args["return_to"],
    }


EXPLORE = Tool(
    "explore_building",
    "用已发布的策划和组织决策生成建筑候选。seed 取非负整数，记录实际选择。"
    "查看 project_work.study 的实测摘要后可选案或返工。",
    object_schema(**BASE, seed={"type": "integer", "minimum": 0, "maximum": 2147483647}),
    explore,
    publishes="study",
)
SELECT = Tool(
    "select_plan",
    "依据当前实测摘要选择候选编号并说明权衡，留给独立审查。",
    object_schema(**BASE, candidate=POSITIVE),
    select,
    publishes="selection",
)
ASSESS = Tool(
    "assess_plan",
    "复算当前选案的几何与路径、核对房间实数和面积。判定通过时 return_to 用 none，"
    "返工时指出问题、对象和调整角色。",
    object_schema(**BASE, verdict=VERDICT, return_to=RETURN),
    assess,
    publishes="review",
)


def amendment_tool(order):
    """Change the historical delivered version, even if a subsequent trial is rejected."""

    def amend(args, read):
        from .search import revise

        versions, case, program, org = current(read, *PRE)
        if versions != order["sources"]:
            raise ToolError("obsolete_order", "The accepted program or organization has changed.")
        base = order["base"]
        opening = next((d for d in base["doors"] if d["id"] == args["door_id"]), None)
        if not opening or opening["kind"] != "single" or args["room_id"] not in opening["spaces"]:
            raise ToolError("unknown_door", "Use a single-leaf door on the designated room.")
        try:
            changed = revise(case["project"], base, args["room_id"], args["action"], required=org["required"])
        except ValueError as err:
            raise ToolError("edit_failed", str(err)) from err
        before = {d["id"]: d for d in base["doors"]}
        after = {d["id"]: d for d in changed["doors"]}
        different = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        if different != [opening["id"]] or opening["id"] not in after:
            raise ToolError("affected_range", f"Unexpected changed openings: {different[:10]}")
        updated = after[opening["id"]]
        if args["action"] == "widen" and updated["clear_width"] <= opening["clear_width"]:
            raise ToolError("width_unchanged", "Requested clear width increase was not achieved")
        report = {
            field: [opening[field], updated[field]]
            for field in ("kind", "width", "clear_width", "reverse", "wall_id", "offset")
        }
        method = {
            "parent": order["parent"],
            "request": order["request"],
            "room_id": args["room_id"],
            "action": args["action"],
            "door_id": args["door_id"],
            "before_after": report,
            "changed_openings": different,
        }
        return proposal(args, versions, program, [changed], **method)

    return Tool(
        "amend_opening",
        "对已交付的单扇门提出局部修订并重验。widen 增宽，reverse 交换铰接侧，"
        "sliding 改推拉。expected_revision 取 study 当前版本，后续可用 select_plan 确认。",
        object_schema(**BASE, room_id=LABEL, door_id=LABEL, action={"enum": ["widen", "reverse", "sliding"]}),
        amend,
        publishes="study",
    )


def exchange_tool(order):
    """Offer a second local operation without handing the model the client's answer key."""

    def swap(args, read):
        from .local import exchange

        versions, case, program, org = current(read, *PRE)
        if versions != order["sources"]:
            raise ToolError("obsolete_order", "The client no longer refers to the active program.")
        base = order["base"]
        first, second = args["room_id"], args["other_room_id"]
        try:
            changed = exchange(case["project"], base, first, second, required=org["required"])
        except ValueError as exc:
            raise ToolError("exchange_failed", str(exc)) from exc
        old = {r["id"]: r for r in base["rooms"]}
        new = {r["id"]: r for r in changed["rooms"]}
        moved = sorted(k for k in old if old[k]["box"] != new[k]["box"])
        if moved != sorted([first, second]) or base["changes"] != changed["changes"]:
            raise ToolError("affected_range", "Do not move unrelated rooms or lose earlier edits")
        protected = {d["id"]: d for d in base["doors"] if set(d["spaces"]) & set(base["changes"])}
        updated = {d["id"]: d for d in changed["doors"]}
        if any(updated.get(k) != d for k, d in protected.items()):
            raise ToolError("prior_door", "A previous approved door has changed")
        method = {
            "parent": order["parent"],
            "request": order["request"],
            "action": "exchange",
            "moved": moved,
            "preserved_doors": sorted(protected),
            "before_after": {k: [old[k]["box"], new[k]["box"]] for k in moved},
        }
        return proposal(args, versions, program, [changed], **method)

    return Tool(
        "exchange_rooms",
        "已交付方案中两个等面积不同功能房间交换位置。保留同一房间的编号及已批准的门修改。"
        "expected_revision 取 study 当前版本。按委托提供两个房间 ID。",
        object_schema(**BASE, room_id=LABEL, other_room_id=LABEL),
        swap,
        publishes="study",
    )
