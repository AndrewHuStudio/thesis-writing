"""Local failure categories. Never copy an exception message or a model-supplied field."""
from .data import Denied, require
from .validation import CATEGORIES, SENSITIVE


SPATIAL_ISSUES = {"minimum_exceeds_buildable", "journey_no_door_path", "indirect_no_path",
                  "room_without_entry_path", "rectangle_contact_conflict", "arrival_no_path",
                  "arrival_not_authorized", "journey_avoidance", "waiting_service_missing",
                  "waiting_service_no_path", "waiting_service_mismatch"}
ISSUES = SPATIAL_ISSUES | {
    "unknown_department", "already_specified", "demand_review_required", "function_zone_mismatch",
    "scenario_stops_mismatch",
    "numeric_range", "positive_number", "nonnegative_number", "missing", "nonnegative_integer",
    "missing_or_duplicate_department", "missing_evidence", "share_above_one", "share_mismatch",
    "reciprocal_mismatch", "hourly_shortage", "outside_one_day", "daily_shortage",
    "unassigned_positions", "total_mismatch", "duplicate", "inverted_area", "duplicate_access",
    "unavailable_station", "repeated_station", "invalid_pair", "unauthorized_passage",
    "prediction_review_required", "unknown_or_repeated_candidate", "review_door_disagreement", "entrance_mismatch", "entrance_access",
    "source_function_mismatch", "geometry_input", "unconfirmed_capacity", "observation_mismatch",
    "observation_distribution", "waiting_count_mismatch",
}


ACCESS = {"role_denied", "tool_denied", "parallel_denied", "write_refused", "evidence_denied"}
ARGUMENTS = {"invalid_arguments", "invalid_json", "invalid_number", "duplicate_field", "invalid_candidate",
             "invalid_tool_call", "invalid_delegation", "mixed_terminal", "invalid_calls"}
DISCLOSURE = {"disclosure_denied", "seven_points_required", "closure_required"}
ADMISSION = {"authorization_required", "invalid_authorization", "invalid_permissions", "invalid_scope",
             "wrong_scope", "wrong_service", "wrong_project", "resume_scope_changed", "expired",
             "untrusted_host", "invalid_limit", "task_limit_changed", "missing_credentials"}


class RestrictedArgument(Denied):
    def __init__(self, field, kind):
        super().__init__("disclosure_denied")
        self.location = (field, kind)


def declared_fields(schema, prefix=""):
    """Only paths in the actual request schema, with no row numbers or values."""
    for key, child in schema.get("properties", {}).items():
        field = f"{prefix}.{key}" if prefix else key
        yield field
        yield from declared_fields(child, field)
    if "items" in schema:
        yield prefix + "[]"
        yield from declared_fields(schema["items"], prefix + "[]")


def location(issues):
    first = issues[0]
    return first["path"].partition(".")[0].partition("[")[0], first["kind"]


def before_request(reason):
    if reason in DISCLOSURE:
        return dict(category="disclosure", stage="outbound")
    if reason in ACCESS | ADMISSION:
        return dict(category="authorization", stage="admission")
    return None


def tool_fault(reason, outcome, fields, hint, issues):
    if reason in ACCESS:
        return dict(category="authorization", stage="tool_access")
    if reason in DISCLOSURE:
        if not hint:
            return dict(category="disclosure", stage="tool_execution")
        category = "disclosure"
    elif outcome == "correction":
        diagnostic = dict(category="business", stage="tool_result")
        codes = sorted({row["code"] for row in issues if isinstance(row, dict)
                        and type(row.get("code")) is str and row["code"] in ISSUES})
        if codes:
            diagnostic["issues"] = codes
        return diagnostic
    elif reason in ARGUMENTS:
        category = "arguments"
    else:
        return None
    diagnostic = dict(category=category, stage="tool_arguments")
    if hint is not None:
        require(type(hint) is tuple and len(hint) == 2 and all(type(x) is str for x in hint),
                "invalid_diagnostic")
        field, kind = hint
        require((field == "$" or field in fields) and not SENSITIVE.search(field)
                and kind in {*CATEGORIES.values(), "invalid", "restricted", "blank"}, "invalid_diagnostic")
        diagnostic.update(field=field, kind=kind)
    return diagnostic
