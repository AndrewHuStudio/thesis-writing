"""Acceptance only. Never rank plans by the result of an indoor walk."""

from itertools import pairwise
import networkx as nx
from .accessibility import connections
from .journeys import journeys


def inspect_access(project, plan, errors):
    # Every room must be accessible without crossing a different functional room.
    halls = {k for k, kind in plan["kinds"].items() if kind != "room"}
    staff = connections(plan, "staff")
    if "$hall" not in staff or "$hall" not in halls:
        errors.append("missing hall connection")
    else:
        reached = nx.node_connected_component(staff.subgraph(halls), "$hall")
        for room in project["rooms"]:
            if room not in staff or not reached.intersection(staff[room]):
                errors.append("disconnected room " + room)
    if "emergency" not in {e["id"] for e in project["layout_site"]["entrance_anchors"]}:
        return {"transfer": {"status": "not_applicable"}}
    # L frozen task T18. Split off the return to the entrance. No invented limits.
    if not any(d["kind"] == "entry" and d.get("anchor") == "emergency" for d in plan["doors"]):
        errors.append("missing emergency gate")
        return {"transfer": {"status": "blocked"}}
    task = next((t for t in project.get("trips", []) if t["id"] == "T18"), None)
    if (
        not task
        or task["gate"] != "emergency"
        or task["stops"] != ["@", "N01", "N03", "P01", "N03", "R02", "@"]
    ):
        errors.append("unconfirmed critical transfer endpoints")
        return {"transfer": {"status": "missing_input"}}
    legs = [
        dict(id=a + "-" + b, role="staff", gate="emergency", stops=[a, b])
        for a, b in pairwise(task["stops"][:-1])
    ]
    paths, blocked = journeys(project | dict(trips=legs), {}, plan)
    errors.extend(blocked)
    if len(paths) != len(legs):
        errors.append("incomplete critical transfer")
    return {
        "transfer": dict(
            status="blocked" if blocked or len(paths) != len(legs) else "connected",
            source="T18",
            role="staff",
            unverified=["bed_clearance", "turning", "equipment"],
            segments=[
                dict(
                    id=t["id"],
                    cells=t["cells"],
                    minimum_opening=min(plan["doors"][i]["width"] for i in t["doors"]),
                )
                for t in paths
            ],
        )
    }
