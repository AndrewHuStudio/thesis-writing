"""Clinic unit search. All coordinates in metres. Hosts are conceptual nodes, never guessed door points."""

from dataclasses import dataclass
from functools import lru_cache
import json
from math import sqrt
from pathlib import Path
from statistics import median

from core.tools import ToolError
from shapely import box
from tools.layout_network.banks import balance_components
from tools.layout_network.program import Unsupported

PRIOR = json.loads(Path(__file__).with_name("priors.json").read_text(encoding="utf8"))


@dataclass(frozen=True)
class Room:
    id: str
    node: str
    group: str
    kind: str
    area: float
    public: bool


@dataclass
class Unit:
    key: str
    mode: str
    depth: float
    width: float
    length: float
    rects: dict
    links: list
    risk: float
    direct: int


def programme(project, brief):
    if any(brief.get(k) for k in ("relationships", "requirements", "open_questions")):
        raise ToolError(
            "unsupported", "Resolve additional brief conditions with Topology before this search"
        )
    spec = project.get("joint_program", {})
    types = spec.get("room_types", {})
    entries = project.get("layout_site", {}).get("entrance_anchors", [])
    if len(entries) != 1 or not entries[0].get("id", "").startswith("topology:"):
        raise ToolError("unsupported", "Joint search needs one identified approach")
    if set(types) != {r["id"] for r in brief["rooms"]}:
        raise ToolError("missing_input", "Supply joint_program.room_types for every brief row")
    rooms = []
    for row in sorted(brief["rooms"], key=lambda r: r["id"]):
        k = row["id"]
        n = row["count"]["value"]
        area = row["unit_net_m2"]["value"]
        if not n or not area or n + len(rooms) > 58:
            raise ToolError("unsupported", "Need known quantities and areas within the formal search limit")
        for i in range(n):
            rooms.append(
                Room(
                    f"brief:{k}:{i+1}",
                    k,
                    row["group_id"],
                    types[k],
                    area,
                    k in spec.get("public_rooms", []),
                )
            )
    groups = {}
    for u in project.get("waiting_units", []):
        hall = next((r for r in rooms if r.id == u["hall"] and r.kind == "hall"), None)
        if not hall or hall.group in groups:
            raise ToolError("unsupported", "Need one programmed hall in each clinical group")
        members = [r for r in rooms if r.group == hall.group and r != hall]
        if not any(r.kind == "consultation" for r in members) or {
            r.node for r in members if r.kind == "consultation"
        } != set(u["serves"]):
            raise ToolError("missing_input", "Service group must coincide with the specified consultations")
        groups[hall.group] = (hall, members)
    if len(groups) not in (2, 3) or set(groups) != {r.group for r in rooms}:
        raise ToolError("unsupported", "Current joint search supports two or three service groups")
    mandatory = set(spec.get("mandatory_halls", []))
    if not mandatory <= {h.id for h, _ in groups.values()}:
        raise ToolError("missing_input", "Unknown mandatory hall")
    return entries[0], rooms, dict(sorted(groups.items()))


@lru_cache(maxsize=256)
def partition(rows):
    weights = [round(r.area * 1000) for r in rows]
    sides = balance_components(list(rows), weights, [(sum(weights), 1)] * 2, [])
    return tuple(tuple(x) for x in sides)


def front_priority(r):
    return (
        (
            0
            if r.public
            else (
                1
                if r.kind in ("nurse_station", "toilet")
                else 2 if r.kind == "consultation" else 3 if r.kind in ("treatment", "examination") else 4
            )
        ),
        r.node,
        r.id,
    )


def build_unit(hall, leaves, mode, depth, aisle, data):
    local = "branch_" + hall.group
    w = round(2 * depth + aisle, 3)
    shapes = {}
    links = []
    offset = 0
    risk = 0
    n = 0
    if mode == "mixed":
        groups = {r.node for r in leaves if r.kind == "consultation"}
        eligible = []
        for node in sorted(groups):
            subset = [r for r in leaves if r.node == node]
            target = hall.area / (depth + aisle)
            if abs(sum(r.area for r in subset) / depth - target) < 0.002:
                eligible.append((abs(len(subset) - data["per_hall"]), node, subset))
        if not eligible:
            raise Unsupported("No whole consultation row fits a shared hall face")
        selected = min(eligible)[2]
        n = len(selected)
        leaves = [r for r in leaves if r not in selected]
        for r in selected:
            end = round(offset + r.area / depth, 3)
            shapes[r.id] = box(w - depth, offset, w, end)
            links.append((r.node, hall.node))
            offset = end
        shapes[hall.id] = box(0, 0, w - depth, offset)
    elif mode == "gate":
        offset = round(hall.area / w, 4)
        shapes[hall.id] = box(0, 0, w, offset)
    else:
        leaves = [hall, *leaves]
    links.extend([(local, hall.node), ("main", hall.node)])
    if mode == "bypass":
        links.append(("main", local))
    lanes = partition(tuple(sorted(leaves, key=lambda r: (-r.area, r.id))))
    ends = []
    for j, bank in enumerate(lanes):
        cur = offset
        left, right = (0, depth) if j == 0 else (w - depth, w)

        def priority(r):
            if r == hall:
                return (-1,)
            if r.kind == "consultation":
                return (-0.5, r.node, r.id)
            return front_priority(r)

        for r in sorted(bank, key=priority):
            length = round(r.area / depth, 3)
            if length < 1.75 or (r.kind == "consultation" and (length < 3.35 or depth < 4.2)):
                raise Unsupported("Insufficient door frontage at " + r.id)
            end = round(cur + length, 3)
            shapes[r.id] = box(left, cur, right, end)
            if r != hall:
                links.append((r.node, local))
            if r.kind == "consultation":
                risk += abs(depth / length - data["clinic_aspect"])
            cur = end
        ends.append(cur)
    end = max(ends)
    shapes[local] = box(depth, offset, round(depth + aisle, 3), end)
    return Unit(hall.group, mode, depth, w, end, shapes, links, risk + abs(ends[0] - ends[1]), n)


def variations(hall, rows, mandatory, log, data):
    target = round(
        sqrt(median([r.area for r in rows if r.kind == "consultation"]) * data["clinic_aspect"]), 1
    )
    from .cross import transverse

    for mode in ["gate", "mixed", "cross"] if mandatory else ["gate", "mixed", "bypass", "cross"]:
        for depth in sorted({target, 4.5, 5.0}):
            aisle = 2.4
            if mode == "mixed":
                # Jointly solve the depth of the hall and frontage of a complete clinical sub-group.
                by_key = {
                    r.node: sum(x.area for x in rows if x.node == r.node)
                    for r in rows
                    if r.kind == "consultation"
                }
                choices = [round(depth * (hall.area / v - 1), 3) for v in by_key.values()]
                valid = [x for x in choices if 2.1 <= x <= 3.8]
                if not valid:
                    log.append(dict(group=hall.group, mode=mode, depth=depth, reason="no matching width"))
                    continue
                aisle = min(valid, key=lambda x: abs(x - 2.6))
            try:
                if mode == "cross":
                    yield transverse(hall, rows, depth, aisle, data)
                    continue
                yield build_unit(hall, rows, mode, depth, aisle, data)
            except Unsupported as exc:
                log.append(dict(group=hall.group, mode=mode, depth=depth, reason=str(exc)))
