"""Isolated counterexamples on real Layout 03–04 snapshots. Does not edit the archive."""

import json
from copy import deepcopy
from pathlib import Path

from tools.layout_design import Snapshot
from tools.layout_geometry.audit import fingerprint
from tools.layout_quality import METHOD, assess

ARCHIVE = Path(__file__).resolve().parents[1] / "../docs/layout/layout03-04"
CASES = ("initial", "change", "feedback")
COMPOUND = "所有普通诊室必须各设至少两扇独立通行门洞。"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def original(phase="feedback"):
    floor = read(ARCHIVE / phase / "floor_layout.json")
    delivery = floor.pop("delivery")
    project = read(ARCHIVE / "site.json")["project"]
    brief = read(ARCHIVE / phase / "design_brief.json")
    topology = read(ARCHIVE / phase / "spatial_topology.json")
    return floor, delivery, project, brief, topology


def service():
    return dict(
        id="west",
        entrance_node_ids=["E_entry"],
        basis_ids=["network_decision"],
        target_node_ids=["R_consult", "R_waiting", "R_store", "R_archive"],
        transit_node_ids=["C_corridor"],
    )


def challenge(phase="feedback", *, suffix="", assignment=False, mapping=True, review=None):
    layout, delivery, project, brief, topology = deepcopy(original(phase))
    row = next(r for r in brief["requirements"] if r["id"] == "REQ_room_list")
    if suffix:
        row["description"] += suffix
        layout["brief_revision"] += 1
        topology["brief_revision"] += 1
    if assignment:
        topology["entrance_assignments"] = [service()]
    if suffix or assignment:
        layout["topology_revision"] += 1
    if review:
        project["reviewed_layout_mappings"] = [review]
        layout["site"]["project_revision"] += 1
        brief["project_revision"] = layout["site"]["project_revision"]
    data = {
        "project": (layout["site"]["project_revision"], project),
        "design_brief": (layout["brief_revision"], brief),
        "spatial_topology": (layout["topology_revision"], topology),
    }
    result = assess(
        Snapshot(lambda keys: {k: data[k] for k in keys}), layout, delivery["criteria"] if mapping else []
    )
    return result, data, layout


def summarize(**kwargs):
    result, data, layout = challenge(**kwargs)
    audit = result["audit"]
    row = next(r for r in audit["professional_text"] if r["source_record"]["id"] == "REQ_room_list")
    counts = [
        sum(s["id"] in (d["from_id"], d["to_id"]) for d in audit["openings"] if d["status"] == "valid")
        for s in audit["spaces"]
        if s["type"] == "consultation"
    ]
    return dict(
        sources={k: v[0] for k, v in data.items()},
        method=METHOD,
        assessment=fingerprint(result),
        eligible=result["summary"]["eligible"],
        blocks=result["summary"]["blocks"],
        geometry=audit["status"],
        status=row["status"],
        doors=counts,
        assignments=audit["entrances"]["assignments"],
    )


def controls():
    # Keep the independent review fixed. A text change must invalidate the approval.
    review = read(ARCHIVE.parent / "layout05/reviews.json")["feedback"]
    return dict(
        control=summarize(review=review),
        P1=summarize(review=review, suffix=COMPOUND),
        no_mapping=summarize(review=review, suffix=COMPOUND, mapping=False),
        P2=summarize(review=review, assignment=True),
    )


if __name__ == "__main__":
    print(json.dumps(controls(), indent=2, ensure_ascii=False))
