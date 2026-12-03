"""Pair-level evidence fusion. Confidence values are declared heuristic strengths."""

from collections import defaultdict
from itertools import combinations

from domain.floor_draft import fingerprint
from domain.inputs import pair_key
from domain.topology_semantics import AFFINITY, group, role


INCOMPATIBLE = {
    "direct": {"forbid_direct", "via_corridor", "separate"},
    "separate": {"adjacent", "near", "direct"},
}


def conflict(label, pair, basis):
    return dict(label=label, pair=list(pair), basis=basis, status="failed", owner="topology")


def predict(rooms, rules, templates, preferences, prior, model_rows):
    ids = {r["id"] for r in rooms}
    indexed = defaultdict(list)
    issues = []
    for rule in rules:
        pair = tuple(rule["pair"])
        if not set(pair) <= ids:
            issues.append(conflict("关系引用了缺失的空间", pair, rule["source"]))
        else:
            indexed[pair].append(rule)
    cases = defaultdict(list)
    for template in templates:
        for a, b, kind in template["patterns"]:
            cases[(a, b)].append((kind, template["id"], template["confidence"]))
    cache = {tuple(p["pair"]): p for p in prior}
    model = {tuple(row["pair"]): row for row in model_rows if row.get("nominated")}
    predicted = []
    reused = 0
    for left, right in combinations(rooms, 2):
        pair = pair_key(left["id"], right["id"])
        types = pair_key(role(left), role(right))
        groups = (group(left), group(right))
        constraints = indexed[pair]
        evidence = cases[types]
        cluster = "cluster_consultation" in preferences and types == ("consultation", "consultation")
        signature = fingerprint([types, groups, constraints, evidence, cluster, model.get(pair)])
        hard = {row["relation"] for row in constraints if row["priority"] == "hard"}
        if any(hard & INCOMPATIBLE.get(k, set()) for k in hard):
            issues.append(conflict("硬约束相互排斥", pair, [r["source"] for r in constraints if r["priority"] == "hard"]))
        if pair in cache and cache[pair]["signature"] == signature:
            predicted.append(cache[pair])
            reused += 1
            continue
        votes = [dict(relation=r["relation"], strength=1. if r["priority"] == "hard" else .96,
                      priority=r["priority"], source=r["source"]) for r in constraints]
        if cluster:
            votes.append(dict(relation="adjacent", strength=.95, source="用户要求集中诊室", priority="soft"))
        if types in AFFINITY:
            kind, strength, source = AFFINITY[types]
            votes.append(dict(relation=kind, strength=strength, priority="soft", source=source))
        if groups[0] == groups[1] and groups[0] != "未分组":
            votes.append(dict(relation="near", strength=.55, priority="soft", source=f"同组团 · {groups[0]}"))
        for kind, case, confidence in evidence:
            votes.append(dict(relation=kind, strength=.75 * confidence, priority="soft", source=f"案例类型模式 · {case}"))
        if pair in model:
            row = model[pair]
            votes.append(dict(relation="direct", strength=.60, priority="soft",
                              source="access_gcn", model_score=row["score"], rank=row["rank"],
                              rank_scope=row["rank_scope"], support=row["support"]))
        predicted.append(dict(pair=list(pair), signature=signature, evidence=votes,
                              relation=max((v for v in votes if v["priority"] != "pending"),
                                           key=lambda v: v["strength"], default={"relation": "unknown"})["relation"]))
    return predicted, issues, dict(reused_pairs=reused, recomputed_pairs=len(predicted)-reused)


def design_relations(predictions, strategy, direct_allowlist=None):
    """Keep typed non-walkable edges distinct from room doors; protect required prohibitions."""
    from domain.topology_graph import connection
    edges = []
    used = set()
    priorities = []
    spatial = []
    model_votes = {}
    for row in predictions:
        pair = tuple(row["pair"])
        evidence = sorted((v for v in row["evidence"] if v["priority"] != "pending"),
                          key=lambda v: -v["strength"])
        hard = {v["relation"] for v in evidence if v["priority"] == "hard"}
        for vote in evidence:
            if vote["source"] == "access_gcn":
                model_votes[pair] = {k: vote[k] for k in ("model_score", "rank", "rank_scope", "support")}
        suppressed = {v["relation"] for v in evidence if v["relation"] in ("forbid_direct", "separate", "via_corridor")}
        chosen = set()
        for v in evidence:
            kind = v["relation"]
            if (kind in chosen or any(kind in INCOMPATIBLE.get(k, ()) or k in INCOMPATIBLE.get(kind, ())
                                      for k in hard | chosen)):
                continue
            if kind == "direct" and (v["priority"] == "hard" or
                    (not suppressed and (direct_allowlist is None or pair in direct_allowlist))):
                priorities.append((v["priority"] != "hard", -v["strength"], pair, v))
            if kind in ("adjacent", "near", "separate") and (v["priority"] == "hard" or
                    (not chosen and (strategy == "grouped" or v["strength"] >= .7))):
                spatial.append((v["priority"] != "hard", -v["strength"], pair, v))
                chosen.add(kind)
    # The evidence table can be dense. Limit inferred physical-neighbor intents per
    # room, so all rooms of a department do not become mutual adjacency requests.
    degree = defaultdict(int)
    budget = 3 if strategy == "grouped" else 2
    for optional, strength, pair, vote in sorted(spatial, key=lambda item: item[:3]):
        if optional and strength > -.95 and any(degree[rid] >= budget for rid in pair):
            continue
        edges.append(connection(*pair, vote["relation"], vote["source"], modes=[], priority=vote["priority"]))
        for rid in pair:
            degree[rid] += 1
    seen = set()
    for optional, strength, pair, vote in sorted(priorities, key=lambda item: (
            item[0], item[1], model_votes.get(item[2], {}).get("rank", float("inf")), item[2])):
        if pair in seen or (optional and ((strategy == "central" and pair not in model_votes)
                                          or strength > -.5 or used.intersection(pair))):
            continue
        edge = connection(*pair, "access", vote["source"], modes=[], priority=vote["priority"])
        if pair in model_votes:
            edge["model_evidence"] = model_votes[pair]
        edges.append(edge)
        seen.add(pair)
        used.update(pair)
    return edges
