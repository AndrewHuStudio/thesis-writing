"""Native V2 geometry and verification. Only the summaries may leave local storage."""
import re

from core.contracts import Result
from tools.records import require_current

CHECKS = {"room_set", "area_bounds", "site_boundary", "no_overlap", "interfaces", "openings",
          "entrances", "journeys", "column_grid"}
PROFESSIONAL = {"structure_and_spans", "opening_dimensions_and_clearances",
                "turning_and_equipment_access", "professional_code_review"}
CONFLICTS = {"minimum_exceeds_buildable", "room_budget", "journey_no_door_path", "indirect_no_path",
             "room_without_entry_path", "span_opening_conflict", "attempt_limit", "no_verified_placement",
             "verification_failed", "submillimetre_coordinate"}


def failure(code):
    return Result({"owner": "Layout", "blocked": True}, error=code)


def inputs(work, brief_version, topology_version):
    problem = require_current(work, brief=brief_version, topology=topology_version)
    if problem:
        return problem
    brief = work.data["brief"]
    topology = work.data["topology"]
    problem = require_current(work, project=brief["project_version"], brief=topology["brief_version"])
    if problem:
        return problem
    return Result({"site": work.data["project"]["layout_site"], "brief": brief, "topology": topology})


def solve(problem):
    try:
        from layout_engine import solve as native_solve
    except ImportError:
        return failure("missing_dependency")
    try:
        result = native_solve(**problem)
    except (ValueError, TypeError, KeyError, ArithmeticError, OSError, RuntimeError):
        return failure("solver_failed")
    if (not isinstance(result, dict)
            or result.get("status") not in ("feasible", "infeasible", "invalid", "unknown")
            or not isinstance(result.get("candidates"), list)
            or not isinstance(result.get("conflicts"), list)
            or not isinstance(result.get("measurements"), dict)
            or (result["status"] == "feasible") != bool(result["candidates"])
            or (result["status"] == "feasible") == bool(result["conflicts"])):
        return failure("invalid_solver_result")
    return Result(result)


def verify(problem, candidate):
    try:
        from layout_engine import verify as native_verify
    except ImportError:
        return failure("missing_dependency")
    try:
        receipt = native_verify(**problem, candidate=candidate)
    except (ValueError, TypeError, KeyError, ArithmeticError, OSError, RuntimeError):
        return failure("verification_failed")
    if (not isinstance(receipt, dict) or receipt != candidate.get("receipt")
            or receipt.get("candidate_id") != candidate.get("id")
            or not all(isinstance(receipt.get(key), str) and re.fullmatch("[0-9a-f]{64}", receipt[key])
                       for key in ("input_digest", "geometry_digest", "candidate_id"))):
        return failure("verification_failed")
    checks = receipt.get("checks")
    pending = receipt.get("pending")
    if (not isinstance(checks, dict) or checks.keys() != CHECKS
            or any(value is not True for value in checks.values())
            or not isinstance(pending, list) or any(item not in PROFESSIONAL for item in pending)):
        return failure("unresolved_checks")
    return Result(receipt)


def candidate_summary(receipt):
    return dict(candidate_id=receipt["candidate_id"], checks=dict(receipt["checks"]),
                pending=list(receipt["pending"]))


def conflict_summary(conflict):
    owner = conflict.get("owner")
    code = conflict.get("code")
    return dict(owner=owner if owner in ("Analyst", "Topology", "Layout") else "Layout",
                code=code if code in CONFLICTS else "geometry_input")
