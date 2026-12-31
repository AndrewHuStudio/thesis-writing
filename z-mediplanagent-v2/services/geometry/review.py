"""Independent Lead review of the current project, with no solver or model dependency."""
from .door_spans import measure
from .verification import replay


def review(site, brief, topology, candidate):
    """Recompute all checks from source inputs and report only derived observations."""
    try:
        problem, receipt, values = replay(
            site=site, brief=brief, topology=topology, candidate=candidate
        )
        geometry = candidate["geometry"]
        spans = []
        if "representation" not in geometry:
            spans = measure(problem, geometry, values["journey_paths"])
    except (ValueError, TypeError, KeyError, ArithmeticError, IndexError, AttributeError):
        return dict(ok=False, error="candidate_invalid_or_stale")
    return dict(
        ok=True, candidate_id=receipt["candidate_id"], checks=receipt["checks"],
        pending=receipt["pending"], rooms=len(geometry["rooms"]),
        room_areas=values["room_areas"], floor_area=values["floor_area"],
        openings=len(geometry["openings"]), entrances=len(geometry["entrances"]),
        journey_spans=spans,
        window_stops={jid: trip["windows"] for jid, trip in problem.journeys.items() if trip.get("windows")},
    )


def inspect_project(state):
    """Re-run both physical geometry and explicit access requirements for the current revision."""
    from services.decisions import apply_review
    from .access import check_access
    from .service_access import assess
    report = review(state["site"], state["brief"], state["topology"], state["candidate"])
    if report["ok"]:
        if state["brief"].get("site_items"):
            report["pending"] = [*report["pending"], "site_items_not_drawn"]
        access = check_access(state["candidate"], state.get("access_rules", []))
        service = assess(state, state["topology"], geometry=state["candidate"]["geometry"])
        if any(row["code"] == "shared_supply_waste" for row in service["warnings"]):
            report["pending"] = [*report["pending"], "shared_supply_waste"]
        report.update(access=access, service_access=service, ok=access["ok"] and not service["errors"])
    apply_review(state, report)
    return report
