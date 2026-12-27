"""Frozen access evidence for design judgement, never a membership rule."""

import json


def predict(rooms, model=None, public=True):
    from .group_brief import forecast
    return forecast(rooms, model=model, public=public)



def pairs(prediction):
    if not prediction:
        return set()
    return {tuple(sorted((r["from_id"], r["to_id"]))) for r in prediction["candidates"]}


def advisory(brief):
    rooms = brief["problem"]["rooms"]
    rows = []
    for edge in (brief["prediction"] or {}).get("candidates", []):
        a, b = edge["from_id"], edge["to_id"]
        rows.append([a, b, round(edge["logit"], 3)])

    def priority(edge):
        return not any(rooms.get(k, {}).get("kind") == "consultation" for k in edge[:2])

    return sorted(rows, key=priority)[:22]


def audit(prediction, org, plan):
    actual = {
        tuple(sorted("FOY" if k == "$hall" else k for k in [d["a"], d["b"]]))
        for d in plan["doors"]
        if d["kind"] not in ("entry", "window")
    }
    reviewed = {tuple(sorted(e)): decision for decision in ("adopt", "reject") for e in org.get(decision, [])}
    return [
        dict(pair=e, decision=reviewed.get(e, "unreviewed"), realized=e in actual)
        for e in sorted(pairs(prediction))
    ]
