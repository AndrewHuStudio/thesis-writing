from copy import deepcopy

import pytest
from core.tools import ToolError
from experiments.campus.run import frozen
from experiments.campus.whole_intent import commission
from experiments.campus.staff_revision import revise
from tools.clinical import conditions


def test_checked_graph_is_idempotent_and_blocks_staff_gaps():
    from tools.floor_input import checked_graph

    p = frozen("M")
    need = dict(
        a="B01",
        b="B02",
        mode="serves",
        users=["patient"],
        level="must",
        source="commission",
        reason="内科候诊服务",
    )
    b = dict(
        problem=p, clinical=conditions(p, [], "capacity") | dict(requirements=[need])
    )
    for alt in (False, True):
        graph, sizes = commission(p, alt)
        with pytest.raises(ToolError, match="staff access"):
            checked_graph(b, graph, sizes)
        g, s = revise(graph, sizes)
        if not alt:
            with pytest.raises(ToolError, match="单层必须开口") as exc:
                checked_graph(b, g, s)
            assert exc.value.code == "nonplanar_contacts"
            continue
        bound = checked_graph(b, g, s)
        assert checked_graph(b, bound, s) == bound
        assert len(bound["relations"]) == 160
        assert not any(e.get("requirements") for e in g["relations"])
        forged = deepcopy(s)
        forged["B01"]["area"] -= 1
        with pytest.raises(ToolError):
            checked_graph(b, g, forged)


def test_pocket_depends_on_real_entry_and_scale():
    from layout_engine.floor_check import envelope

    boxes = {"a": [0, 0, 5, 24], "b": [13, 0, 18, 24], "c": [5, 0, 13, 5]}
    plan = dict(boxes=boxes, doors=[], reference_pitch=9)
    assert envelope(plan)["unassigned_m2"] == 152
    assert envelope(plan | dict(reference_pitch=7.5))["unassigned_m2"] == 0
    plan["doors"] = [dict(kind="interface", point=[9, 5])]
    assert envelope(plan)["unassigned_m2"] == 0
    with pytest.raises(ValueError):
        envelope(plan | dict(pitch=7.5))


def test_true_three_faces_are_not_replaced_by_one_secondary_face():
    from experiments.campus.traffic_cases import graph, node, STAFF
    from layout_engine.front_options import inventory

    ports = [("interface", "room", "@" + key, STAFF) for key in ("a", "b", "c")]
    sizes = {"room": dict(area=5.1, cap=5.8, short=2.4)}
    for order in (ports, ports[::-1]):
        g = graph(
            "unit", {"room": node("诊疗", "unit")}, order, "research", "独立三向接入"
        )
        rows = inventory(g, sizes, "unit", dict(local=0.18, seed=31, stretch=1))
        verified = [row for row in rows if row["result"]["status"] == "verified"]
        assert verified
        for row in verified:
            assert len(set(row["ports"].values())) == 3
            assert row["result"]["seed"] == 31 and row["result"]["workers"] == 1


def test_aggregate_topology_does_not_turn_a_service_into_a_wall():
    from tools.floor_input import planar_contacts

    p = frozen("M")
    g, _ = revise(*commission(p, False))
    with pytest.raises(ToolError, match="单层"):
        planar_contacts(g)
    change = next(
        e for e in g["relations"] if e["a"] == "diagnostics" and e["b"] == "treatment"
    )
    change["type"] = "serves"
    planar_contacts(g)
    change.update(type="open", level="prefer")
    planar_contacts(g)


def test_explicit_wall_completes_nonplanar_contact_graph_only_when_required():
    from tools.floor_input import planar_contacts

    edges = [dict(a=a, b=b, type="door", level="must") for a in "ABC" for b in "XYZ"]
    graph = dict(relations=edges)
    edges[-1].update(type="wall", level="prefer")
    planar_contacts(graph)
    edges[-1]["level"] = "must"
    with pytest.raises(ToolError) as error:
        planar_contacts(graph)
    assert error.value.code == "nonplanar_contacts"
    assert set(error.value.affected_entities) == set("ABCXYZ")


def test_public_tool_binding_both_directions():
    from test_traffic_publication import sections
    from tools.cold_cluster import design_tools, organize, draft
    from tools.group_brief import BRIEF, PROJECT, make
    from tools.traffic_sections import PARTS, upsert

    p = frozen("M")
    b = make(
        {PROJECT: 1},
        problem=p,
        clinical=conditions(p, [], "capacity") | dict(requirements=[]),
        prediction=dict(candidates=[], status="disabled"),
    )
    handlers = {t.name: t.run for t in design_tools(p)}
    assert handlers["organize_ground_floor"] is organize
    assert handlers["study_ground_floor"] is draft
    for alt in (False, True):
        g, s = revise(*commission(p, alt))
        data = {PROJECT: (1, p), BRIEF: (1, b), PARTS: (0, None)}

        def read(keys):
            return {k: data[k] for k in keys}

        for i, (name, a) in enumerate(sections(g, s).items(), 1):
            data[PARTS] = (
                i,
                upsert(
                    dict(section=name, brief_revision=1, decision="research", **a), read
                ),
            )
        args = dict(
            brief_revision=1,
            sections_revision=i,
            restore=0,
            decision="review",
            prior="research",
            claims=[
                dict(
                    id="A01-different_group/A02",
                    a="A01",
                    b="A02",
                    type="different_group",
                )
            ],
            review=[],
        )
        if alt:
            assert len(organize(args, read)["intent"]["graph"]["relations"]) == 160
        else:
            with pytest.raises(ToolError, match="单层"):
                organize(args, read)
