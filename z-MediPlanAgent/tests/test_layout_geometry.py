"""Independently exercise Layout geometry with measured, authored coordinates."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

import pytest
from shapely import LineString, Polygon

from core.tools import ToolError
from test_layout_contract import (ENTRY, EXAM, WAIT, candidate, commit, polygon, project, publish_topology,
                                  request_data)
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF
from tools.layout_contract import FLOOR_LAYOUT, LAYOUT_KEY, TOPOLOGY_KEY
from tools.layout_geometry import audit_layout, render_svg
from tools.layout_geometry.routes import clear_path


EXIT = "topology:work_entry:1"
ROOT = Path(__file__).resolve().parents[1]


def opening(identifier, start, end, a, b):
    return {"id": identifier, "from_id": start, "to_id": end, "segment": [a, b]}


def find(rows, **fields):
    return next(row for row in rows if all(row[key] == value for key, value in fields.items()))


def issue(report, code):
    return find(report["issues"], code=code)


def flow_rule(threshold, **source):
    return {"id": "clearance", "kind": "flow_min_clear_width_m", "target_ids": ["patients"], "threshold": threshold,
            "source": {"kind": "test_assumption", "id": "test_width", "reference": "Controlled clearance test"} | source}


@pytest.fixture
def layout(candidate):
    candidate["spaces"][2]["polygon"] = polygon(1, 7, 4, 4.5)
    candidate["openings"].append(opening("to_exam", WAIT, EXAM, [2, 7], [3, 7]))
    return candidate


def two_entrances(store, layout):
    topology = store.read([TOPOLOGY_KEY])[TOPOLOGY_KEY][1]
    entrance = find(topology["nodes"], id="hallway")
    plan = deepcopy(topology["instance_plan"])
    plan["relations"].append({"from_id": EXIT, "to_id": EXAM, "kind": "access"})
    plan["circulation"].append({"flow_id": "staff_round", "route": [EXIT, EXAM, WAIT, ENTRY]})
    patch = {"nodes": [entrance | {"id": "work_entry", "name": "员工入口"}],
             "relations": [{"id": "work_access", "from_id": "work_entry", "to_id": "exam", "kind": "access",
                            "via_ids": [], "basis_ids": ["decision"]}],
             "circulation": [{"id": "staff_round", "kind": "staff", "route": ["work_entry", "exam", "wait", "hallway"],
                              "description": "Test staff path", "basis_ids": ["decision"]}],
             "entrance_assignments": [
                 {"id": "public", "entrance_node_ids": ["hallway"], "target_node_ids": ["wait"],
                  "transit_node_ids": [], "basis_ids": ["decision"]},
                 {"id": "work", "entrance_node_ids": ["work_entry"], "target_node_ids": ["exam"],
                  "transit_node_ids": [], "basis_ids": ["decision"]},
             ],
             "instance_plan": plan}
    publish_topology(store, patch, expected=1)
    layout["topology_revision"] = 2
    origin = layout["site"]["entrance_anchors"][0]["origin"]
    layout["site"]["entrance_anchors"].append({"id": EXIT, "point": [3, 20], "origin": origin})
    layout["spaces"].append({"id": EXIT, "room_id": None, "polygon": polygon(1, 11.5, 4, 3.5)})
    layout["openings"] += [opening("work_exterior", EXIT, None, [2, 15], [3, 15]),
                           opening("work_internal", EXAM, EXIT, [2, 11.5], [3, 11.5])]


def hole(layout):
    layout["spaces"][1]["polygon"]["holes"] = [[[2, 5], [3, 5], [3, 6], [2, 6]]]


def test_reference_geometry_area_access_and_numeric_rule(project, layout):
    report = audit_layout(project, layout, criteria=[flow_rule(0.8)])
    assert report["status"] == "passed"
    assert report["issues"] == []
    exam = find(report["spaces"], id=EXAM)
    assert (exam["area_m2"], exam["enclosing_short_m"], exam["enclosing_long_m"]) == (18, 4, 4.5)
    assert exam["area_deviation_m2"] == 0
    assert report["site"]["occupied_union_m2"] == 42
    assert report["site"]["buildable_area_m2"] == 504
    assert len(report["access"]) == 2
    assert find(report["openings"], id="entry")["approach"]["points_m"] == [[3.0, 0.0], [2.5, 1.0]]
    assert report["circulation"][0]["opening_ids"] == ["to_wait", "to_exam"]
    assert report["circulation"][0]["length_m"] == pytest.approx(3 + (2.5 ** 0.5) + (5.3125 ** 0.5))
    assert report["via"][0]["status"] == "realized"
    clearance = report["criteria"][0]["checks"][0]
    assert clearance["status"] == "passed"
    assert clearance["checks"][0]["parts"][0]["disk_clearance_m"] == pytest.approx(0.8)
    assert report["layout"]["revision"] is None


def test_holed_room_path_detours_and_svg_uses_evenodd(project, layout):
    hole(layout)
    report = audit_layout(project, layout)
    assert report["status"] == "passed"
    wait = find(report["spaces"], id=WAIT)
    assert wait["area_m2"] == 11
    part = find(report["circulation"][0]["parts"], space_id=WAIT)
    line = LineString(part["points_m"])
    lobe = layout["spaces"][1]["polygon"]
    assert Polygon(lobe["exterior"], lobe["holes"]).covers(line)
    assert part["length_m"] > 3
    svg = render_svg(layout, report, flow_ids=["patients"])
    xml = ElementTree.fromstring(svg)
    ns = {"svg": "http://www.w3.org/2000/svg"}
    path = xml.find(f".//svg:path[@data-space-id='{WAIT}']", ns)
    assert path.attrib["fill-rule"] == "evenodd" and path.attrib["d"].count(" Z") == 2
    assert len(xml.findall(".//svg:polyline[@data-flow-id='patients']", ns)) == 3


def test_diagonal_floor_retains_dimensions_and_passage(project, layout):
    def transform(point):
        return [point[0] - point[1], point[0] + point[1]]

    for row in [layout["site"]["boundary"], *layout["site"]["buildable_areas"], *layout["spaces"]]:
        row["polygon"]["exterior"] = [transform(xy) for xy in row["polygon"]["exterior"]]
    for row in layout["site"]["entrance_anchors"]:
        row["point"] = transform(row["point"])
    for row in layout["openings"]:
        row["segment"] = [transform(xy) for xy in row["segment"]]
    report = audit_layout(project, layout)
    assert report["status"] == "passed"
    exam = find(report["spaces"], id=EXAM)
    assert exam["area_m2"] == pytest.approx(36)
    assert exam["enclosing_short_m"] == pytest.approx(4 * 2 ** 0.5)
    assert find(report["openings"], id="to_exam")["width_m"] == pytest.approx(2 ** 0.5)


def test_clearance_witness_bends_with_corridor():
    corridor = Polygon([(0, 0), (8, 0), (8, 6), (5, 6), (5, 3), (0, 3)])
    points = clear_path(corridor, [[0, 0.75], [0, 2.25]], [[5.75, 6], [7.25, 6]], 0.8)
    assert points is not None and len(points) > 4
    route = LineString(points)
    assert corridor.covers(route)
    assert corridor.boundary.distance(route) == pytest.approx(0.4, abs=1e-6)


@pytest.mark.parametrize("fault,code", [
    ("overlap", "space_overlap"),
    ("outside", "space_outside_buildable"),
    ("selfcross", "invalid_polygon"),
    ("degenerate", "invalid_polygon"),
    ("buildable_hole", "space_outside_buildable"),
    ("buildable_outside", "buildable_outside_site"),
    ("invalid_envelope", "invalid_polygon"),
    ("no_door", "required_access_missing"),
    ("door_off_wall", "opening_off_shared_boundary"),
    ("point_contact", "opening_off_shared_boundary"),
    ("tiny_gap", "opening_off_shared_boundary"),
    ("duplicate_door", "openings_overlap"),
    ("no_exterior", "exterior_entrance_missing"),
    ("blocked_anchor", "exterior_approach_blocked"),
    ("unapproved", "unapproved_opening"),
])
def test_geometry_faults_exclude_unsupported_connections(project, layout, fault, code):
    room = find(layout["spaces"], id=EXAM)
    if fault == "overlap":
        room["polygon"] = polygon(1, 6, 4, 4.5)
    elif fault == "outside":
        room["polygon"] = polygon(1, 7, 30, 4.5)
    elif fault == "selfcross":
        room["polygon"] = {"exterior": [[1, 7], [5, 11], [1, 11], [5, 7]], "holes": []}
    elif fault == "degenerate":
        room["polygon"] = {"exterior": [[1, 7], [3, 7], [5, 7]], "holes": []}
    elif fault == "buildable_hole":
        layout["site"]["buildable_areas"][0]["polygon"]["holes"] = [[[2, 8], [3, 8], [3, 9], [2, 9]]]
    elif fault == "buildable_outside":
        layout["site"]["buildable_areas"][0]["polygon"] = polygon(-1, 1, 30, 18)
    elif fault == "invalid_envelope":
        layout["site"]["buildable_areas"][0]["polygon"] = {"exterior": [[0, 0], [1, 0], [2, 0]], "holes": []}
    elif fault == "no_door":
        layout["openings"].pop()
    elif fault == "door_off_wall":
        layout["openings"][-1]["segment"] = [[2, 7.01], [3, 7.01]]
    elif fault == "point_contact":
        room["polygon"] = polygon(5, 7, 4, 4.5)
    elif fault == "tiny_gap":
        room["polygon"] = polygon(1, 7.00000001, 4, 4.5)
    elif fault == "duplicate_door":
        layout["openings"].append(layout["openings"][-1] | {"id": "door_copy"})
    elif fault == "no_exterior":
        layout["openings"].pop(0)
    elif fault == "blocked_anchor":
        layout["site"]["entrance_anchors"][0]["point"] = [3, 2]
    elif fault == "unapproved":
        layout["openings"].append(opening("unapproved", ENTRY, EXAM, [2, 4], [3, 4]))
    report = audit_layout(project, layout)
    assert report["status"] == "failed"
    found = issue(report, code)
    assert found["severity"] == "error" and found["object_ids"] and found["criterion"]
    if fault in {"no_door", "tiny_gap", "point_contact", "door_off_wall", "duplicate_door"}:
        access = find(report["access"], from_id=WAIT, to_id=EXAM)
        assert access["opening_ids"] == []
        assert report["circulation"][0]["status"] == "unrealized"
        if fault == "no_door":
            assert access["shared_wall_m"] == 4
    if fault in {"no_exterior", "blocked_anchor"}:
        assert report["circulation"][0]["missing_exterior_endpoint_ids"] == [ENTRY]
    if fault == "overlap":
        assert found["measurements"]["overlap_area_m2"] == 4
        assert found["geometry"]["type"] == "Polygon"
    if fault == "buildable_hole":
        assert found["measurements"]["outside_area_m2"] == 1
    if fault == "selfcross":
        assert "Self-intersection" in found["measurements"]["reason"]


def test_disconnected_exterior_courtyard_does_not_supply_an_entrance(project, layout):
    entry = layout["spaces"][0]
    entry["polygon"] = polygon(1, 1, 4, 3)
    entry["polygon"]["holes"] = [[[2, 2], [3, 2], [3, 3], [2, 3]]]
    layout["openings"][0]["segment"] = [[2.1, 2], [2.9, 2]]
    report = audit_layout(project, layout)
    assert issue(report, "exterior_approach_blocked")["object_ids"] == ["entry", ENTRY]
    assert report["entrances"]["valid_exterior_entrance_ids"] == []


def test_wrong_designated_entrance_cannot_use_global_reachability(project, layout):
    two_entrances(project, layout)
    initial = audit_layout(project, layout)
    assert initial["status"] == "passed"
    assert initial["entrances"]["valid_exterior_entrance_ids"] == [ENTRY, EXIT]
    interaction, = initial["flow_interactions"]
    assert interaction["kinds"] == ["patient", "staff"]
    assert interaction["shared_path_m"] == pytest.approx(3 + 2.5 ** 0.5)
    assert interaction["has_contact"] and interaction["geometry"]
    layout["openings"] = [row for row in layout["openings"] if row["id"] != "work_exterior"]
    report = audit_layout(project, layout)
    assert report["entrances"]["missing_ids"] == []
    assert issue(report, "designated_entrance_unreachable")["object_ids"] == ["work", EXAM]


def test_explicitly_separated_pair_with_opening_is_rejected(project, layout):
    topology = project.read([TOPOLOGY_KEY])[TOPOLOGY_KEY][1]
    topology["instance_plan"]["relations"].append({"from_id": ENTRY, "to_id": EXAM, "kind": "separate"})
    publish_topology(project, {"instance_plan": topology["instance_plan"]}, expected=1)
    layout["topology_revision"] = 2
    layout["openings"].append(opening("forbidden", ENTRY, EXAM, [2, 4], [3, 4]))
    report = audit_layout(project, layout)
    assert issue(report, "forbidden_opening")["object_ids"] == ["forbidden", ENTRY, EXAM]


def test_width_failure_uses_formal_source_and_geometry(project, layout):
    brief = project.read([BRIEF_KEY])[BRIEF_KEY][1]
    brief["requirements"].append({"id": "wait_clear", "kind": "other", "entity_ids": ["wait"],
                                  "priority": "required", "status": "user_confirmed", "basis": "Test commission",
                                  "description": "Test only: provide a 1.2 m disk passage through waiting."})
    commit(project, BRIEF_KEY, DESIGN_BRIEF, brief, expected=1)
    plan = project.read([TOPOLOGY_KEY])[TOPOLOGY_KEY][1]["instance_plan"]
    publish_topology(project, {"instance_plan": plan}, expected=1, brief_revision=2)
    layout["brief_revision"], layout["topology_revision"] = 2, 2
    layout["spaces"][1]["polygon"] = polygon(1, 4, 4, 0.75)
    layout["spaces"][2]["polygon"] = polygon(1, 4.75, 4, 4.5)
    layout["openings"][1]["segment"] = [[1.5, 4], [3.5, 4]]
    layout["openings"][2]["segment"] = [[1.5, 4.75], [3.5, 4.75]]
    criterion = flow_rule(1.2, kind="brief_requirement", id="wait_clear", reference="Test commission")
    report = audit_layout(project, layout, criteria=[criterion])
    assert report["status"] == "failed"
    assert report["circulation"][0]["status"] == "realized"
    failure = issue(report, "criterion_failed")
    assert failure["source"]["source_record"]["id"] == "wait_clear"
    assert failure["measurements"]["checks"][0]["blocked_space_id"] == WAIT
    assert find(report["spaces"], id=WAIT)["enclosing_short_m"] == pytest.approx(0.75)


def test_alternative_door_supports_flow_when_first_door_is_too_narrow(project, layout):
    layout["openings"][1]["segment"] = [[1.2, 4], [1.6, 4]]
    layout["openings"].append(opening("to_wait_wide", ENTRY, WAIT, [2, 4], [3, 4]))
    report = audit_layout(project, layout, criteria=[flow_rule(0.8)])
    clear = report["criteria"][0]["checks"][0]["checks"][0]
    assert clear["width_status"] == "passed"
    assert clear["opening_ids"] == ["to_wait_wide", "to_exam"]


def test_saved_revision_and_wrong_report_identity(project, layout):
    commit(project, LAYOUT_KEY, FLOOR_LAYOUT, layout)
    report = audit_layout(project, revision=1)
    assert report["layout"]["revision"] == 1
    different = deepcopy(layout)
    different["spaces"][2]["polygon"] = polygon(1, 7, 4, 5.5)
    with pytest.raises(ToolError, match="different geometry"):
        render_svg(different, report)
    publish_topology(project, {"summary": "Updated topology"}, expected=1)
    with pytest.raises(ToolError, match="current floor_layout"):
        audit_layout(project, revision=1)


def test_bad_numeric_rule_needs_an_existing_source(project, layout):
    with pytest.raises(ToolError, match="source does not exist"):
        audit_layout(project, layout, criteria=[flow_rule(1.4, kind="topology_constraint")])


@pytest.mark.parametrize("kind,targets,limit,value,status", [
    ("space_min_area_m2", [EXAM], 17, 18, "passed"),
    ("space_max_area_m2", [EXAM], 17, 18, "failed"),
    ("space_min_span_m", [EXAM], 4.1, 4, "failed"),
    ("opening_min_width_m", ["to_exam"], 1.1, 1, "failed"),
    ("pair_min_shared_wall_m", [WAIT, EXAM], 3.5, 4, "passed"),
    ("pair_max_gap_m", [ENTRY, EXAM], 2.5, 3, "failed"),
])
def test_numeric_rule_units_and_thresholds(project, layout, kind, targets, limit, value, status):
    rule = {"id": "metric", "kind": kind, "target_ids": targets, "threshold": limit,
            "source": {"kind": "test_assumption", "id": "test", "reference": "Controlled geometry"}}
    report = audit_layout(project, layout, criteria=[rule])
    measured = report["criteria"][0]["checks"][0]
    assert measured["status"] == status and measured["measured"] == value
    assert measured["unit"] == ("m2" if "area" in kind else "m")
    if status == "failed":
        assert issue(report, "criterion_failed")["severity"] == "warning"


def test_cli_artifacts_for_pass_and_failure(project, layout, tmp_path):
    two_entrances(project, layout)
    hole(layout)
    path = tmp_path / "candidate.json"
    audit_cmd = [sys.executable, "-m", "tools.layout_geometry", "--db", str(project.path),
                 "--candidate", str(path), "--flow", "patients"]
    original = project.path.read_bytes()
    for expected, name in ((0, "checked"), (1, "missing_opening")):
        if expected:
            layout["openings"] = [row for row in layout["openings"] if row["id"] != "to_exam"]
            path = tmp_path / "candidate-missing-opening.json"
            audit_cmd[audit_cmd.index("--candidate") + 1] = str(path)
        path.write_text(json.dumps(layout, ensure_ascii=False), encoding="utf-8")
        output = tmp_path / name
        result = subprocess.run([*audit_cmd, "--output-dir", str(output)], cwd=ROOT, capture_output=True, check=False)
        assert result.returncode == expected, result.stderr
        saved = json.loads((output / "audit.json").read_text(encoding="utf-8"))
        assert saved["status"] == ("failed" if expected else "passed")
        svg = ElementTree.parse(output / "plan.svg")
        assert bool(svg.findall(".//*[@data-issue='required_access_missing']")) == bool(expected)
    assert project.path.read_bytes() == original
    bad = subprocess.run([*audit_cmd, "--flow", "absent", "--output-dir", str(tmp_path / "invalid-output")],
                         cwd=ROOT, capture_output=True, check=False)
    assert bad.returncode == 2 and json.loads(bad.stderr)["error"] == "layout_render_unknown_flow"
