"""Rebuild drawable openings for an isolated diagnostic without publishing a plan."""
from dataclasses import replace

from services.geometry.fabric import build, metres, opening_lengths
from services.geometry.geometry import common
from services.geometry.inputs import require
from services.geometry.verification import rectangles


def trial_geometry(problem, trial):
    require(trial["input_digest"] == problem.revision, "trial_revision")
    boxes = {rid: tuple(values) for rid, values in trial["bounds_mm"].items()}
    require(boxes and boxes.keys() <= problem.rooms.keys(), "trial_rooms")
    require(all(len(box) == 4 and all(type(v) is int for v in box)
                for box in boxes.values()), "trial_mm")
    measured = dict(rooms=[dict(id=key, bounds=metres(box)) for key, box in boxes.items()])
    subset = replace(problem, rooms={rid: problem.rooms[rid] for rid in boxes})
    rectangles(subset, measured, lambda name, ok: require(ok, name))

    # First try the unmodified graph. When faces are absent, draw only real slots.
    # The comparison sheet always uses the original graph, never this drawing subset.
    geometry, error = build(problem, boxes)
    missing = []
    if error in ("interfaces", "openings"):
        lengths = opening_lengths(problem)
        available = []
        for link in problem.links:
            a, b = link["a"], link["b"]
            if a not in boxes or b not in boxes or link["kind"] == "indirect":
                continue
            face = common(boxes[a], boxes[b])
            if face and face[3] - face[2] >= lengths.get(frozenset((a, b)), 1):
                available.append(link)
            else:
                missing.append(f"{a}–{b}")
        geometry, error = build(replace(problem, links=available), boxes)
    if error:
        raise ValueError("trial_" + error)
    return geometry, missing
