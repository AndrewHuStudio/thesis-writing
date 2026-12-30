"""Expose only verified planning facts derived from the current project and authorized rooms."""
from collections import Counter

from shared.commission_review import uncovered_uses
from shared.medigraph import METHODS
from shared.spatial_program import demand_rows, derive, group_interfaces
from .data import encode, require
from .diagnostics import SPATIAL_ISSUES
from .project_view import clean_strings


def checked_comparison(rows):
    """Only counts, review flags and fixed conflict categories can leave a comparison."""
    require(type(rows) is list and len(rows) >= 2, "disclosure_denied")
    counts = {"journey_doors", "waiting_doors", "assigned_entrances", "waiting_pairs"}
    flags = {"outdoor_pending", "circulation_pending"}
    for i, row in enumerate(rows):
        require(type(row) is dict, "disclosure_denied")
        if "same_as" in row:
            first = row["same_as"]
            require(type(first) is int and 0 <= first < i and "same_as" not in rows[first]
                    and encode(row) == encode(rows[first] | {"same_as": first}), "disclosure_denied")
        elif row.get("status") == "necessary_checks_passed":
            require(row.keys() == counts | flags | {"status"}
                    and all(type(row[k]) is int and row[k] >= 0 for k in counts)
                    and all(type(row[k]) is bool for k in flags), "disclosure_denied")
        elif row.get("status") == "rejected":
            require(row.keys() == {"status", "code"} and row["code"] in SPATIAL_ISSUES | {"geometry_input"},
                    "disclosure_denied")
        else:
            require(row == dict(status="unresolved", code="unsupported_geometry"), "disclosure_denied")
    return rows


def program_document(policy, key, data):
    fields = ("project_version", "basis", "rooms", "assumptions")
    expected = {*fields, "audit"}
    if key == "brief":
        expected.update(("journeys", "draft_version"))
    require(data.keys() == expected, "disclosure_denied")
    result = {k: v for k, v in data.items() if k != "audit"}
    policy.arguments("audit_program", {k: result[k] for k in fields})
    ids = {row["evidence_id"] for row in result["basis"].get("decisions", [])}
    if ids:
        from shared.knowledge import read_many
        require(ids.issubset(policy.permissions.evidence) and ids == data["audit"]["evidence"].keys(),
                "disclosure_denied")
        read_many(ids)
    if key == "brief":
        policy.arguments("publish_brief", {k: result[k] for k in ("draft_version", "journeys")})
    require(data["project_version"] == policy.requirements["version"], "disclosure_denied")
    program = derive(policy.requirements, data["basis"], data["rooms"])
    require(encode(data["audit"].get("spatial_program")) == encode(program), "disclosure_denied")
    planning = (policy.role.name == "Analyst" and policy.permissions.project_view
                and "plan_demand" in policy.permissions.tools["Analyst"])
    spatial = policy.requirements.get("spatial", {})
    if planning and program and "demand" in spatial:
        program["demand"] = list(demand_rows(spatial, named=True))
        clean_strings(program["demand"])
    if key == "draft" and planning and spatial.get("function_sources"):
        # A checklist for the next batch only. Actual coverage, counts and access
        # are checked independently before a brief can be published.
        pending = [row for _, row in uncovered_uses(policy.requirements, data, declarations=True)]
        clean_strings(pending)
        result["unlisted_functions"] = pending
        count = Counter((room["department"], room["function"]) for room in data["rooms"])
        result["room_shortfalls"] = [
            dict(scope_index=i, missing=missing) for i, row in enumerate(data["basis"].get("scope", ()))
            if (missing := row["count"] - count[row["department"], row["function"]]) > 0]
    if program is not None:
        if policy.role.name in ("Topology", "Layout"):
            # Derive creates fresh group rows. A singleton's primary data already travels in rooms.
            for dept in program["departments"]:
                for group in dept["groups"]:
                    if group["group"] is not None and len(group["room_indices"]) == 1 and "area_review" not in group:
                        for key in ("positions", "observation_places", "use_area_m2"):
                            del group[key]
        result["spatial_program"] = program
    return result


def organization_document(policy, data, brief):
    independent = data.get("method") == "AI_design"
    fields = ("brief_version", "strategy", "links", "entrances")
    if not independent:
        fields += ("predictions_version", "reviews")
    fields += tuple(k for k in ("journey_routes", "waiting_services") if k in data)
    expected = {*fields, "project_version", "brief_digest", "method"}
    if independent:
        require(data.get("reviews") == [], "disclosure_denied")
        expected.add("reviews")
    else:
        require(data.get("method") in METHODS, "disclosure_denied")
    require(all(type(link["b"]) is str for link in data["links"]), "disclosure_denied")
    interfaces = group_interfaces(brief, data) if brief else []
    if interfaces:
        expected.add("group_interfaces")
        require(encode(data.get("group_interfaces")) == encode(interfaces), "disclosure_denied")
    require(data.keys() == expected and type(data["project_version"]) is int, "disclosure_denied")
    result = {k: data[k] for k in fields}
    policy.arguments("publish_design_organization" if independent else "publish_topology", result)
    if independent:
        result["reviews"] = []
    result.update(project_version=data["project_version"], method=data["method"])
    if interfaces:
        result["group_interfaces"] = interfaces
    return result
