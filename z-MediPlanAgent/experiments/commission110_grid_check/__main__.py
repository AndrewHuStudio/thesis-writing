"""From z-MediPlanAgent run python -B -m experiments.commission110_grid_check.
Read-only necessary conditions. No graph, floor candidate or approval is produced.
"""
from collections import defaultdict
from hashlib import sha256
from itertools import pairwise
import json
from math import ceil, floor, isqrt

from shapely import Point
from experiments.commission110_offline.index import inputs
from layout_engine.floor_policy import lattice_floor
from layout_engine.openings import axis
from layout_engine.site import approach_face, domain, redline
from tools.commission_flows import PASSAGE


def verify(file, project, c):
    handoff = json.loads(file.with_name("handoff.json").read_bytes())
    if (handoff["file"] != file.name or handoff["sha256"] != sha256(file.read_bytes()).hexdigest()
            or handoff["contract_sha256"] != c["source_contract_sha256"]
            or project["layout_site"] != c["site"]):
        raise ValueError("Commission or contract mismatch")
    if handoff["topology"] is not None:
        raise ValueError("This preflight covers only unorganized inputs")
    if {e["id"]: e for e in c["site"]["entrance_anchors"]} != c["entrances"]:
        raise ValueError("Entrance mismatch")
    return handoff["sha256"]


def rectangle(r):
    # compile_floor uses the lower end of the band. Axis offsets follow lattice_floor.
    short = ceil(r["mindim"] * 10 - 1e-7)
    lo = max(short**2, ceil(r["min_area"] * 100 - 1e-7))
    hi = floor(r["max_area"] * 100 + 1e-7)
    choices = []
    for w in range(short, isqrt(hi) + 1):
        h = max(w, (lo + w - 1) // w)
        if w * h <= hi:
            choices.append(((w + 2) * (h + 2), w, h))
    if not choices:
        return None
    area, w, h = min(choices)
    return dict(axis_m2=area / 100, min_area_witness_net_sides_m=[w / 10, h / 10],
                min_short_axis_m=min(v[1] + 2 for v in choices) / 10,
                min_long_axis_m=min(v[2] + 2 for v in choices) / 10)


def span_probe(region, pitch, samples):
    # Sensitivity only. The parcel envelope is not a proposed building outline.
    spans = []
    for i in (0, 1):
        ticks = axis(region.bounds[i::2], pitch)
        spans.append(dict(count=len(ticks)-1, mean_m=round((ticks[-1]-ticks[0])/(len(ticks)-1), 4)))
    # joint.refine permits 75%-125% of each original mean before discrete rounding.
    # post_grid.posts checks projected spacing and true Euclidean distance.
    for row in spans:
        row["joint_nominal_range_m"] = [round(row["mean_m"] * k, 3) for k in (.75, 1.25)]
    return dict(pitch_m=pitch, envelope_xy=spans, post_grid_min_projection_m=4.2,
                post_grid_max_distance_m=pitch+.6,
                exceeds_square_pitch=[k for k, x in samples.items()
                                      if x and x["min_long_axis_m"] > pitch])


def permissions(c):
    obligations = c["destination_obligations"]
    denied = defaultdict(list)
    for trip in c["journeys"]:
        for k in set(trip["stops"]) - {"@"}:
            if trip["gate"] not in obligations[k]["anchor_ids"].get(trip["role"], []):
                denied[k, trip["role"], trip["gate"]].append(trip["id"])
    return dict(
        owner="Analyst + Topology",
        source="journeys vs compile_project.destination_obligations; commission_flows.bind_passages",
        denied=[dict(room=k, role=r, gate=g, trips=ids, allowed=obligations[k]["roles"])
                for (k, r, g), ids in sorted(denied.items())],
        role_inventory={k: [row["name"], row["service"], obligations[k]["roles"]]
                        for k, row in c["rooms"].items()},
        window_targets=[k for k, ob in obligations.items() if ob["patient_service_window"]],
        passage_modes=PASSAGE["properties"]["mode"]["enum"],
        controlled_demands={role: sum(e["controlled"] and e["role"] == role
                                       for e in c["flow_requirements"])
                            for role in sorted({e["role"] for e in c["flow_requirements"]})},
        check_against=c["source"]["blocking_conditions"])


def preflight():
    file, project, c = inputs()
    digest = verify(file, project, c)
    region = domain(project)
    parcel = redline(project)
    rooms = c["rooms"]
    samples = {k: rectangle(r) for k, r in rooms.items()}
    limits = c["circulation"]["limits"]
    primary = dict(area=limits["primary"]["minimum"],
                   short=max(limits["primary"]["clear"], limits["patient"]["clear"]))
    lower = sum(lattice_floor(dict(short=r["mindim"], area=r["min_area"]))
                for r in rooms.values()) / 100
    total = round(lower + lattice_floor(primary) / 100, 2)
    return dict(
        status="necessary conditions only; no organization, doors, posts, routes or detours",
        sha256=digest, contract=c["source_contract_sha256"],
        buildable_m2=region.area, bounds_m=region.bounds,
        anchors={k: dict(role=e["role"], face="WSEN"[approach_face(project, k)],
                         on_redline=parcel.boundary.covers(Point(e["point"])))
                 for k, e in c["entrances"].items()},
        groups={g: dict(count=len(ids), net_min_m2=sum(rooms[k]["min_area"] for k in ids))
                for g, ids in c["groups"].items()},
        net_min_m2=sum(r["min_area"] for r in rooms.values()),
        target_m2=sum(r["area"] for r in rooms.values()),
        room_axis_lower_m2=lower, with_primary_axis_lower_m2=total,
        capacity_exceeded=total > region.area, traffic_limits=limits,
        layout_invalid_rectangles=[k for k, x in samples.items() if not x],
        local_rectangles=samples, access=permissions(c),
        span_basis='openings.axis on buildable envelope only; grid_partition.joint.refine vs post_grid.posts. Square pitch is optional. Side minima are independent.',
        sensitivity_only=[span_probe(region, pitch, samples) for pitch in (6, 7.8, 9)])


if __name__ == "__main__":
    print(json.dumps(preflight(), ensure_ascii=True, indent=2))
