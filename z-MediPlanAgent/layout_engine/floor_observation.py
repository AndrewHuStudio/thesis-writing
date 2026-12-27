"""Tie envelope evidence to the evaluated pose, never to an earlier search hint."""
from .floor_policy import envelope_errors, public_spans, span_excess, support_span
from .validation import fingerprint


def _context(p, c):
    return fingerprint([p["gross"], c.get("exterior_uses", []), c.get("reserve_domain")])


def partition(voids, uses):
    """Disjoint on the measured axes. No credit against shell or enclosure."""
    from shapely import Polygon, box, union_all, get_parts

    def parts(geometry):
        return [dict(bounds=list(v.bounds), outline=list(map(list, v.exterior.coords)),
                     holes=[list(map(list, ring.coords)) for ring in v.interiors])
                for v in get_parts(geometry) if v.area > 1e-7]

    reserved = union_all([box(*e["extent_m"]) for e in uses if e["clear"]])
    pockets = []
    for gap in voids:
        polygon = Polygon(gap["outline"], gap["holes"])
        held = polygon.intersection(reserved)
        residual = polygon.difference(reserved)
        pockets.append(dict(bounds=gap["bounds"], axis_m2=gap["axis_m2"],
                            protected_m2=round(held.area, 4), residual_m2=round(residual.area, 4),
                            protected=parts(held), residual=parts(residual)))
    return pockets


def delta(before, after):
    """Coordinates in metres. Store both sides, including gate and opening shifts."""
    def changes(a, b):
        return {k: [a.get(k), b.get(k)] for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}

    def doors(plan):
        return {d["id"]: d for d in plan.get("doors", ())}

    return dict(boxes=changes(before["boxes"], after["boxes"]),
                doors=changes(doors(before), doors(after)),
                gates=changes(before.get("gates", {}), after.get("gates", {})))


def _balance(p, c, plan, *, graph=None):
    """Measure exactly one pose. Do not carry over gaps or deduct outdoor space."""
    from .floor_check import envelope
    from .handoff11 import outdoor_observations
    from .floor_concept import failures

    env = envelope(plan)
    uses = list(outdoor_observations(c, plan, env["voids"]))
    pockets = partition(env["voids"], uses)
    shared = round(sum(v["protected_m2"] for v in pockets), 4)
    shell = env["shell_m2"]
    low, high = p["gross"]
    violations = list(failures(c, plan, graph)) if graph is not None else []
    return dict(
        pose=fingerprint(plan), axis_m2=env["axis_m2"], shell_m2=shell,
        wall_m2=round(shell - env["axis_m2"], 3), bounds_m2=p["gross"],
        excess_m2=round(max(shell - high, low - shell, 0), 3),
        unassigned_m2=env["unassigned_m2"], protected_gap_m2=shared,
        unexplained_m2=round(sum(v["residual_m2"] for v in pockets), 4),
        context=_context(p, c), pockets=pockets, enclosure_errors=list(envelope_errors(env, p["gross"])),
        axis_holes=env["axis_holes"], cavities=len(env["wall_cavities_m2"]),
        outdoor=uses, violations=violations,
    ), env


def improvement(old, new):
    """Only rank intermediate repairs. A solved floor still requires the full audit."""
    if any(not use["clear"] for use in new["outdoor"]):
        return "outdoor"
    if new["excess_m2"] > old["excess_m2"]:
        return "gross"
    if new["violations"]:
        return "intent"
    measures = ("unexplained_m2", "unassigned_m2", "axis_holes", "cavities")
    if any(new[k] > old[k] for k in measures):
        return "enclosure"
    if any(new[k] < old[k] for k in ("excess_m2", *measures)):
        return "improved"
    return "unchanged"


def compare(p, g, c, best, candidate, event):
    """Persist both versions of a decision, including measured rejections."""
    if not candidate.get("plan"):
        event["decision"] = "missing geometry"
        return False
    old = measured(p, g, c, best)
    new = measured(p, g, c, candidate)
    verdict = improvement(old, new)
    if (not candidate["errors"] and not new.get("enclosure_errors")
            and not (new["excess_m2"] or new["violations"]) and verdict != "outdoor"):
        verdict = "verified"
    elif any(e not in ("gross", "enclosure") for e in candidate["errors"]):
        verdict = "audit"
    event.update(source=old["pose"], measured=new, decision=verdict,
                 delta=delta(best["plan"], candidate["plan"]))
    return verdict in ("verified", "improved")


def measured(p, g, c, row):
    plan = row["plan"]
    cached = row.get("balance", {})
    if cached.get("pose") != fingerprint(plan) or cached.get("context") != _context(p, c):
        row["balance"] = balance(p, c, plan, graph=g)
    return row["balance"]


def balance(p, c, plan, *, graph=None):
    return _balance(p, c, plan, graph=graph)[0]


def capture(p, g, c, row):
    from .form_intent import spans, bounds

    plan = row["plan"]
    actual, env = _balance(p, c, plan, graph=g)
    b = plan["boxes"]
    r = {k: [round(v * 10) for v in z] for k, z in b.items()}
    limits = dict(public_spans(c))
    for k, node in g["nodes"].items():
        if node["group"] == "back":
            limits[k] = support_span(c["pitch"])
    residual = []
    if "form" in c:
        for k, n in spans(c):
            limits[k] = min(n, limits.get(k, n))
        residual = [dict(rule=key, over_m=over / 10) for key, over in bounds(c, r) if over > 0]
    issues = [dict(node=k, observed_m=a / 10, maximum_m=b / 10)
              for k, a, b in span_excess(r, limits.items())]
    return dict(
        pose=actual["pose"], boxes=b, doors=plan["doors"], courts=plan.get("courts", []),
        grid=plan.get("grid"), columns=plan.get("columns"), pitch=c["pitch"],
        bounds_m2=p["gross"], shell_m2=env["shell_m2"], errors=row["errors"],
        envelope_errors=list(envelope_errors(env, p["gross"])), span_excess=issues,
        form_excess=residual, outdoor=actual["outdoor"], balance=actual,
        voids=env["voids"], axis_holes=env["axis_holes"], wall_cavities_m2=env["wall_cavities_m2"],
        grid_attempts=[z.get("errors", [])[:2] for z in row.get("grids", [])],
    )


def incident(d, nodes):
    return [e["id"] for e in d["graph"]["relations"]
            if e["level"] == "must" and {e["a"], e["b"]} & nodes][:10]


def diagnosis(d, report):
    """Same policy for direct, projected, inventory-exchange and reservation trials."""
    rows = []
    coarse = report["coarse"]
    budget = report.get("inventory")
    if budget and (budget["reallocate"] or budget["missing"]):
        level = budget["fixed_trunk_inventory_gap_m2"]
        lower = budget["fixed_trunk_lattice_gap_m2"]
        loads = coarse["occupation"]["accepted"]["by_node_m2"]
        nodes = sorted((k for k in loads if k not in budget["groups"]
                        and k in d["graph"]["nodes"]), key=loads.get, reverse=True)[:4]
        rows.append(dict(
            stage="inventory", owner="Layout", nodes_m2={k: loads[k] for k in nodes},
            relations=incident(d, set(nodes)), limit_m2=budget["axis_limit_m2"],
            over_m2=level, lattice_gap_m2=lower, missing=budget["missing"],
            support_dm=budget["support_dm"], bound_m2=budget["inventory_m2"],
            observed_m2=budget["trunks_m2"], resolved=any("state" in ev["position"] for ev in report["events"]),
            scope="仅固定本次预留主干与已生成的局部库存。正差额为超过轴线预控的面积，不是整层无解证明。",
            action="重分配主干、组团朝向及接面。若调整必要接入或服务范围，须由 Topology 重新发布。",
        ))
    probes = [("guide", coarse)]
    for ev in report["events"]:
        if "screened_out" in ev:
            probes.append((str(ev["turn"]) + "/screen", ev["screened_out"]["candidate"]))
        probes.append((str(ev["turn"]), ev["position"]))
    for turn, q in probes:
        record = q.get("occupation", {})
        bad = record.get("rejected")
        if not bad:
            continue
        loads = bad["by_node_m2"]
        aux = [k for k in loads if d["graph"]["nodes"].get(k, {}).get("group") in ("back", "public")]
        keys = list(dict.fromkeys([*bad["span"], *sorted(aux, key=loads.get, reverse=True)[:3]]))
        rows.append(dict(
            stage=record["stage"], turn=turn, owner="Layout", recovery=q["status"],
            nodes_m2={k: loads[k] for k in keys}, relations=incident(d, set(keys)),
            observed_m2=bad["occupied_m2"], limit_m2=bad["axis_ceiling_m2"],
            over_m2=bad["overflow_m2"], span=bad["span"], resolution="accepted" in record,
            scope="该摆位超出可占用面积或支承跨度。节点为负荷提示，不是最小冲突集。",
        ))
    for event in report["events"]:
        pose = event.get("assessed")
        if not pose or not event["errors"]:
            continue
        gap = max(pose["voids"], key=lambda z:z["axis_m2"], default={})
        nodes = set(gap.get("spaces", [])) | {z["node"] for z in pose["span_excess"]}
        nodes.update(z["node"] for z in pose["outdoor"] if not z["clear"])
        rows.append(dict(
            stage="review", turn=event["turn"], owner="Layout", pose=pose["pose"],
            nodes=sorted(nodes), relations=incident(d, nodes), errors=event["errors"][:3],
            observed_m2=pose["shell_m2"], bounds_m2=pose["bounds_m2"], uncovered_m2=gap.get("axis_m2"),
            balance=pose.get("balance"),
            requirement="无未分配空隙。按同一墙线复核保护、柱网和总面积。",
            form=pose["form_excess"][:4], span=pose["span_excess"][:4],
            scope="修复后实际复核，不能外推全部组织不可行。",
        ))
    return rows
