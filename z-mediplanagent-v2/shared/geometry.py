"""Native V2 geometry and verification. Only the summaries may leave local storage."""
import re

from core.contracts import Result
from core.records import require_current

CHECKS = {"room_set", "area_bounds", "site_boundary", "no_overlap", "interfaces", "openings",
          "entrances", "journeys", "column_grid"}
PROFESSIONAL = {"structure_and_spans", "opening_dimensions_and_clearances",
                "turning_and_equipment_access", "professional_code_review", "gross_area_review", "circulation_review",
                "outdoor_use_review"}
ROUTE_CONFLICTS = {"arrival_no_path", "arrival_not_authorized", "journey_avoidance",
                   "waiting_service_missing", "waiting_service_no_path", "waiting_service_mismatch"}
CONFLICTS = {"minimum_exceeds_buildable", "room_budget", "journey_no_door_path", "indirect_no_path",
             "rectangle_contact_conflict", *ROUTE_CONFLICTS,
             "room_without_entry_path", "span_opening_conflict", "attempt_limit", "no_verified_placement",
             "verification_failed", "submillimetre_coordinate", "outdoor_geometry", "wall_capacity", "square_capacity"}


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
    if not work.data["project"].get("layout_site"):
        return Result({"key": "project", "owner": "Lead"}, error="missing_dependency")
    return Result({"site": work.data["project"]["layout_site"], "brief": brief, "topology": topology})


def verify(problem, candidate):
    try:
        from .spatial.verification import verify as native_verify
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


def unresolved_summary(conflict, measurements=None):
    """Project local observations or revalidate the same fields in a transmitted summary."""
    if measurements is None:
        measurements = conflict
    if conflict.get("owner") != "Layout":
        return None
    code = conflict.get("code")
    if code == "square_capacity":
        needed, available = conflict.get("required"), conflict.get("available")
        if (conflict.get("scope") != "orthogonal_short_side" or type(needed) is not int
                or type(available) is not int or not 0 <= available < needed <= 999_999):
            return None
        return dict(owner="Layout", code=code, category="representation",
                    scope="orthogonal_short_side", required=needed, available=available)
    if code == "wall_capacity":
        index = conflict.get("room_index")
        n = conflict.get("interface_count")
        if (conflict.get("scope") != "prototype_openings" or type(index) is not int
                or type(n) is not int or not 0 <= index < 999_999 or not 1 <= n <= 999_999):
            return None
        return dict(owner="Layout", code=code, category="representation",
                    scope="prototype_openings", room_index=index, interface_count=n)
    if code in ("span_opening_conflict", "submillimetre_coordinate", "unsupported_geometry", "outdoor_geometry"):
        return dict(owner="Layout", code=code, category="representation")
    if code not in ("room_budget", "attempt_limit", "no_verified_placement"):
        if conflict.get("category") == "representation" and code not in CONFLICTS:
            return dict(owner="Layout", code="unsupported_geometry", category="representation")
        return None
    result = dict(owner="Layout", code=code, category="search")
    if code == "room_budget" and "attempts" not in measurements:
        return result
    for key in ("attempts", "deepest_placed"):
        value = measurements.get(key)
        if type(value) is not int or not 0 <= value <= 999_999:
            return None
        result[key] = value
    return result if result["deepest_placed"] <= result["attempts"] else None


def repair_summary(conflict):
    # Only independently established input conflicts; never classify search exhaustion.
    code = conflict.get("code")
    owner = {"minimum_exceeds_buildable": "Analyst", "journey_no_door_path": "Topology",
             **dict.fromkeys(ROUTE_CONFLICTS, "Topology"),
             "rectangle_contact_conflict": "Topology",
             "indirect_no_path": "Topology", "room_without_entry_path": "Topology"}.get(code)
    if not owner or conflict.get("owner") != owner:
        return None
    keys = {"journey_no_door_path": ("journey", "actor", "a", "b"),
            "indirect_no_path": ("a", "b")}.get(code, ("rooms",))
    if "rooms" in keys:
        rooms = conflict.get("rooms")
        if not isinstance(rooms, list) or not rooms or not all(isinstance(r, str) for r in rooms):
            return None
        if code == "rectangle_contact_conflict":
            if (conflict.get("scope") != "single_axis_aligned_box" or len(rooms) != 4 or len(set(rooms)) != 4
                    or not all(r.strip() for r in rooms)):
                return None
            keys = ("rooms", "scope")
    elif not all(isinstance(conflict.get(k), str) for k in keys):
        return None
    return dict(owner=owner, code=code, **{k: conflict[k] for k in keys})
