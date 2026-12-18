"""Collapse commissioned service catchments, allocate ancillary bundles and price shared services."""

from collections import Counter
from dataclasses import dataclass

from core.tools import ToolError
from .units import Room

FRONT = {"registration", "pharmacy", "pharmacy_counter"}
BACK = {
    "staff_support",
    "storage",
    "sterile_supply",
    "waste_handling",
    "office",
    "hospital_logistics",
    "building_services",
    "medication_preparation",
    "equipment_room",
}
PUBLIC = {
    "consultation",
    "hall",
    "toilet",
    "treatment",
    "examination",
    "imaging",
    "observation",
    "rehabilitation",
    "pharmacy_counter",
    "registration",
    "triage",
    "patient_preparation",
    "auxiliary_room",
    "nurse_station",
}


@dataclass
class Pod:
    hall: Room
    members: list
    mandatory: bool

    @property
    def area(self):
        return self.hall.area + sum(r.area for r in self.members)


@dataclass
class Districts:
    pods: list
    plaza: list
    back: list
    roles: dict

    @property
    def rooms(self):
        return self.plaza + self.back + [r for pod in self.pods for r in [pod.hall, *pod.members]]


def inventory(project, brief):
    spec = project.get("joint_program", {})
    types = spec.get("room_types", {})
    if any(brief.get(k) for k in ("relationships", "requirements", "open_questions")):
        raise ToolError(
            "unsupported", "Resolve additional requirements with Topology before district search"
        )
    if set(types) != {r["id"] for r in brief["rooms"]}:
        raise ToolError("missing_input", "Match every scheduled ID to a room type")
    if sum(r["count"]["value"] or 0 for r in brief["rooms"]) > 320:
        raise ToolError("unsupported", "Too many scheduled spaces for district search")
    by_node = {}
    for row in brief["rooms"]:
        n = row["count"]["value"]
        area = row["unit_net_m2"]["value"]
        if not n or not area:
            raise ToolError("missing_input", "Quantities and net areas required")
        k = row["id"]
        by_node[k] = [
            Room(f"brief:{k}:{i+1}", k, row["group_id"], types[k], area, k in spec.get("public_rooms", []))
            for i in range(n)
        ]
    return by_node


def entrances(project):
    anchors = project.get("layout_site", {}).get("entrance_anchors", [])
    roles = project["joint_program"].get("entrance_roles")
    if not anchors or any(not a.get("id", "").startswith("topology:") for a in anchors):
        raise ToolError("missing_input", "Identify each approach by topology instance")
    if roles is None and len(anchors) == 1:
        roles = {anchors[0]["id"]: "patient"}
    if (
        not isinstance(roles, dict)
        or set(roles) != {a["id"] for a in anchors}
        or len(anchors) != len(roles)
        or not all(isinstance(v, str) for v in roles.values())
        or Counter(roles.values())
        not in (Counter(patient=1), Counter(patient=1, staff=1), Counter(patient=1, staff=1, logistics=1))
    ):
        raise ToolError("missing_input", "Assign one patient entrance, optionally staff then logistics")
    return {roles[a["id"]]: a for a in anchors}


def divide(project, brief, policy):
    """Unit coverage is non-negotiable. All secondary rows move as whole bundles."""
    by = inventory(project, brief)
    roles = entrances(project)
    units = sorted(project.get("waiting_units", []), key=lambda u: u["hall"])
    halls = {r.id: r for rows in by.values() for r in rows if r.kind == "hall"}
    must = set(project["joint_program"].get("mandatory_halls", []))
    owners = Counter(k for u in units for k in u["serves"])
    expected = Counter(k for k, v in by.items() if v[0].kind == "consultation")
    if (
        not units
        or Counter(u["hall"] for u in units) != Counter(halls.keys())
        or not must <= halls.keys()
        or owners != expected
        or any(not u["serves"] for u in units)
        or len({h.node for h in halls.values()}) != len(halls)
    ):
        raise ToolError(
            "missing_input", "Use one distinct hall row per catchment and assign each clinic once"
        )
    pods = [
        Pod(halls[u["hall"]], [r for k in u["serves"] for r in by[k]], u["hall"] in must) for u in units
    ]
    plaza, back = [], []
    remaining = []
    for rows in by.values():
        r = rows[0]
        if r.kind in {"hall", "consultation"}:
            continue
        if r.public and r.kind in FRONT:
            plaza.extend(rows)
        elif r.kind in BACK and (
            policy == "shared"
            or (policy == "hybrid" and r.kind not in {"office", "storage", "equipment_room"})
        ):
            back.extend(rows)
        else:
            remaining.append(rows)
    # Longest processing time with an affinity cost. Same-type services have diminishing returns.
    sources = [{p.hall.group, *(r.group for r in p.members)} for p in pods]
    for rows in sorted(remaining, key=lambda v: (-sum(r.area for r in v), v[0].node)):
        r = rows[0]

        def disutility(i):
            p = pods[i]
            count = sum(s.kind == r.kind for s in p.members)
            return (p.area + 210 * (r.group not in sources[i]) + 64 * count, i)

        index = min(range(len(pods)), key=disutility)
        pods[index].members.extend(rows)
    return Districts(pods, plaza, back, roles)
