"""Translate explicit, sourced numerical criteria into measurable checks."""

from math import isfinite

from core.artifacts import Artifact, validate_value
from core.tools import SHORT_TEXT, ToolError, object_schema
from tools.design_brief import IDENTIFIER, entries
from tools.layout_contract import row_index

from .shapes import AREA_EPS_M2, LENGTH_EPS_M, finding


AREA_METRIC = {"space_min_area_m2": "area_m2", "space_max_area_m2": "area_m2"}
SPACE_METRICS = {**AREA_METRIC, "space_min_span_m": "enclosing_short_m"}
PAIR_METRICS = ("pair_min_shared_wall_m", "pair_max_gap_m")
KINDS = (*SPACE_METRICS, *PAIR_METRICS, "opening_min_width_m", "flow_min_clear_width_m")
RULE = object_schema(
    id=IDENTIFIER, kind={"enum": list(KINDS)}, target_ids=entries(SHORT_TEXT, 1) | {"uniqueItems": True},
    threshold={"type": "number", "exclusiveMinimum": 0},
    source=object_schema(kind={"enum": ["brief_requirement", "topology_constraint", "test_assumption"]},
                         id=IDENTIFIER, reference=SHORT_TEXT),
)
PROFILE = Artifact(entries(RULE))


def professional_sources(brief, topology):
    return {
        "brief_requirement": {row["id"]: row for row in brief["requirements"]},
        "topology_constraint": {row["id"]: row for row in topology["constraints"]},
    }


def load_rules(request, layout, brief, topology):
    validate_value("layout_criteria", PROFILE, request, lambda _: {})
    sources = professional_sources(brief, topology)
    spaces = {row["id"] for row in layout["spaces"]}
    openings = {row["id"] for row in layout["openings"]}
    flows = {row["id"] for row in topology["circulation"]}
    rules = []
    for row in row_index(request, "Criterion").values():
        kind, target_ids, source = row["kind"], row["target_ids"], row["source"]
        targets = openings if kind == "opening_min_width_m" else flows if kind == "flow_min_clear_width_m" else spaces
        if ((kind in PAIR_METRICS and len(target_ids) != 2) or set(target_ids) - targets):
            raise ToolError("invalid_layout_criteria", f"Criterion {row['id']} has invalid targets",
                            affected_entities=target_ids)
        try:
            finite = isfinite(row["threshold"])
        except OverflowError:
            finite = False
        if not finite:
            raise ToolError("invalid_layout_criteria", f"Criterion {row['id']} threshold must be finite")
        official = sources.get(source["kind"], {}).get(source["id"])
        if official is None and source["kind"] != "test_assumption":
            raise ToolError("invalid_layout_criteria", f"Criterion {row['id']} source does not exist")
        priority = official["priority"] if official else "test_assumption"
        rules.append(row | {"source": source | {"priority": priority, "source_record": official}})
    return rules


def numeric(value, limit, includes_minimum, tolerance):
    if value is None:
        status = "not_evaluated"
    elif (value + tolerance >= limit if includes_minimum else value - tolerance <= limit):
        status = "passed"
    else:
        status = "failed"
    return {"status": status, "measured": value, "threshold": limit, "tolerance": tolerance,
            "comparison": "minimum" if includes_minimum else "maximum"}


def flow_width(flow, routes, tracer, measured, minimum):
    checks = []
    for row in routes:
        if row["flow_id"] != flow:
            continue
        result = tracer.trace(row["route"], minimum_width=minimum)
        status = {"realized": "passed", "not_evaluated": "not_evaluated"}.get(result["status"])
        if status is None:
            space = result.get("blocked_space_id")
            blocked_pair = result.get("blocked_pair")
            if blocked_pair:
                result["available_opening_widths_m"] = {door["id"]: door["width_m"]
                                                        for door in tracer.doors[frozenset(blocked_pair)]}
            if space:
                result["enclosing_short_m"] = measured[space]["enclosing_short_m"]
            if blocked_pair or (space and result["enclosing_short_m"] + LENGTH_EPS_M < minimum):
                status = "failed"
            else:
                status = "not_evaluated"
        checks.append({"route": row["route"], "width_status": status} | result)
    statuses = {check["width_status"] for check in checks}
    status = "failed" if "failed" in statuses else "passed" if statuses == {"passed"} else "not_evaluated"
    return {"status": status, "threshold_m": minimum, "checks": checks,
            "method": "opening segment widths and witnessed disk-centre paths within intermediate spaces"}


def evaluate_rules(rules, measured, geometry, openings, tracer, topology, issues):
    report = []
    for row in rules:
        kind, limit, targets = row["kind"], row["threshold"], row["target_ids"]
        if kind in SPACE_METRICS:
            unit = "m2" if kind in AREA_METRIC else "m"
            tolerance = AREA_EPS_M2 if unit == "m2" else LENGTH_EPS_M
            metric = SPACE_METRICS[kind]
            checks = [numeric(measured[key].get(metric), limit, kind != "space_max_area_m2", tolerance) |
                      {"object_ids": [key], "unit": unit, "metric": metric} for key in targets]
        elif kind == "opening_min_width_m":
            checks = [numeric(openings[key]["width_m"] if openings[key]["status"] == "valid" else None,
                              limit, True, LENGTH_EPS_M) | {"object_ids": [key], "unit": "m",
                                                           "metric": "opening_segment_width_m"} for key in targets]
        elif kind in PAIR_METRICS:
            shared = geometry.contacts.get(frozenset(targets))
            value = None
            if set(targets) <= geometry.spaces.keys():
                if kind == "pair_max_gap_m":
                    value = geometry.spaces[targets[0]].distance(geometry.spaces[targets[1]])
                else:
                    value = shared.length if shared is not None else 0.0
            checks = [numeric(value, limit, kind == "pair_min_shared_wall_m", LENGTH_EPS_M) |
                      {"object_ids": targets, "unit": "m"}]
        else:
            checks = [flow_width(key, topology["instance_plan"]["circulation"], tracer, measured, limit) |
                      {"object_ids": [key]} for key in targets]
        report.append(row | {"checks": checks})
        for check in checks:
            if check["status"] != "passed":
                severity = "error" if row["source"]["priority"] in {"hard", "required"} else "warning"
                issues.append(finding("criterion_" + check["status"], [row["id"], *check["object_ids"]],
                                      kind, values=check, severity=severity, source=row["source"]))
    return report


def textual_checks(brief, topology, rules):
    mapped = {}
    for row in rules:
        source = row["source"]
        mapped.setdefault((source["kind"], source["id"]), []).append(row["id"])
    return [{"kind": kind, "source_record": record, "mapped_rule_ids": mapped.get((kind, identifier), []),
             "status": "text_requires_professional_review"}
            for kind, records in professional_sources(brief, topology).items()
            for identifier, record in records.items()]
