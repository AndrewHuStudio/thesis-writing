"""Versioned assumptions and measured evidence for the whole-building commission."""

import json
from collections import Counter, defaultdict
from functools import lru_cache

from core.tools import SHORT_TEXT, ToolError, object_schema
from layout_engine.coordination import brief
from layout_engine.public_space import read_design
from layout_engine.validation import measure

from .group_brief import NAME, POS, program, seq
from .group_design import number
from .medigraph import DATASETS
from .spatial_advice import audit

PROGRAMME = object_schema(
    target=number(8, 1000),
    ceiling=number(10, 1500),
    short=number(3, 25),
    ratio=number(1, 3),
    front=seq(NAME, 1, 10),
    occupants=POS,
    basis=SHORT_TEXT,
)
ARCHITECTURE = object_schema(
    max_aspect=number(1, 4),
    directions={"type": "object", "additionalProperties": {"enum": ["NS", "EW"]}},
    idea=SHORT_TEXT,
)
GATES = ("main", "staff", "waste", "entries", "staff_at", "waste_at")
PUBLIC = {"registration", "triage", "pharmacy_counter", "service", "vertical_core", "toilet", "examination"}


def planning_schema(site, properties):
    fields = PROGRAMME["properties"].copy()
    if site.get("rooms"):
        allowed = [k for k, r in site["rooms"].items() if r["kind"] in PUBLIC]
        if allowed:
            fields["front"] = seq({"enum": allowed}, 1, min(10, len(allowed))) | {
                "uniqueItems": True,
                "description": "Only services that MUST open directly onto the main lobby. Each consumes a full room face. Avoid listing every shared service.",
            }
    fixed = {}
    if site.get("seats"):
        fixed = {"areas": {"const": {}}, "waiting": {"const": site["seats"]}}
    return object_schema(
        **(properties | fixed | {"predict": {"const": True}}), programme=object_schema(**fields)
    )


def targets(before, after):
    changed = [k for k in GATES if before[k] != after[k]]
    if changed:
        raise ToolError(
            "service_target",
            "Keep the assigned services and entrances " + str({k: before[k] for k in changed}),
        )


def catalogue(p, o):
    """Explain simultaneous membership defects together before running the solver."""
    rooms = p["rooms"]
    hubs = [h for g in o["groups"] for h in g["hubs"]]
    seen = Counter(k for h in hubs for k in h["rooms"])
    waits = {k for k, r in rooms.items() if r["kind"] == "hall"}
    names = {h["name"] for h in hubs}
    false = names & (rooms.keys() - waits)
    issue = []
    collisions = rooms.keys() & {c["id"] for c in o["centres"]}
    if collisions:
        issue.append("rename centre IDs only, keep the rooms " + str(sorted(collisions)))
    if false:
        issue.append("rename hubs that shadow rooms " + str(sorted(false)))
    if waits - names:
        issue.append("waiting IDs required as unit.name " + str(sorted(waits - names)))
    if waits & seen.keys():
        issue.append("remove waits from units.rooms " + str(sorted(waits & seen.keys())))
    missing = rooms.keys() - waits - seen.keys()
    if missing:
        issue.append("assign rooms " + str(sorted(missing)))
    wrong = {k for k, n in seen.items() if k not in rooms or n != 1}
    if wrong:
        issue.append("unknown or repeated room IDs " + str(sorted(wrong)))
    needed = set(o["programme"]["front"]) - {k for h in hubs if h["name"] == "FOY" for k in h["rooms"]}
    if needed:
        issue.append("move into name=to=FOY " + str(sorted(needed)))
    if issue:
        raise ToolError("programme_mismatch", " / ".join(issue))


def scope_trials(registered, versions):
    """Expose valid targets only. Stale or failed candidates cannot become a repair source."""
    from copy import deepcopy
    from dataclasses import replace

    from .group_brief import ORG, STUDY
    from .group_design import GENERATE, SELECT

    n, s, stale = versions[STUDY]
    rows = s["trials"] if s and not stale else []
    valid = [i for i, t in enumerate(rows, 1) if not t["errors"]]
    eligible = [i for i in valid if not rows[i - 1].get("proof", {}).get("mismatches")]
    if not eligible:
        registered.pop(SELECT.name, None)
    elif SELECT.name in registered:
        tool = registered[SELECT.name]
        schema = deepcopy(tool.parameters)
        schema["properties"]["candidate"] = {"enum": eligible}
        registered[tool.name] = replace(tool, parameters=schema)
    _, org, invalid = versions[ORG]
    if GENERATE.name not in registered or not org or invalid:
        return
    tool = registered[GENERATE.name]
    schema = deepcopy(tool.parameters)
    controls = schema["properties"]["controls"]
    options = controls["items"]["oneOf"]
    intent = org["intent"]
    nodes = [c["id"] for c in intent["centres"]]
    ordinary = options[0]
    for k, ids in [("axes", nodes), ("bias", nodes + list(intent["attach"]))]:
        field = ordinary["properties"][k]
        field["propertyNames"] = {"enum": ids}
    allowed = []
    for option in options:
        fields = option["properties"]
        if "from_study" in fields:
            choices = [i for i in valid if not rows[i - 1].get("rollback")]
            if not choices:
                continue
            fields["from_study"] = {"const": n}
            fields["candidate"] = {"enum": choices}
        elif bool(org.get("reference")) != ("mode" in fields):
            continue
        allowed.append(option)
    controls["items"] = allowed[0] if len(allowed) == 1 else {"oneOf": allowed}
    registered[tool.name] = replace(tool, parameters=schema)


def scope_organization(registered, versions):
    from copy import deepcopy
    from dataclasses import replace

    from .group_brief import ORG, ORGANIZE, STUDY

    tool = registered[ORGANIZE.name]
    schema = deepcopy(tool.parameters)
    fields = schema["properties"]
    full, patch = fields["intent"]["oneOf"]
    _, prior, _ = versions[ORG]
    version, study, stale = versions[STUDY]
    if prior:
        for k in GATES:
            for row in (full, patch):
                if k in row["properties"]:
                    row["properties"][k] = {"const": prior["intent"][k]}
    if not study or stale or not any(not t["errors"] for t in study["trials"]):
        fields["intent"] = full
    else:
        patch["properties"]["candidate"] = {
            "enum": [i for i, t in enumerate(study["trials"], 1) if not t["errors"]]
        }
        patch["properties"]["from_study"] = {"const": version}
    registered[tool.name] = replace(tool, parameters=schema)


def plan(args, read):
    a = args["programme"]
    p = read(["project"])["project"][1]
    if not p.get("minimum_lobby", 0) <= a["target"] < a["ceiling"] or a["short"] ** 2 > a["ceiling"]:
        raise ToolError(
            "area_budget", "Respect minimum_lobby <= target < ceiling and a feasible clear short side"
        )
    if len(set(a["front"])) != len(a["front"]):
        raise ToolError("repeated", "Use distinct reception IDs")
    brief_ = program(args, read)
    rooms = brief_["problem"]["rooms"]
    for k in a["front"]:
        if k not in rooms or rooms[k]["kind"] not in PUBLIC:
            raise ToolError("front", "Expected real public service room IDs only: " + k)
    brief_["programme"] = a
    return brief_


@lru_cache(maxsize=1)
def precedents():
    """Use only training annotations. Count nodes with a direct link, not edges or proximity."""
    train = set(json.loads((DATASETS / "splits.json").read_bytes())["partitions"]["train"])

    def records(name):
        for line in (DATASETS / name).read_bytes().splitlines():
            r = json.loads(line)
            if r["sample_id"] in train:
                yield r

    labels = {(r["sample_id"], r["space_id"]): r["type"] for r in records("space_semantics.jsonl")}
    totals = defaultdict(Counter)
    for g in records("access_review/direct_access.jsonl"):
        idx = g["sample_id"]
        adj = defaultdict(set)
        for a, b in g["access"]:
            adj[a].add(labels[idx, b])
            adj[b].add(labels[idx, a])
        for k in g["space_ids"]:
            kind = labels[idx, k]
            if kind not in ("consultation", "registration", "pharmacy_counter", "treatment", "entrance"):
                continue
            totals[kind]["n"] += 1
            for category in ("corridor", "hall", "vestibule"):
                totals[kind][category] += int(category in adj[k])
    return {
        "source": "MediGraph train / reviewed access",
        "plans": len(train),
        "linked_nodes_by_type": dict(totals),
        "meaning": "n 为该类节点数。各列统计至少直连一处该类空间的节点，可重叠。不推断面积、距离或硬要求。",
    }


def needs(p):
    rooms = p.get("rooms", {})
    visits = defaultdict(Counter)
    trips = p.get("trips", [])
    for t in trips:
        visits[t["role"]].update(x for x in t["stops"] if x != "@")
    return {
        "area_min_sum": round(sum(r["area"] for r in rooms.values()), 2),
        "public_ids": {k: r["kind"] for k, r in rooms.items() if r["kind"] in PUBLIC},
        "task_counts": dict(Counter(t["role"] for t in trips)),
        "frequent_stops": {k: v.most_common(7) for k, v in visits.items()},
        "consultations": dict(Counter(r["service"] for r in rooms.values() if r["kind"] == "consultation")),
    }


def boundary_alternative(p, o, trials, revision):
    """Return at most one verified local alternative, alongside its original geometry."""
    from .draft import refine_current

    valid = [(i, t) for i, t in enumerate(trials, 1) if not t["errors"] and not t["proof"]["mismatches"]]
    if not valid:
        return
    i, base = min(valid, key=lambda item: item[1]["proof"]["boundary"]["unassigned_m2"])
    if not base["proof"]["boundary"]["voids"]:
        return
    alt = refine_current(p, o, base, {"mode": "coordinate", "from_study": revision, "candidate": i})
    if alt["errors"]:
        base["coordination_attempts"] = alt.get("attempts", [])
        return
    if all(t["metrics"]["plan_id"] != alt["metrics"]["plan_id"] for _, t in valid):
        trials.append(alt | {"coordinated_from": i})


def assessment(p, o, t, prediction):
    if t["errors"]:
        return {"failure": t["errors"][:3], "solver": [x["status"] for x in t["trace"]]}
    o = t.get("approved_intent", o)
    plan = t["plan"]
    check = measure(p, o, plan)
    design = read_design(p, o, plan, check)
    proof = t["proof"]
    m = proof["movement"]
    a = o["programme"]
    reviewed = [row for row in audit(prediction, o, plan) if row["decision"] != "unreviewed"]
    forecast = {
        tuple(sorted((e["from_id"], e["to_id"]))): e["logit"]
        for e in (prediction or {}).get("candidates", [])
    }
    for row in reviewed:
        row["logit"] = round(forecast[tuple(row["pair"])], 4)
    return {
        **design,
        **brief(t),
        "id": check["plan_id"][:12],
        "retained": t.get("retained"),
        "coordinated_from": t.get("coordinated_from"),
        "hall_net_per_assumed_person": round(check["clear"]["$hall"] / a["occupants"], 2),
        "advice": reviewed,
        "gate_misses": proof["mismatches"],
        "split": t["split_comparison"],
        "crossing_pairs": m["waste_patient_pairs"],
        "shared_m": m["shared_unique_m"],
        "waiting_tasks": m["through_wait"],
        "work_doors": proof["links"]["work"],
        "recesses": proof["boundary"]["other_recesses"][:5],
        "voids": [[v["spaces"], v["axis_m2"]] for v in proof["boundary"]["voids"][:4]],
        "actual_gates": plan["entries"],
        "department_direct": t["usage"]["direct_wait"],
        "journeys_m": {role: row["mean"] for role, row in t["usage"]["journeys"].items()},
    }


def evidence(p, o, trials, prediction):
    return [assessment(p, o, t, prediction) for t in trials]


def retain_options(trials, old, revision):
    """Do not let the arrival order of samples erase an earlier, verified tradeoff."""
    seen = {t["metrics"]["plan_id"] for t in trials if not t["errors"]}
    rows = [
        (i, t, v)
        for i, (t, v) in enumerate(zip(old["trials"], old["evaluations"], strict=True), 1)
        if not t["errors"] and not t.get("rollback")
    ]
    if not rows:
        return
    gates = min(v["mismatches"] for _, _, v in rows)
    pool = [r for r in rows if r[2]["mismatches"] == gates]
    for key in ("unassigned_m2", "patient_m", "work_via_wait", "crossing_pairs", "shared_pairs"):
        comparable = [r for r in pool if r[2].get(key) is not None]
        if not comparable:
            continue
        i, t, _ = min(comparable, key=lambda r: (r[2][key], r[2]["unassigned_m2"]))
        plan_id = t["metrics"]["plan_id"]
        if plan_id in seen:
            continue
        trials.append(t | {"retained": t.get("retained") or [revision, i]})
        seen.add(plan_id)


def tradeoffs(evaluations):
    """Independent extrema by measure. Preserve ties and original, one-based candidate numbers."""
    rows = {str(i): v for i, v in enumerate(evaluations, 1) if "failure" not in v}
    if not rows:
        return {}
    result = {}
    for metric in (
        "patient_m",
        "unassigned_m2",
        "work_via_wait",
        "shared_pairs",
        "crossing_pairs",
        "mismatches",
    ):
        measured = {key: v[metric] for key, v in rows.items() if v.get(metric) is not None}
        if measured:
            low = min(measured.values())
            result[metric] = {"minimum": low, "candidates": [i for i, x in measured.items() if x == low]}
    return result


def overview(view, p, b, role, study, org):
    view["spatial"]["training"] = "第三章表3-1的形制特征可以组合。直连统计见 precedents，作为经验参考。"
    view["commission_mode"] = (
        "整体设计。Analyst 定策划，Topology 定形态和接入，Layout 发布可复核试排，Lead 决定返工或 select。"
    )
    if role in ("analyst", "topology"):
        view["programme_evidence"] = needs(b["problem"] if b else p)
        view["precedents"] = precedents()
    if role == "topology" and b:
        view["access_policy"] = view.get("access_policy", "").removeprefix("最多8个业务组，")
        if b.get("prediction"):
            forecast = b["prediction"]
            view["advisory_logits"] = [
                [e["from_id"], e["to_id"], round(e["logit"], 3)] for e in forecast["candidates"]
            ]
            view["prediction_source"] = {
                k: forecast[k] for k in ("model", "epoch", "score_meaning", "checkpoint_sha256")
            }
        rooms = b["problem"]["rooms"]
        view["use_as_unit_name"] = {k: r["service"] for k, r in rooms.items() if r["kind"] == "hall"}
        view["use_as_rooms_only"] = [k for k, r in rooms.items() if r["kind"] != "hall"]
        view["direct_hall_unit"] = {"name": "FOY", "to": "FOY", "required_rooms": b["programme"]["front"]}
    if b:
        view["planning"] = b.get("programme")
    if org:
        view["fixed_gates"] = {k: org["intent"][k] for k in GATES}
    if not study:
        return
    if "evaluations" in study:
        view["lowest_by_metric"] = tradeoffs(study["evaluations"])
        table = {}
        for i, report in enumerate(study["evaluations"], 1):
            table[str(i)] = {
                k: v for k, v in report.items() if k not in ("advice", "waiting_tasks", "recesses")
            }
            if "advice" in report:
                table[str(i)]["eligible_for_selection"] = not report["gate_misses"]
                table[str(i)]["rejected_but_open"] = [
                    r["pair"] for r in report["advice"] if r["decision"] == "reject" and r["realized"]
                ]
                table[str(i)]["adopted_missing"] = [
                    r["pair"] for r in report["advice"] if r["decision"] == "adopt" and not r["realized"]
                ]
        view["verified_trials"] = table
    if role == "layout":
        view.pop("candidates", None)
        view.pop("selection_basis", None)
        from .draft import report

        view["diagnostics"] = report(study, p)[:2]
