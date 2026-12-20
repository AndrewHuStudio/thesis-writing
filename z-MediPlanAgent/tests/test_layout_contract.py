"""Exercise Layout 01 contracts against the existing publication and read paths."""

from copy import deepcopy
from functools import partial
from unittest.mock import patch

import pytest

from agents.layout import LAYOUT
from core.artifacts import read_artifact, validate_value
from core.runtime import Runtime
from core.store import StaleState, Store
from core.tools import ToolError
from mediplan import mediplan
from test_requirements import confirmed, example_brief
from test_spatial_topology import example_topology
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF
from tools.layout_contract import FLOOR_LAYOUT, LAYOUT_KEY, PROJECT_KEY, prepare_layout_input
from tools.layout18.formal import FORMAL_FLOOR, ORG, REPORT, STUDY
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.spatial_topology import SPATIAL_TOPOLOGY, TOPOLOGY_KEY


ENTRY, WAIT, EXAM = "topology:hallway:1", "brief:wait:1", "brief:exam:1"


def polygon(x, y, width, depth):
    return {"exterior": [[x, y], [x + width, y], [x + width, y + depth], [x, y + depth]], "holes": []}


def site():
    origin = {"kind": "test_assumption", "reference": "Layout contract fixture"}
    return {"units": "m", "frame": "Local XY", "project_revision": None,
            "boundary": {"polygon": polygon(0, 0, 30, 20), "origin": origin},
            "buildable_areas": [{"polygon": polygon(1, 1, 28, 18), "origin": origin}],
            "entrance_anchors": [{"id": ENTRY, "point": [3, 0], "origin": origin}]}


def commit(store, key, contract, value, expected=0, operation=None):
    return store.commit(operation or f"{key}:{expected}", key=key, expected_revision=expected, value=value,
                        validate=partial(validate_value, key, contract), dependencies=contract.dependencies)


def publish_topology(store, fields, expected=0, brief_revision=1):
    request = {"expected_revision": expected, "brief_revision": brief_revision, "patch": fields}
    return store.publish(f"topology:{expected}", key=TOPOLOGY_KEY, expected_revision=expected, request=request,
                         produce=partial(PUBLISH_TOPOLOGY.run, request),
                         validate=partial(validate_value, TOPOLOGY_KEY, SPATIAL_TOPOLOGY),
                         dependencies=SPATIAL_TOPOLOGY.dependencies)


@pytest.fixture
def project(tmp_path):
    store = Store(tmp_path / "project.sqlite3")
    brief = example_brief()
    for room in brief["rooms"]:
        room["count"] = confirmed(1, "Contract fixture")
    brief["relationships"][0].update(relation="direct_access", status="user_confirmed")
    commit(store, BRIEF_KEY, DESIGN_BRIEF, brief)
    topology = example_topology()
    for node in topology["nodes"]:
        node["quantity"] = 1
    topology["nodes"][2]["semantics"]["type"] = "entrance"
    topology["basis"] = [row for row in topology["basis"] if row["id"] != "brief-condition"]
    topology["constraints"] = []
    topology["instance_plan"] = {
        "relations": [{"from_id": a, "to_id": b, "kind": "access"} for a, b in ((ENTRY, WAIT), (WAIT, EXAM))],
        "circulation": [{"flow_id": "patients", "route": [ENTRY, WAIT, EXAM]}],
        "via": [{"relation_id": "r3", "route": [ENTRY, WAIT, EXAM]}],
        "blocking_questions": [],
    }
    publish_topology(store, topology)
    return store


@pytest.fixture
def request_data():
    return {"brief_revision": 1, "topology_revision": 1, "site": site()}


@pytest.fixture
def candidate(request_data):
    return request_data | {"schema_version": 1, "geometry_review": "unverified",
                           "spaces": [
                               {"id": ENTRY, "room_id": None, "polygon": polygon(1, 1, 4, 3)},
                               {"id": WAIT, "room_id": "wait", "polygon": polygon(1, 4, 4, 3)},
                               {"id": EXAM, "room_id": "exam", "polygon": polygon(1, 7, 4, 4)},
                           ],
                           "openings": [
                               {"id": "entry", "from_id": ENTRY, "to_id": None, "segment": [[2, 1], [3, 1]]},
                               {"id": "to_wait", "from_id": ENTRY, "to_id": WAIT, "segment": [[2, 4], [3, 4]]},
                           ]}


def test_prepares_current_v4_with_full_instance_handoff(project, request_data):
    inputs = prepare_layout_input(project, request_data)
    topology = inputs[TOPOLOGY_KEY]
    assert topology["entrance_assignments"] == []
    assert topology["instance_plan"]["circulation"][0]["route"] == [ENTRY, WAIT, EXAM]
    assert topology["instance_plan"]["via"][0]["route"] == [ENTRY, WAIT, EXAM]
    assert {row["id"]: row["room_id"] for row in topology["instances"]} == {ENTRY: None, WAIT: "wait", EXAM: "exam"}
    assert inputs[BRIEF_KEY]["rooms"][0]["unit_net_m2"]["value"] == 18


def test_preflight_rejects_blocked_and_legacy_topology(project, request_data, tmp_path):
    publish_topology(project, {"instance_plan": None}, expected=1)
    with pytest.raises(ToolError, match="missing_instance_plan") as blocked:
        prepare_layout_input(project, request_data | {"topology_revision": 2})
    assert blocked.value.code == "layout_topology_blocked"

    old = Store(tmp_path / "legacy.sqlite3")
    historical = project.read_revision(TOPOLOGY_KEY, 1)[0]
    old.seed({BRIEF_KEY: project.read([BRIEF_KEY])[BRIEF_KEY][1],
              TOPOLOGY_KEY: historical | {"schema_version": 3}})
    with pytest.raises(ToolError) as legacy:
        prepare_layout_input(old, request_data)
    assert legacy.value.code == "unsupported_layout_topology"


def test_readiness_flag_alone_cannot_claim_handoff(project, request_data, tmp_path):
    old = Store(tmp_path / "unvalidated.sqlite3")
    sources = {key: value for key, (_, value) in project.read([BRIEF_KEY, TOPOLOGY_KEY]).items()}
    sources[TOPOLOGY_KEY]["instance_plan"] = None
    old.seed(sources)
    with pytest.raises(ToolError) as forged:
        prepare_layout_input(old, request_data)
    assert forged.value.code == "invalid_topology"


def test_site_requires_actual_entrance_and_tracks_project_record(project, candidate):
    guessed = deepcopy(candidate["site"])
    guessed["entrance_anchors"][0]["id"] = WAIT
    with pytest.raises(ToolError) as wrong_entrance:
        prepare_layout_input(project, {"brief_revision": 1, "topology_revision": 1, "site": guessed})
    assert wrong_entrance.value.code == "layout_entrance_mismatch"
    assert set(wrong_entrance.value.affected_entities) == {WAIT, ENTRY}

    project.seed({PROJECT_KEY: {"record": "Fixture boundary"}})
    candidate["site"]["boundary"]["origin"]["kind"] = "project_record"
    with pytest.raises(ToolError, match="require a project revision"):
        commit(project, LAYOUT_KEY, FLOOR_LAYOUT, candidate)
    candidate["site"]["project_revision"] = 1
    commit(project, LAYOUT_KEY, FLOOR_LAYOUT, candidate)
    project.commit("site_revised", key=PROJECT_KEY, expected_revision=1, value={"record": "New boundary"})
    assert project.describe([LAYOUT_KEY])[LAYOUT_KEY][2]
    assert {"key": PROJECT_KEY, "revision": 1} in project.read_revision(LAYOUT_KEY, 1)[2]


@pytest.mark.parametrize("fault,code", [
    ("missing_space", "layout_space_mismatch"),
    ("duplicate_space", "duplicate_layout_id"),
    ("incorrect_room", "layout_room_mismatch"),
    ("extra_door", "layout_opening_mismatch"),
    ("claim_passed", "invalid_artifact"),
])
def test_invalid_candidate_fails_without_creating_revision(project, candidate, fault, code):
    if fault == "missing_space":
        candidate["spaces"].pop()
    elif fault == "duplicate_space":
        candidate["spaces"].append(candidate["spaces"][0])
    elif fault == "incorrect_room":
        candidate["spaces"][0]["room_id"] = "exam"
    elif fault == "extra_door":
        candidate["openings"][1]["to_id"] = EXAM
    elif fault == "claim_passed":
        candidate["geometry_review"] = "passed"
    with pytest.raises(ToolError) as error:
        commit(project, LAYOUT_KEY, FLOOR_LAYOUT, candidate)
    assert error.value.code == code
    assert project.read([LAYOUT_KEY])[LAYOUT_KEY] == (0, None)


def test_nonfinite_coordinates_fail_before_storage(project, candidate, request_data):
    request_data["site"]["entrance_anchors"][0]["point"][0] = float("inf")
    with pytest.raises(ToolError) as malformed_input:
        prepare_layout_input(project, request_data)
    assert malformed_input.value.code == "invalid_layout_coordinates"

    candidate = deepcopy(candidate)
    candidate["site"] = site()
    candidate["spaces"][0]["polygon"]["exterior"][0][0] = float("nan")
    with pytest.raises(ToolError) as malformed_output:
        validate_value(LAYOUT_KEY, FLOOR_LAYOUT, candidate, project.read)
    assert malformed_output.value.code == "invalid_layout_coordinates"
    with pytest.raises(ValueError, match="not JSON compliant"):
        commit(project, LAYOUT_KEY, FLOOR_LAYOUT, candidate)
    assert project.read([LAYOUT_KEY])[LAYOUT_KEY] == (0, None)


def test_store_revises_history_and_rejects_stale_sources(project, candidate, request_data):
    first = commit(project, LAYOUT_KEY, FLOOR_LAYOUT, candidate)
    assert commit(project, LAYOUT_KEY, FLOOR_LAYOUT, candidate) == first
    retained = deepcopy(candidate)
    changed = deepcopy(candidate)
    changed["spaces"][2]["polygon"] = polygon(1, 7, 5, 4)
    assert commit(project, LAYOUT_KEY, FLOOR_LAYOUT, changed, expected=1)["revision"] == 2
    with pytest.raises(StaleState):
        commit(project, LAYOUT_KEY, FLOOR_LAYOUT, changed, expected=1, operation="concurrent_layout")

    publish_topology(project, {"summary": "Revised topology"}, expected=1)
    assert project.describe([LAYOUT_KEY])[LAYOUT_KEY][2]
    with pytest.raises(ToolError, match="current spatial_topology revision 2"):
        commit(project, LAYOUT_KEY, FLOOR_LAYOUT, changed, expected=2)
    fresh = changed | {"topology_revision": 2}
    assert commit(project, LAYOUT_KEY, FLOOR_LAYOUT, fresh, expected=2)["revision"] == 3
    brief = project.read([BRIEF_KEY])[BRIEF_KEY][1] | {"summary": "Revised brief"}
    commit(project, BRIEF_KEY, DESIGN_BRIEF, brief, expected=1)
    assert all(row[2] for row in project.describe([LAYOUT_KEY, TOPOLOGY_KEY]).values())
    with pytest.raises(ToolError, match="Revalidate the current spatial_topology"):
        prepare_layout_input(project, request_data | {"brief_revision": 2, "topology_revision": 2})
    with pytest.raises(ToolError, match="sources"):
        read_artifact(project.read, LAYOUT_KEY, 3, describe=project.describe)
    archived = read_artifact(project.read, LAYOUT_KEY, 1, path=["spaces"], historical=True,
                             read_revision=project.read_revision)
    assert archived["historical"] and archived["stale"]
    assert [item["value"] for item in archived["items"]] == retained["spaces"]
    assert archived["dependencies"] == [{"key": BRIEF_KEY, "revision": 1}, {"key": TOPOLOGY_KEY, "revision": 1}]


def test_application_delegates_layout_with_controlled_publications(project):
    with patch("mediplan.Runtime", wraps=Runtime) as assembly:
        graph = mediplan(None, project)
    configuration = assembly.call_args
    assert configuration.kwargs["artifacts"][LAYOUT_KEY] is FORMAL_FLOOR
    assert FORMAL_FLOOR.schema["oneOf"][0] is FLOOR_LAYOUT.schema
    assert FORMAL_FLOOR.schema["oneOf"][1]["properties"]["schema_version"] == {"const": 2}
    assert "layout" in configuration.kwargs["completion_standards"]
    assert "specialist_layout" in graph.get_graph().nodes
    runtime = Runtime(*configuration.args, **configuration.kwargs)
    registry = runtime.registry(LAYOUT, allow_delegation=False)
    assert set(registry["read_artifact"].parameters["properties"]["key"]["enum"]) == {
        BRIEF_KEY, TOPOLOGY_KEY, LAYOUT_KEY, PROJECT_KEY, "layout_study", "design_issues", "measured_layout_study", "layout_options",
        ORG, STUDY, REPORT,
    }
    assert "write_state" not in registry
    assert {tool.publishes for tool in registry.values() if tool.publishes} == {LAYOUT_KEY, "layout_study", "design_issues",
                                                                            "measured_layout_study", "layout_options", STUDY}
    assert registry["reconsider_ground_floor"].publishes == STUDY
    assert registry["select_ground_floor"].publishes == LAYOUT_KEY
    assert "review_floor_layout" not in registry and "organize_ground_floor" not in registry
    from agents.topology import TOPOLOGY

    topo_tools = runtime.registry(TOPOLOGY, allow_delegation=False)
    assert "adopt_layout_option" in topo_tools and "adopt_layout_option" not in registry
    for tool in ("explore_layout_options", "realize_layout_option"):
        assert tool in registry and tool not in topo_tools
