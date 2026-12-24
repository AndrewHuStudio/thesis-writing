"""Summaries visible to the four roles. Historical geometries never become selectable here."""

from collections import Counter
from math import dist
from .group_brief import BRIEF, ORG, STUDY, PROJECT
from layout_engine.validation import geometry_id, fingerprint
from core.tools import ToolError


def diagnostics(p, o, plan, clear):
    from layout_engine.openings import common
    from layout_engine.journeys import centre

    spec = o["care"]
    area, ratios, depths = {}, {}, Counter()
    for k, r in p["rooms"].items():
        b = plan["boxes"][k]
        h = plan["boxes"][plan["access"][k]]
        axis = common(b, h)[0]
        depths[round(b[axis + 2] - b[axis], 1)] += 1
        x, y = b[2] - b[0] - 0.2, b[3] - b[1] - 0.2
        ratios[k] = max(x, y) / min(x, y)
        area[k] = round((clear[k] / r["area"] - 1) * 100, 1)
    clinics = [k for k, r in spec["rooms"].items() if r["kind"] == "consultation"]
    target = sum(p["rooms"][k]["area"] for k in clinics)
    error = sum(clear[k] for k in clinics) - target
    steps = []
    for i, join in enumerate(o.get("joins", [])):
        if not join["gap"]:
            for a, b in zip(plan["edges"][i], plan["edges"][i + 1]):
                if 0.01 < abs(a - b) < 2:
                    steps.append(round(abs(a - b), 2))
    extra = {}
    if spec["version"] < 5:
        gaps = {}
        for e in spec["links"]:
            if e["mode"] == "near":
                a, b = e["a"], e["b"]
                gaps[a + "-" + b] = round(dist(centre(plan["boxes"][a]), centre(plan["boxes"][b])), 1)
        # Route the designated pairs as staff separately. These supplemental legs must
        # never alter the frozen list, its reachability count or its mean.
        from layout_engine.journeys import journeys

        legs = [
            dict(id=e["a"] + "-" + e["b"], stops=[e["a"], e["b"]], gate="main", role="staff")
            for e in spec["links"]
            if e["mode"] in {"near", "work", "return"}
        ]
        paths, blocked = journeys(p | dict(trips=legs), o, plan)
        extra = dict(
            staff_walk_m={t["id"]: round(t["indoor"], 1) for t in paths},
            staff_walk_errors=blocked,
            centre_distance_m=gaps,
        )
    return dict(
        **extra,
        clinic_extra_m2=round(error, 2),
        clinic_extra_pct=round(100 * error / target, 2) if target else None,
        elongated_clinics=sum(ratios[k] > 2.00001 for k in clinics),
        clinic_count=len(clinics),
        worst_room_pct={k: area[k] for k in sorted(area, key=area.get, reverse=True)[:3]},
        common_depth=depths.most_common(2),
        small_steps_m=steps,
        lobby_doors=spec.get("lobby_doors", []),
        direct=len(o["direct"]),
        windows=len(spec["windows"]),
        returns=len(plan.get("returns", {})),
        status=plan["solver"]["status"],
    )


def archive(prior, rev, sources):
    if not prior or any(sources[k] != prior["sources"].get(k) for k in (PROJECT, BRIEF)):
        return []
    records = list(prior.get("history", []))
    previous = prior["sources"][ORG]
    if previous == sources[ORG] or "care" not in prior["intent"]:
        return records
    trials = []
    for i, t in enumerate(prior["trials"], 1):
        if not t["errors"]:
            trials.append(
                dict(
                    candidate=i,
                    geometry=geometry_id(t["plan"]),
                    control=t["control"],
                    metrics=t["report"],
                    assessment=fingerprint(t["metrics"]),
                )
            )
    if trials:
        records.append(
            dict(
                organization=previous,
                study=rev,
                base=prior["base"],
                intent=prior["intent"],
                sources=prior["sources"],
                decision=prior["organization_reason"],
                trials=trials,
            )
        )
    return records


def restored(read, n, b, revision):
    _, study = read([STUDY])[STUDY]
    for rec in (study or {}).get("history", []):
        if (
            rec["organization"] == n
            and rec["sources"][BRIEF] == revision
            and rec["sources"][PROJECT] == b["sources"][PROJECT]
            and rec["intent"]["care"]["project"] == fingerprint(b["problem"])
        ):
            return rec["intent"]
    raise ToolError("restore", "原意图不在当前委托和任务书版本的可比较记录内")


def comparisons(study):
    return [
        dict(
            restore=h["organization"],
            decision=h["decision"][:120],
            options=[
                dict(
                    control=t["control"],
                    **({"mean": t["metrics"]["mean"]} if "mean" in t["metrics"] else {}),
                    clinic_extra=t["metrics"]["clinic_extra_pct"],
                    direct=t["metrics"]["direct"],
                )
                for t in h["trials"]
            ],
        )
        for h in study.get("history", [])
    ]
