"""Frozen direct-access ranking → screened, advisory Layout18 instance relationships."""

import json
from collections import Counter, defaultdict
from hashlib import sha256
from math import comb, isfinite

from core.workspace import ACCEPTANCE
from tools.layout10.partition import instances
from tools.layout12.predict import exclusions, semantics
from tools.layout12.priors import SPLITS_SHA
from tools.layout17.topology import zone
from tools.topology_gcn import FROZEN_RUN, MAX_SPACES, MODELS, score_batch, score_instances
from tools.topology_semantics import TAXONOMY_VERSION, read_taxonomy

# These are service fronts in the approved schedule, before placement or wall division.
SECTORS = {
    "entry": ("entry", "store", "front"),
    "west": ("urgent", "rescue", "control", "scanners"),
    "east": ("admit", "transfer", "sampling", "bench", "support"),
    "family": ("family",),
    "central": ("central",),
}
PART = {sector: part for part, sectors in SECTORS.items() for sector in sectors}
SCOPE = {
    "急诊中心": "emergency",
    "住院联系": "inpatient",
    "公共服务": "shared_public_service",
    "便民服务": "shared_public_service",
    "检验中心": "shared_medical_technical",
    "医学影像": "shared_medical_technical",
    "药房": "shared_medical_technical",
    "保障": "institutional_operations",
    "后勤运维": "institutional_operations",
}


def roster(c):
    """Only stable instances which exist before growth. Exclude optional connecting segments."""
    rows = list(instances(c["schedule"]))
    for row in c["schedule"]:
        if row["count"] != 1:
            raise ValueError("Layout18 requires one stable row per room")
    for i, row in enumerate(c["schedule"]):
        part = PART.get(row["sector"], row["group"])
        back = row["sector"] in {"rear", "bench", "support", "store"} or row["use"] == "dispensing"
        rows[i] = row | {"id": rows[i]["id"], "part": part, "back": back}

    def node(key, kind="corridor", part="entry", back=False, scope="shared_public_service"):
        rows.append(
            {
                "id": key,
                "kind": kind,
                "part": part,
                "back": back,
                "scope": scope,
                "group": "交通",
                "use": key,
            }
        )

    node("lobby", "hall")
    node("windlock", "entrance")
    for group in c["departments"]:
        for suffix in ("branch", "side", "rail"):
            node(group + ":" + suffix, part=group, back=suffix != "branch", scope="outpatient")
    if not c["compact"]:
        node("pickup")
        node("drugrail", back=True, scope="institutional_operations")
        node("work", back=True, scope="institutional_operations")
    if c["acute"]:
        node("urgent:door", part="west", scope="emergency")
        node("urgent:route", part="west", scope="emergency")
    if c["imaging"]:
        node("diagnostic", part="west", scope="shared_medical_technical")
        node("imaging:link", part="west", scope="shared_medical_technical")
    if c["imaging"] or c["acute"]:
        node("west:back", part="west", back=True, scope="shared_clinical")
    if c["inpatient"]:
        node("transfer:door", part="east", scope="inpatient")
    if c["lab"]:
        node("sample:wait", part="east", scope="shared_medical_technical")
        for key in ("lab:access", "lab:back", "lab:relay"):
            node(key, part="east", back=True, scope="shared_medical_technical")
    if any(r.get("sector") == "support" for r in rows):
        node("ops:back", part="east", back=True, scope="institutional_operations")
    table = {r["id"]: r for r in rows}
    if not 2 <= len(rows) <= MAX_SPACES or len(table) != len(rows):
        raise ValueError(f"Expected 2–{MAX_SPACES} unique instances")
    return table


def projection(c):
    fields = read_taxonomy({})["fields"]
    nodes = []
    for key, row in roster(c).items():
        kind = "resuscitation" if row["use"] == "rescue" else row["kind"]
        scope = row.get("scope") or SCOPE.get(row["group"])
        if row["group"] in c["departments"]:
            scope = "outpatient"
        overrides = {}
        if kind in fields["type"] and kind != "unknown":
            overrides["scope"] = scope or "unknown"
            overrides["functional_zone"] = "Z14" if kind == "entrance" else zone(row)
            if kind == "corridor":
                overrides["level"] = "open_space"
        values = semantics({"kind": kind, "semantics": overrides | row.get("semantics", {})}, fields)
        nodes.append({"id": key, "semantics": values})
    return {"instances": nodes, "taxonomy_version": TAXONOMY_VERSION}


def _withhold(left, right):
    # This is a filter on unreviewed suggestions, not a prohibition on
    # professionally designed controlled doors (e.g. a staff entrance).
    if left["back"] != right["back"]:
        return "public_back"
    if "waste_handling" in (left["kind"], right["kind"]):
        return "waste_review"
    for a, b in ((left, right), (right, left)):
        if a["kind"] == "consultation" and (
            a["part"] != b["part"] or b["kind"] not in {"hall", "corridor"}
        ):
            return "clinical_privacy"
        if a.get("use") == b.get("use") == "waiting" and a["part"] != b["part"]:
            return "separate_waiting"
    return None


def screen(c, ranked, *, budget):
    """Apply a Top-N budget to a complete, descending list including all cutoff ties."""
    if not 1 <= budget <= len(ranked):
        raise ValueError("Missing predictions for this budget")
    nodes = {x["id"]: x["semantics"] for x in projection(c)["instances"]}
    spaces = roster(c)
    banned = exclusions(c, nodes)
    cutoff = ranked[budget - 1]["logit"]
    slots = budget - sum(x["logit"] > cutoff for x in ranked)
    tied = sum(x["logit"] == cutoff for x in ranked)
    previous = float("inf")
    pairs, blocked, seen = [], [], set()
    for item in ranked:
        a, b, score = item["from_id"], item["to_id"], item["logit"]
        if not isfinite(score) or score > previous or item["relation"] != "access":
            raise ValueError("Invalid direct-access ranking")
        previous = score
        if a == b or a not in nodes or b not in nodes:
            raise ValueError("Invalid candidate endpoints")
        edge = frozenset((a, b))
        if edge in seen:
            raise ValueError("Unexpected duplicate pair")
        seen.add(edge)
        if score < cutoff:
            continue
        pair = {"a": a, "b": b, "score": score, "weight": 1.0 if score > cutoff else slots / tied}
        reason = banned.get(edge)
        if reason is None and any(nodes[k]["known"] != "confirmed" for k in edge):
            reason = "unknown_use"
        reason = reason or _withhold(spaces[a], spaces[b])
        if reason:
            blocked.append(pair | {"reason": reason})
        else:
            pairs.append(pair)
    return pairs, blocked


CACHE = ACCEPTANCE / "layout18" / "prediction" / "raw"
RUN_SHA = "a12e4e87cd93320a7deaa37913050bb1af3be2040933d0facf7fd9dac74f5a8b"


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def cache_path(topology, model):
    if model not in MODELS:
        raise ValueError("Unknown frozen model")
    return CACHE / f"{model}-{digest(topology)}.json"


def _check(raw, model, topology):
    freeze = json.loads((FROZEN_RUN / "freeze.json").read_bytes())
    if (
        freeze["run_sha256"] != RUN_SHA
        or raw["freeze_run_sha256"] != RUN_SHA
        or sha256((FROZEN_RUN / "run.json").read_bytes()).hexdigest() != RUN_SHA
        or raw["checkpoint_sha256"] != freeze["checkpoints"][model]
        or raw["model"] != model
        or raw["split_sha256"] != SPLITS_SHA
        or raw["taxonomy_version"] != TAXONOMY_VERSION
        or raw["seed"] != 20261207
    ):
        raise ValueError("Wrong freeze, model, vocabulary or source split")
    n = len(topology["instances"])
    count = comb(n, 2)
    budget = min(n, count)
    ranked = raw["candidates"]
    if (
        raw["nodes"] != n
        or raw["scored_pairs"] != count
        or len(ranked) != min(MAX_SPACES, count)
        or raw["budget"] != len(ranked)
    ):
        raise ValueError("Incomplete or stale inference ranking")
    if (
        ranked[-1]["logit"] == ranked[budget - 1]["logit"]
        and raw["cutoff_slots"] < raw["cutoff_tied_pairs"]
    ):
        raise ValueError("Cutoff tie extends beyond frozen interface limit")
    return budget


def predict(c, model="Frequency"):
    """Re-use verified raw scores by exact semantic input. Always re-apply current exclusions."""
    return _predict(c, model, projection(c))


def local_projection(c, group):
    if group not in c["departments"]:
        raise ValueError("Expected a first-floor clinical department")
    nodes = roster(c)
    data = projection(c)
    return data | {"instances": [i for i in data["instances"] if nodes[i["id"]]["part"] == group]}


def predict_local(c, group, model="Frequency"):
    """Independent Top-N within one clinic, preventing whole-floor ties from crowding it out."""
    return _predict(c, model, local_projection(c, group)) | {"clinic": group}


def _cached_raw(topology, model):
    path = cache_path(topology, model)
    if path.is_file():
        blob = json.loads(path.read_bytes())
        data = blob["data"]
        if digest(data) != blob["sha256"] or data["topology"] != topology:
            raise ValueError("Prediction integrity failure")
        return data["result"]
    return None


def _limit(topology):
    return min(comb(len(topology["instances"]), 2), MAX_SPACES)


def predict_groups(c, model):
    groups = list(c["departments"])
    inputs = [projection(c), *(local_projection(c, g) for g in groups)]
    rows = [_cached_raw(t, model) for t in inputs]
    missing = [i for i, raw in enumerate(rows) if raw is None]
    if missing:
        requests = [(inputs[i], _limit(inputs[i])) for i in missing]
        outputs = score_batch(requests, model=model, frozen_run=FROZEN_RUN)
        for index, raw in zip(missing, outputs, strict=True):
            rows[index] = raw
    main, *local = [_checked_prediction(c, model, t, raw) for t, raw in zip(inputs, rows, strict=True)]
    return main, {g: row | {"clinic": g} for g, row in zip(groups, local, strict=True)}


def _predict(c, model, topology):
    raw = _cached_raw(topology, model)
    if raw is None:
        raw = score_instances(topology, model=model, budget=_limit(topology), frozen_run=FROZEN_RUN)
    return _checked_prediction(c, model, topology, raw)


def _checked_prediction(c, model, topology, raw):
    budget = _check(raw, model, topology)
    allowed = {r["id"] for r in topology["instances"]}
    if any({p["from_id"], p["to_id"]} - allowed for p in raw["candidates"]):
        raise ValueError("Unknown inference endpoints")
    pairs, blocked = screen(c, raw["candidates"], budget=budget)
    details = {
        k: v
        for k, v in raw.items()
        if k not in {"candidates", "selection", "budget", "cutoff_slots", "cutoff_tied_pairs"}
    }
    return {
        **details,
        "version": f"{model}@{raw['checkpoint_sha256'][:12]}",
        "advisory_only": True,
        "relation": "access",
        "input_sha256": digest(topology),
        "inference_sha256": digest(raw),
        "instances": topology["instances"],
        "budget": budget,
        "selection": "Top N with fractional cutoff ties, no backfill",
        "cutoff": raw["candidates"][budget - 1]["logit"],
        "pairs": pairs,
        "blocked": blocked,
    }


def _overlap(a, b):
    x, y, u, v = a
    i, j, k, m = b
    dx, dy = min(u, k) - max(x, i), min(v, m) - max(y, j)
    return max(dx, dy, 0) if abs(min(dx, dy)) < 1e-6 else 0


def bias(receipt, rows):
    """Fraction of preference mass offering ≥1.54 m shared axis, before door clearance checks."""
    boxes = {row["id"]: row["box"] for row in rows}
    possible = total = 0.0
    for p in receipt["pairs"]:
        if p["a"] not in boxes or p["b"] not in boxes:
            continue
        total += p["weight"]
        if _overlap(boxes[p["a"]], boxes[p["b"]]) >= 1.54 - 1e-6:
            possible += p["weight"]
    return possible / total if total else 0.0


def assess(receipt, plan):
    """Reconcile rankings against the issued doors. Door roles remain explicit."""
    boxes = {r["id"]: r["box"] for r in plan["rooms"]}
    openings = defaultdict(list)
    for d in plan["doors"]:
        if d["kind"] != "window" and d["clear_width"] > 0:
            openings[frozenset(d["spaces"])].append(d)
    outcomes = []
    count, weighted = Counter(), Counter()
    for pair in receipt["pairs"]:
        a, b = pair["a"], pair["b"]
        if a not in boxes or b not in boxes:
            raise ValueError(f"Prediction endpoints missing from issued plan: {a}, {b}")
        length = _overlap(boxes[a], boxes[b])
        doors = openings[frozenset((a, b))]
        status = "direct" if doors else "adjacent_only" if length > 0 else "remote"
        count[status] += 1
        weighted[status] += pair["weight"]
        outcomes.append(
            {
                "a": a,
                "b": b,
                "status": status,
                "shared_m": round(length, 4),
                "door_ids": [d["id"] for d in doors],
                "roles": [d["role"] for d in doors],
            }
        )
    statuses = ("direct", "adjacent_only", "remote")
    return {
        "total": len(outcomes),
        **{k: count[k] for k in statuses},
        "weighted": {k: round(weighted[k], 6) for k in statuses},
        "outcomes": outcomes,
    }


def forces(receipt, c):
    """Translate cross-part candidate mass to relative positional preferences, never new doors."""
    if "input_sha256" in receipt and digest(projection(c)) != receipt["input_sha256"]:
        raise ValueError("Cannot apply stale predictions")
    nodes = roster(c)
    mass = Counter()
    size = Counter(r["part"] for r in nodes.values())
    excluded = exclusions(c, nodes)
    for pair in receipt["pairs"]:
        a, b = pair["a"], pair["b"]
        if frozenset((a, b)) in excluded:
            raise ValueError("Candidate violates a current exclusion")
        i, j = sorted((nodes[a]["part"], nodes[b]["part"]))
        if i != j:
            mass[i, j] += pair["weight"] / (size[i] * size[j]) ** 0.5
    peak = max(mass.values(), default=0)
    return [(i, j, round(w / peak, 6)) for (i, j), w in sorted(mass.items())] if peak else []
