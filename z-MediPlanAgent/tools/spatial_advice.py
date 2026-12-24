"""Frozen access evidence for design judgement, never a membership rule."""

import json
from .medigraph import TAXONOMY_PATH, FROZEN_RUN, score_instances
from layout_engine.validation import fingerprint


def predict(rooms, model="GCN", public=True):
    taxonomy = json.loads(TAXONOMY_PATH.read_bytes())
    inputs = []

    def node(k, kind, level, zone, scope):
        inputs.append(
            dict(
                id=k,
                semantics=dict(type=kind, level=level, functional_zone=zone, known="confirmed", scope=scope),
            )
        )

    for k, r in rooms.items():
        level = {"hall": "open_space", "vertical_core": "core_block"}.get(r["kind"], "room")
        node(k, r["kind"], level, r.get("zone", "unknown"), r.get("scope", "unknown"))
    if public:
        node("FOY", "hall", "open_space", "Z01", "shared_public_service")
        node("SPINE", "corridor", "open_space", "Z14", "outpatient")
    payload = dict(taxonomy_version=taxonomy["version"], instances=inputs)
    raw = score_instances(payload, model=model, frozen_run=FROZEN_RUN)
    return raw | dict(input_sha256=fingerprint(payload), instances=inputs)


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
