"""Advisory, instance-level direct access scores for the Layout12 research brief."""

import json
from hashlib import sha256
from math import isfinite

from tools.layout10.partition import instances
from tools.topology_gcn import FROZEN_RUN, MAX_SPACES, MODELS, score_instances
from tools.topology_semantics import FIELDS, TAXONOMY_VERSION, read_taxonomy

from .priors import SPLITS_SHA

# Input comes from a typed outpatient schedule. The five columns do not encode names,
# departments, drawing geometry, door permissions or project-specific constraints.
CATEGORIES = {
    ("shared_public_service", "Z01"): {"registration", "service"},
    ("outpatient", "Z01"): {"hall", "triage"},
    ("outpatient", "Z02"): {"consultation", "nurse_station"},
    ("shared_medical_technical", "Z03"): {"imaging", "laboratory"},
    ("outpatient", "Z03"): {"examination"},
    ("outpatient", "Z04"): {"treatment", "observation", "rehabilitation"},
    ("shared_medical_technical", "Z05"): {"pharmacy", "pharmacy_counter", "medication_preparation"},
    ("outpatient", "Z10"): {"operating_room"},
    ("outpatient", "Z11"): {"office", "staff_support"},
    ("outpatient", "Z12"): {"storage", "sterile_supply", "waste_handling"},
    ("shared_public_service", "Z14"): {"vertical_core"},
}
ASSIGNMENT = {kind: pair for pair, kinds in CATEGORIES.items() for kind in kinds}
LEVELS = {"hall": "open_space", "triage": "semi_open_space", "service": "semi_open_space",
          "nurse_station": "semi_open_space", "vertical_core": "core_block"}


def semantics(row, fields):
    kind = row["kind"]
    scope, zone = ASSIGNMENT.get(kind, ("unknown", "unknown"))
    if kind not in fields["type"]:
        kind = "unknown"
    if kind == "unknown":
        result = dict.fromkeys(FIELDS, "unknown")
    else:
        result = {"type": kind, "known": "confirmed", "scope": scope, "functional_zone": zone,
                      "level": LEVELS.get(kind, "room")}
    # Explicit professional judgements override defaults. Do not silently accept misspelled codes.
    result.update(row.get("semantics", {}))
    for key, value in result.items():
        if key not in fields or (value != "unknown" and value not in fields[key]):
            raise ValueError(f"Invalid semantic field {key}={value}")
    if result["type"] == "unknown" and result["known"] == "confirmed":
        raise ValueError("Unknown use cannot be confirmed")
    return result


def projection(case):
    fields = read_taxonomy({})["fields"]
    rows = case["schedule"]
    expanded = instances(rows)
    if not 2 <= len(expanded) <= MAX_SPACES:
        raise ValueError(f"Prediction requires 2–{MAX_SPACES} instances")
    nodes = []
    for row in rows:
        values = semantics(row, fields)
        for _ in range(row["count"]):
            nodes.append({"id": expanded[len(nodes)]["id"], "semantics": values})
    return {"instances": nodes, "taxonomy_version": TAXONOMY_VERSION}


def exclusions(case, ids):
    result = {}

    def register(a, b, reason):
        if a == b or a not in ids or b not in ids:
            raise ValueError(f"Invalid exclusion endpoints {a}, {b}")
        result[frozenset((a, b))] = reason

    for request in case["project"].get("layout_interfaces", []):
        if request["kind"] in {"service", "no_direct_access"}:
            register(request["from_id"], request["to_id"], request["kind"])
    for a, b in case.get("separate", []):
        register(a, b, "separate")
    return result


def predict(case, model="GCN"):
    """Return the frozen model's ranking after screening, without editing the commission."""
    if model not in MODELS:
        raise ValueError(f"Unknown frozen model {model}")
    topology = projection(case)
    ids = {node["id"]: node["semantics"] for node in topology["instances"]}
    blocked = exclusions(case, ids)
    unresolved = {k: [key for key, v in fields.items() if v == "unknown"] for k, fields in ids.items()}
    raw = score_instances(topology, model=model, frozen_run=FROZEN_RUN)
    if (raw["model"] != model or raw["split_sha256"] != SPLITS_SHA
            or raw["taxonomy_version"] != TAXONOMY_VERSION):
        raise ValueError("Unexpected frozen model, taxonomy or partition")
    accepted, withheld = [], []
    for row in raw["candidates"]:
        a, b = row["from_id"], row["to_id"]
        if (row["relation"] != "access" or not isfinite(row["logit"])
                or a == b or a not in ids or b not in ids):
            raise ValueError("Invalid direct-access prediction")
        pair = {"a": a, "b": b, "score": row["logit"]}
        reason = blocked.get(frozenset((a, b)))
        if not reason and any(ids[k]["known"] != "confirmed" for k in (a, b)):
            reason = "unknown_use"
        if reason:
            withheld.append(pair | {"reason": reason})
        else:
            accepted.append(pair)
    return {
        **raw, "version": f"{model}@{raw['checkpoint_sha256'][:12]}",
        "input_sha256": sha256(json.dumps(topology, sort_keys=True).encode()).hexdigest(),
        "instances": topology["instances"], "unresolved": {k: v for k, v in unresolved.items() if v},
        "pairs": accepted, "blocked": withheld, "advisory_only": True,
    }
