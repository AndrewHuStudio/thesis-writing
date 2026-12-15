"""Exercise compact handoff, study, gate and current-version verification."""

from functools import partial

import pytest
from core.artifacts import validate_value
from core.store import Store
from test_layout_contract import commit, site
from test_requirements import confirmed, example_brief
from core.completion import CompletionContext
from core.tools import ToolError
from agents.layout_completion import DELIVERY
from tools.layout_contract import FLOOR_LAYOUT
from tools.layout_tools import GENERATE, PUBLISH, REPAIR, STUDY, inspect, verify_current
from tools.design_brief import DESIGN_BRIEF
from tools.spatial_topology import SPATIAL_TOPOLOGY
from tools.topology_access_network import PUBLISH_NETWORK


def publish(store, tool, schema, args):
    return store.publish(
        tool.name + str(args["expected_revision"]),
        key=tool.publishes,
        expected_revision=args["expected_revision"],
        request=args,
        produce=partial(tool.run, args),
        validate=partial(validate_value, tool.publishes, schema),
        dependencies=schema.dependencies,
    )


@pytest.fixture
def network(tmp_path):
    store = Store(tmp_path / "design.sqlite3")
    brief = example_brief()
    brief["site"]["site_m2"] = confirmed(600, "test")
    brief["rooms"][0]["count"] = confirmed(3, "test")
    brief["rooms"][1].update(count=confirmed(1, "test"), unit_net_m2=confirmed(27, "test"))
    project_site = site()
    project_site["entrance_anchors"][0].update(point=[0, 10], id="topology:entry:1")
    for row in [
        project_site["boundary"],
        *project_site["entrance_anchors"],
        *project_site["buildable_areas"],
    ]:
        row["origin"]["kind"] = "project_record"
    store.seed({"project": {"layout_site": project_site, "minimum_waiting_seats": 2}})
    commit(store, "design_brief", DESIGN_BRIEF, brief)
    args = dict(
        expected_revision=0,
        brief_revision=1,
        decision="Direct access from spine",
        rooms=[{"id": "exam", "type": "consultation"}, {"id": "wait", "type": "hall"}],
        extras=[
            {"id": "entry", "name": "Entry", "type": "entrance"},
            {"id": "axis", "name": "Axis", "type": "corridor"},
        ],
        access=[["entry", "axis"], ["axis", "exam"], ["axis", "wait"]],
        patient_routes=[["entry", "axis", "exam"]],
    )
    publish(store, PUBLISH_NETWORK, SPATIAL_TOPOLOGY, args)
    return store


def test_current_network_uses_formal_counts_and_explicit_decisions(network):
    value = network.read(["spatial_topology"])["spatial_topology"][1]
    assert value["geometry_readiness"]["status"] == "ready"
    plan = value["instance_plan"]
    assert len(plan["circulation"]) == 3
    assert len(plan["relations"]) == 5
    assert {r["route"][-1] for r in plan["circulation"]} == {f"brief:exam:{i}" for i in (1, 2, 3)}


INPUT = dict(
    expected_revision=0,
    brief_revision=1,
    topology_revision=1,
    project_revision=1,
    strategy="spine",
    decision="single spine",
)


def test_local_repair_publish_and_invalidate(network):
    first = publish(network, GENERATE, STUDY, INPUT)
    assert first == publish(network, GENERATE, STUDY, INPUT)
    summary = inspect(network, {"study_revision": 1})["alternatives"][0]
    assert summary["geometry"] == "passed" and not summary["eligible"]
    assert summary["blocks"][0][0] == "consultation_furniture"
    args = dict(expected_revision=0, study_revision=1, candidate=1, decision="Before repair")
    with pytest.raises(ToolError, match="resolve failed"):
        publish(network, PUBLISH, FLOOR_LAYOUT, args)
    publish(network, REPAIR, STUDY, dict(expected_revision=1, candidate=1, decision="fit furniture"))
    before, after = network.read(["layout_study"])["layout_study"][1]["alternatives"]
    assert before["layout"]["spaces"] == after["layout"]["spaces"]
    assert len(after["details"]["moved_openings"]) == 3
    assert after["assessment"]["summary"]["eligible"]
    publish(network, PUBLISH, FLOOR_LAYOUT, args | dict(study_revision=2, candidate=2, decision="verified"))
    checked = verify_current(network, {"revision": 1})
    assert checked["seats"] >= 2 and checked["consultations_fit"] == 3
    assert DELIVERY.check(CompletionContext({"operation": "design"}, (), network.read)).reason
    current = network.read(["project"])["project"][1]
    network.commit(
        "change", key="project", expected_revision=1, value=current | {"minimum_waiting_seats": 99}
    )
    with pytest.raises(ToolError, match="current floor"):
        verify_current(network, {"revision": 1})
    assert network.read_revision("floor_layout", 1)[1]
    assert network.describe(["layout_study"])["layout_study"][2]


def test_no_duplicate_retry_or_optimistic_area_conclusion(network):
    project = network.read(["project"])["project"][1]
    project["layout_site"]["buildable_areas"][0]["polygon"]["exterior"] = [[1, 1], [4, 1], [4, 5], [1, 5]]
    network.commit("less", key="project", expected_revision=1, value=project)
    args = INPUT | {"project_revision": 2}
    publish(network, GENERATE, STUDY, args)
    row = inspect(network, {"study_revision": 1})["alternatives"][0]
    assert row["status"] == "area_conflict" and row["excess_m2"] == 69
    with pytest.raises(ToolError, match="Inspect candidate"):
        publish(network, GENERATE, STUDY, args | {"expected_revision": 1, "strategy": "compact"})


def test_service_is_not_passage_and_forbidden_transit_blocks(network):
    project = network.read(["project"])["project"][1]
    origin = project["layout_site"]["boundary"]["origin"]
    project["layout_interfaces"] = [
        dict(id="counter", kind="service", from_id="brief:wait:1", to_id="topology:axis:1", origin=origin),
        dict(
            id="opening", kind="open_passage", from_id="brief:wait:1", to_id="topology:axis:1", origin=origin
        ),
    ]
    project["prohibited_transit"] = ["topology:axis:1"]
    network.commit("counter", key="project", expected_revision=1, value=project)
    publish(network, GENERATE, STUDY, INPUT | {"project_revision": 2})
    current = network.read(["layout_study"])["layout_study"][1]["alternatives"][0]
    assert len(current["layout"]["openings"]) == 6
    interfaces = current["assessment"]["interfaces"]
    assert [r["status"] for r in interfaces] == ["passed", "passed"]
    assert interfaces[0]["segment"] != interfaces[1]["segment"]
    assert "transit" in {b[0] for b in current["assessment"]["summary"]["blocks"]}


def test_completion_requires_lead_read_of_current_verified_floor(network):
    evidence = []

    def record(role, name, args, receipt, publication=False):
        item = {"agent": role, "tool": name, "arguments": args, "receipt": {"ok": True, "data": receipt}}
        if publication:
            item["artifact"] = receipt
        evidence.append(item)

    publish(network, GENERATE, STUDY, INPUT)
    repair = dict(expected_revision=1, candidate=1, decision="fit")
    record("layout", REPAIR.name, repair, publish(network, REPAIR, STUDY, repair), True)
    record("layout", "inspect_layout", {"study_revision": 2}, inspect(network, {"study_revision": 2}))
    args = dict(expected_revision=0, study_revision=2, candidate=2, decision="reviewed")
    record("layout", PUBLISH.name, args, publish(network, PUBLISH, FLOOR_LAYOUT, args), True)
    measurement = verify_current(network, {"revision": 1})
    record("layout", "measure_floor_layout", {"revision": 1}, measurement)

    def check():
        return DELIVERY.check(CompletionContext({"operation": "design"}, tuple(evidence), network.read))

    assert "lead" in check().reason
    record("lead", "measure_floor_layout", {"revision": 1}, measurement)
    assert check().result["eligible"]
    evidence[-1]["arguments"]["revision"] = 2
    assert check().reason
    evidence[-1]["arguments"]["revision"] = 1
    current = network.read(["floor_layout"])["floor_layout"][1]
    current["delivery"]["assessment_sha256"] = "replayed"
    with pytest.raises(ToolError, match="selected study"):
        commit(network, "floor_layout", FLOOR_LAYOUT, current, expected=1)
    current = network.read(["project"])["project"][1]
    network.commit(
        "changed", key="project", expected_revision=1, value=current | {"minimum_waiting_seats": 100}
    )
    assert "Upstream" in check().reason


def test_seat_area_lower_bound_is_not_a_claim_of_capacity(network):
    project = network.read(["project"])["project"][1]
    network.commit(
        "increase", key="project", expected_revision=1, value=project | {"minimum_waiting_seats": 40}
    )
    publish(network, GENERATE, STUDY, INPUT | {"project_revision": 2})
    row = inspect(network, {"study_revision": 1})["alternatives"][0]
    assert row["status"] == "area_conflict" and row["shortfall_m2"] == 1.8
    assert row["instance_ids"] == ["brief:wait:1"]
    assert not network.read(["floor_layout"])["floor_layout"][0]


def test_entrances_on_one_lobby_and_unobserved_contacts():
    from types import SimpleNamespace
    from shapely import box
    from tools.layout_network.portals import materialize

    p = SimpleNamespace(
        mm=1000,
        shell=box(0, 0, 8, 5),
        entries={"west": {"wall": [0, 2]}, "south": {"wall": [2, 0]}},
        spaces={"lobby": {"type": "hall"}, "side": {"type": "storage"}},
        edges=[dict(id=name, type="entrance", source=None, target="lobby") for name in ("west", "south")]
        + [dict(id="link", type="access", source="lobby", target="side", evidence=[])],
    )
    cells = {"lobby": box(0, 0, 4, 5), "side": box(4, 0, 8, 5)}
    plan = materialize(p, cells, {}, {})
    assert [r["id"] for r in plan["doors"]] == ["west", "south"]
    assert plan["relations"][-1]["witnesses"][0]["purpose"] == "contact"
    assert (
        materialize(p, cells, {"link": "open continuity"}, {})["relations"][-1]["witnesses"][0]["purpose"]
        == "continuous"
    )


def test_effective_options_deduplicate_implicit_defaults(network):
    publish(network, GENERATE, STUDY, INPUT)
    with pytest.raises(ToolError, match="Inspect candidate"):
        publish(network, GENERATE, STUDY, INPUT | dict(expected_revision=1, depth_mm=4500, reverse=False))


def test_approach_must_not_cross_fixed_landscape(network):
    from test_layout_contract import polygon

    project = network.read(["project"])["project"][1]
    project["fixed_objects"] = [
        dict(
            id="hedge",
            kind="landscape",
            polygon=polygon(0.2, 0, 0.4, 20),
            origin=project["layout_site"]["boundary"]["origin"],
        )
    ]
    network.commit("hedge", key="project", expected_revision=1, value=project)
    publish(network, GENERATE, STUDY, INPUT | {"project_revision": 2})
    row = inspect(network, {"study_revision": 1})["alternatives"][0]
    assert not row["eligible"]
    assert any(code == "blocked_approach" and ids[-1] == "hedge" for code, ids in row["blocks"])


def test_issue_requires_upstream_response_before_closure(network):
    from tools.layout_tools import verify_issue

    refs = [{"key": "design_brief", "revision": 1}]
    issue = dict(issue_id="test", suggested_agent="analyst", artifact_refs=refs)
    journal = {"issues": {"test": issue}}
    current = {"floor_layout": (1, {}), "design_brief": (1, {})}

    def read(keys):
        return {"design_issues": (1, journal)}

    args = {"issue_id": "test", "outcome": "resolved"}
    with pytest.raises(ToolError, match="Await a revision"):
        verify_issue(args, current, read)
    current["design_brief"] = (2, {})
    with pytest.raises(ToolError, match="Analyst response"):
        verify_issue(args, current, read)


def test_seats_cannot_sever_a_door_to_door_path():
    from shapely import box, LineString
    from tools.layout_use import clear_after_seating

    hall = box(0, 0, 6, 2)
    doors = [LineString([(x, 0.4), (x, 1.6)]) for x in (0, 6)]
    assert clear_after_seating(hall, doors, [])
    assert not clear_after_seating(hall, doors, [(3, 0, 3.6, 1.2)])
