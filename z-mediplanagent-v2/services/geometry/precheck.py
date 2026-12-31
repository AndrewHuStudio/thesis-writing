"""Necessary conditions only. No placement, search budget or design changes."""
from fractions import Fraction

from .circulation import routes
from .face_capacity import contact_shortage
from .geometry import twice_area
from .inputs import Problem


def check_area(problem: Problem):
    """Compare exact areas before converting measurements to square metres."""
    area = Fraction(abs(twice_area(problem.buildable)), 2)
    minimum = sum(room.minimum for room in problem.rooms.values())
    measurements = dict(buildable_area=float(area / 1_000_000), minimum_area=float(minimum / 1_000_000))
    if minimum > area:
        return measurements, dict(code="minimum_exceeds_buildable", owner="Analyst",
                                  rooms=sorted(problem.rooms))
    return measurements, None


def conflicting_contacts(links):
    """Find four boxes that would each need a wall segment with all three others.

    Pairwise contact gives intersecting closed intervals on both axes, so all
    four boxes share a point. Disjoint interiors require a different quadrant
    per box there. Opposite quadrants meet only at that point, not along a wall.
    This proof applies only to the verifier's single axis-aligned box per room.
    """
    later = {}
    for link in links:
        if link["kind"] != "indirect":
            a, b = sorted((link["a"], link["b"]))
            later.setdefault(a, set()).add(b)
    for a in sorted(later):
        for b in sorted(later[a]):
            both = later[a].intersection(later.get(b, ()))
            for c in sorted(both):
                last = both.intersection(later.get(c, ()))
                if last:
                    return [a, b, c, min(last)]
    return None


def check_organization_graph(problem: Problem, *, single_box=True):
    """Compare options and validate a publication against the same necessary conditions."""
    journeys, waiting, conflict = routes(problem, problem.links, problem.entries)
    if conflict:
        return {}, None, dict(owner="Topology", **conflict, scope="declared_doors")
    rooms = conflicting_contacts(problem.links) if single_box else None
    if rooms:
        return {}, None, dict(code="rectangle_contact_conflict", owner="Topology",
                              rooms=rooms, scope="single_axis_aligned_box")
    if single_box and (shortage := contact_shortage(problem)):
        return {}, None, shortage
    return journeys, waiting, None


def organization_conflict(problem: Problem, *, single_box=True):
    _, _, conflict = check_organization_graph(problem, single_box=single_box)
    return conflict


ROUTE_CONFLICTS = {"journey_window_missing", "journey_window_as_door",
                   "arrival_no_path", "arrival_not_authorized", "journey_avoidance",
                   "waiting_service_missing", "waiting_service_no_path", "waiting_service_mismatch"}


def repair_summary(conflict):
    # Only independently established input conflicts; never classify search exhaustion.
    code = conflict.get("code")
    if code == "rectangle_face_capacity":
        fields = ("room", "neighbors", "interface_count", "entrance_count", "column_size_mm",
                  "min_side_mm", "opening_mm", "area_lower_m2", "max_area_m2", "explanation")
        if (conflict.get("owner") != "Topology" or conflict.get("scope") != "single_axis_aligned_box_corner_posts"
                or not all(k in conflict for k in fields)):
            return None
        return {k: conflict[k] for k in ("owner", "code", "scope", *fields)}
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
