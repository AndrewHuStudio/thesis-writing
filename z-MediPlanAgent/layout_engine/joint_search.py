"""A trial begins with the current graph, never a prior floor. A diagnostic cannot be selected."""

from time import perf_counter
from .layer_search import solve as initial
from .form_refit import refine
from .openings import common
from tools.campus_patterns import cases


def entry_limits(m, r, c):
    # A design option selected by Topology, not a universal setback.
    item = c["frontage"]
    if item["choice"] != "face":
        return
    i = item["face"]
    direction = 1 if i < 2 else -1
    main = r[item["main"]]
    for k, v in r.items():
        amount = 1 if k in c["hierarchy"] else 2
        m.add((main[i] - v[i]) * direction <= round(10 * c["pitch"] * amount))


def arrival(plan, c):
    gate = next(d for d in plan["doors"] if d["b"] == "@main")
    i = c["frontage"]["face"]
    j = 1 - i % 2
    u = gate["point"][j]
    station = gate["point"][1 - j]
    pitch = c["pitch"]
    before = {k: (station - r[i]) * (1 if i < 2 else -1) for k, r in plan["boxes"].items()}
    flanks = []
    for k, r in plan["boxes"].items():
        if before[k] <= 0:
            continue
        gap = max(r[j] - u, u - r[j + 2])
        if gap <= pitch:
            flanks.append((k, round(before[k], 2), "left" if r[j] < u else "right", round(gap, 2)))
    deep = [max((d for k, d, side, gap in flanks if side == s), default=0) for s in ("left", "right")]
    conflict = []
    if c["frontage"]["choice"] == "face":
        conflict = [k for k, v in before.items() if v > pitch * (1 if k in c["hierarchy"] else 2) + 1e-6]
    elif min(deep) > 2 * pitch:
        conflict = [k for k, d, s, gap in flanks if d > 2 * pitch]
    return dict(choice=c["frontage"]["choice"], gate=gate["a"], flanks=flanks, review=conflict)


def operations(p, d, plan, check):
    facts = []
    g = d["graph"]
    for r in cases(p):
        a, b = r["a"], r["b"]
        x, y = plan["boxes"][a], plan["boxes"][b]
        wall = common(x, y)
        actual = [e["kind"] for e in plan["doors"] if {e["a"], e["b"]} == {a, b}]
        obligations = [e["id"] for e in g["relations"] if {e["a"], e["b"]} == {a, b}]
        facts.append(
            r
            | dict(
                relations=obligations,
                shared=round(wall[3] - wall[2], 2) if wall else 0,
                same_group=g["nodes"][a]["group"] == g["nodes"][b]["group"],
                openings=actual,
            )
        )
    waste = next(e["a"] for e in g["relations"] if e["b"] == "@waste")
    dirty = [k for k, r in p["rooms"].items() if r["name"] in ("污物与污洗专用梯", "污洗", "污物暂存")]
    if "commission09" in p:
        dirty = [k for k,r in p["rooms"].items() if r["activity"] in ("污物专梯", "污洗", "污物暂存")]
    issues = [k + " 污物接入缺失" for k in dirty if k not in check["levels"].get("waste@waste", {})]
    for trip in p["trips"]:
        if trip["gate"] in ("main", "logistics", "staff") and any(
            waste in leg for leg in check["legs"][trip["id"]]
        ):
            issues.append(trip["id"] + " 使用污物段 " + waste)
    for r in facts:
        if r["kind"] == "window" and "window" not in r["openings"]:
            issues.append(r["a"] + " 缺窗口 " + r["b"])
        if r["kind"] == "operation" and not r["shared"]:
            issues.append("控制与机房缺操作邻面 " + r["a"] + " " + r["b"])
    return dict(pairs=facts, dirty=dirty, issues=issues, entry=arrival(plan, d["concept"]))


def diagnostic(report, d, errors):
    g = d["graph"]
    events = report["events"]
    gaps = [v["spaces"] for t in events for v in t.get("gaps", [])][:4]
    groups = [k for k, r in report.get("locals", {}).items() if "verified" not in r["status"]]
    portals = {}
    for e in g["relations"]:
        if e["type"] not in ("door", "open", "window") or e["level"] != "must":
            continue
        for k in ("a", "b"):
            if g["nodes"][e[k]]["group"] in ("public", "back"):
                portals.setdefault(e[k], []).append(e["id"])
    busy = sorted(portals, key=lambda k: -len(portals[k]))[:3]
    if not errors:
        advice = "核对功能配对、入口与行程，按实际核验选案。"
    elif groups:
        advice = "局部无法形成已验证候选，复查该组对外接口、科内分配或相邻策略。"
    elif gaps:
        advice = "整层拼合余隙，结合列出的边界房间调整服务分配和上级节点。"
    elif "operations" in report:
        advice = "复查实际入口两侧组团、控制室操作面或受控通行，不再复用同一组织。"
    else:
        advice = "核对高负荷节点的跨段接口，减少多个房间同时夹在两条主干间。UNKNOWN 只代表限时未找到，列出的是检查对象。"
    return dict(
        macro=report["coarse"]["status"],
        errors=errors[:4],
        groups=groups,
        local_members={u: report["locals"][u]["rooms"] for u in groups},
        gaps=gaps,
        inspect={k: portals[k][:6] for k in busy},
        advice=advice,
    )


def solve(p, d, ctl):
    start = perf_counter()
    solver = ctl | dict(estimate_groups=True)
    result = initial(p, d, solver)
    report = result["search"]
    report.update(compiled=d["graph"], geometry_input=d["concept"], prefer=d["preference"], new_intent=True)
    if not result["errors"]:
        old = result["intent"] | dict(gates=d["gates"])
        report["initial"] = dict(plan=result["plan"], plan_id=result["check"]["plan_id"])
        # Relative quartiles measured on local room annotations, no solved poses.
        candidate = refine(
            p,
            d,
            solver,
            prior=dict(intent=old, plan=result["plan"]),
            profile={"consult": [1.19, 1.357, 1.512], "depth": [3.616, 4.353, 5.252]},
            axes="0101",
            radius=125,
            budget=0.82,
        )
        report["form"] = candidate["search"]
        if not candidate["errors"]:
            revised = operations(p, d, candidate["plan"], candidate["check"])
            if "commission09" in p:
                from .brief_grid import exterior

                revised["issues"].extend(exterior(p, candidate["plan"], d)["alerts"])
            if not revised["entry"]["review"] and not revised["issues"]:
                result.update(plan=candidate["plan"], check=candidate["check"], intent=candidate["intent"])
                report["refined"] = True
        if ctl.get("contacts"):
            from .contacts11b import select

            select(p, d, result, ctl["contacts"])
        actual = operations(p, d, result["plan"], result["check"])
        report["operations"] = actual
        if "commission09" in p:
            from .brief_grid import exterior

            report["site_check"] = exterior(p, result["plan"], d)
            actual["issues"].extend(report["site_check"]["alerts"])
        errors = actual["issues"][:]
        if actual["entry"]["review"]:
            errors.append("入口两翼包夹或主厅背离所选前沿 " + str(actual["entry"]["review"][:6]))
        if errors:
            result["errors"] = errors
    report["feedback"] = diagnostic(report, d, result["errors"])
    if "operations" in report:
        op = report["operations"]
        report["feedback"].update(
            pairs=[[x["a"], x["b"], x["kind"], x["shared"]] for x in op["pairs"]],
            entry_review=op["entry"]["review"][:6],
            dirty=op["dirty"],
        )
    if "commission09" in p:
        from .brief_grid import feedback

        feedback(report, d)
    result["seconds"] = round(perf_counter() - start, 4)
    return result


def seam_repair(p, g, sizes, c, q, row, seed):
    """Relieve verified residual pockets before asking for a different local inventory."""
    from .form_lines import sweep
    from .concept_grid import review_with_grid
    from .form_refit import shell

    if not row.get("gaps") or c.get("court"):
        return row, []
    footprint = shell(q["boxes"])
    control = dict(
        radius=145,
        budget=0.60,
        pitch=c["pitch"],
        seed=seed,
        shell_dm2=round((footprint.buffer(0.16, join_style="mitre").area - footprint.area) * 100),
        pockets=[set(v["spaces"]) for v in row["gaps"]],
    )
    data = dict(graph=g, sizes=sizes, gates=dict(main=c["frontage"]["main"]))
    if "form" in c:
        data["concept"] = c
    trace = []
    pos = q
    for axis in (1, 0, 1):
        out = sweep(p, data, pos, axis, dict(consult=[1.19, 1.357, 1.512], depth=[3.616, 4.353, 5.252]), control)
        item = dict(scope="joint walls", axis=axis, status=out["status"], accepted=False)
        trace.append(item)
        if "position" not in out:
            continue
        pos = out["position"]
        candidate = review_with_grid(p, g, sizes, pos, c["pitch"], seed)
        item["errors"] = candidate["errors"][:3]
        item["changed"] = [k for k in p["rooms"] if q["boxes"][k] != pos["boxes"][k]]
        if not candidate["errors"]:
            item["accepted"] = True
            return candidate, trace
        if candidate.get("gaps"):
            control["pockets"] = [set(v["spaces"]) for v in candidate["gaps"]]
    return row, trace
