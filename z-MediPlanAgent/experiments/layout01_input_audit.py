"""Audit the Layout handoff using read-only snapshots from the joint acceptance."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.store import Store
from core.workspace import ACCEPTANCE, TEMP, prepare_workspace
from tools.layout_contract import BRIEF_KEY, TOPOLOGY_KEY, prepare_layout_input


JOINT = ACCEPTANCE / "joint-stability-20261210"
CASES = (
    ("ambiguous-recovered", 1, 4, 10, (30, 30), (3, 4, 27, 26), {"brief:entry:1": [15, 0]}),
    ("explicit-retest", 1, 3, 11, (30, 30), (3, 4, 27, 26), {"topology:patient_entry:1": [15, 0]}),
    ("change", 2, 6, 35, (60, 55), (6, 7, 53, 47),
     {"brief:entry:1": [30, 0], "brief:service_entry:1": [60, 39], "brief:staff_entry:1": [0, 33]}),
)


def rectangle(x0, y0, x1, y1):
    return {"exterior": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "holes": []}


def test_site(size, envelope, anchors):
    origin = {"kind": "test_assumption", "reference": "Layout 01 joint acceptance site fixture"}
    return {
        "units": "m", "frame": "Local XY, south edge y=0", "project_revision": None,
        "boundary": {"polygon": rectangle(0, 0, *size), "origin": origin},
        "buildable_areas": [{"polygon": rectangle(*envelope), "origin": origin}],
        "entrance_anchors": [{"id": key, "point": point, "origin": origin} for key, point in anchors.items()],
    }


def audit_case(case, brief_revision, topology_revision, expected_count, size, envelope, anchors):
    site = test_site(size, envelope, anchors)
    request = {"brief_revision": brief_revision, "topology_revision": topology_revision, "site": site}
    original = JOINT / case / "project.sqlite3"
    with TemporaryDirectory(prefix="layout01-", dir=TEMP) as directory:
        path = Path(directory) / "project.sqlite3"
        with closing(sqlite3.connect(original.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(path)) as copy:
                source.backup(copy)
        inputs = prepare_layout_input(Store(path), request)
    brief, topology = inputs[BRIEF_KEY], inputs[TOPOLOGY_KEY]
    count = len(topology["instances"])
    if count != expected_count:
        raise ValueError(f"{case}: expected {expected_count} instances, read {count}")
    plan = topology["instance_plan"]
    return {"case": case, "database": str(original.relative_to(ACCEPTANCE)), "instance_count": count,
            **request, "topology_schema_version": topology["schema_version"],
            "geometry_readiness": topology["geometry_readiness"],
            "brief_site": {key: {"value": row["value"], "status": row["status"]}
                           for key, row in brief["site"].items()},
            "instance_access_count": sum(row["kind"] == "access" for row in plan["relations"]),
            "flow_path_count": len(plan["circulation"]), "via_path_count": len(plan["via"]),
            "entrance_assignment_ids": [row["id"] for row in topology["entrance_assignments"]]}


if __name__ == "__main__":
    prepare_workspace()
    print(json.dumps([audit_case(*case) for case in CASES], indent=2, ensure_ascii=False))
