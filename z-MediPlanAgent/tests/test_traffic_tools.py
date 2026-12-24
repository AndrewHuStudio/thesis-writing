import pytest
from core.tools import ToolError
from tools.traffic_sections import PARTS, upsert, merge
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, make, current
from tools.cluster import organize, check_prediction
from tools.traffic_claims import assertions, commitments


def section(group, **fields):
    return (
        dict(
            brief_revision=1,
            groups=[group],
            waiting="",
            through="",
            distribution="",
            decision="test",
            section=group[0],
            links=[],
            entrances=[],
            hubs=[],
        )
        | fields
    )


def test_sections_replace_keep_coverage_and_expire():
    b = make({PROJECT: 1}, problem=dict(rooms={"A01": {}, "A02": {}, "B01": {}}))
    data = {PROJECT: (1, {}), BRIEF: (1, b), PARTS: (0, None)}

    def read(keys):
        return {k: data[k] for k in keys}

    one = upsert(section("a A01"), read)
    data[PARTS] = (1, one)
    two = upsert(section("b B01", links=["B01 no_wall A01 A02"]), read)
    assert two["missing"] == ["A02"]
    data[PARTS] = (2, two)
    with pytest.raises(ToolError, match="B01"):
        upsert(section("a A01 B01"), read)
    complete = upsert(section("a A01 A02"), read)
    assert not complete["missing"] and merge(complete["sections"])["links"][0]["targets"] == "A01 A02"
    data[PARTS] = (3, complete)
    data[ORG] = (1, make({PROJECT: 1, BRIEF: 1, PARTS: 3}, intent={}))
    assert current(read, ORG)
    data[PARTS] = (4, upsert(section("b B01"), read))
    with pytest.raises(ToolError, match="Outdated"):
        current(read, ORG)
    data[BRIEF] = (2, b)
    assert upsert(section("a A01", brief_revision=2), read)["missing"] == ["A02", "B01"]


def test_old_separate_never_proves_different_group_or_wall():
    g = dict(
        nodes={"A01": {"group": "a"}, "A02": {"group": "a"}},
        relations=[dict(id="r", a="A01", b="A02", level="must", type="no_door")],
    )
    assert assertions("A01和A02不直通", g) == ["r"]
    for text in ["A01、A02分属不同单元", "A01、A02不共墙", "A01和A02已直连"]:
        with pytest.raises(ToolError):
            assertions(text, g)


def test_adoption_binds_real_cut():
    g = dict(
        nodes={"B01": {"group": "b"}, "entry": {"group": "public"}},
        relations=[dict(id="r", a="entry", b="B01", level="must", type="open")],
    )
    b = dict(prediction=dict(candidates=[dict(from_id="SPINE", to_id="B01")]))
    item = dict(a="SPINE", b="B01", action="adopt")
    check_prediction(g, b, [item])
    assert item["relations"] == ["r"]
    intent = dict(claims=[], review=[item])
    with pytest.raises(ToolError):
        commitments(intent, dict(verified=[]))
    assert commitments(intent, dict(verified=["r"])) == []
    with pytest.raises(ToolError):
        check_prediction(g, b, [item | dict(action="reject")])


def test_restore_requires_same_project_and_brief():
    record = dict(revision=3, sources={PROJECT: 1, BRIEF: 1}, intent=dict(version="traffic/1"))
    data = {
        PROJECT: (1, {}),
        BRIEF: (1, make({PROJECT: 1}, problem={})),
        STUDY: (1, make({PROJECT: 1, BRIEF: 1}, traffic_history=[record])),
    }

    def read(keys):
        return {k: data[k] for k in keys}

    a = dict(brief_revision=1, restore=3, decision="recalculate")
    assert organize(a, read)["intent"] == record["intent"]
    data[PROJECT] = (2, {})
    with pytest.raises(ToolError):
        organize(a, read)


def test_free_receiving_faces_follow_solved_interface():
    from experiments.campus.run import frozen
    from experiments.campus.whole_intent import commission
    from layout_engine.unit_fit import proposal

    g, s = commission(frozen("M"))
    d = proposal(g, s, "J", second=None, budget=0.8, first=True)
    assert d["result"]["status"] == "verified"
    assert len(d["ports"]) == 2
    for key, face in d["ports"].items():
        assert face in "WSEN" and face == d["result"]["check"]["faces"][key]
    assert any(e["type"] == "interface" and "face" not in e for e in d["graph"]["relations"])


def test_door_patch_does_not_clear_distribution_unless_explicit():
    from tools.traffic_sections import adjust

    b = make({PROJECT: 1}, problem=dict(rooms={"A01": {}, "A02": {}, "B01": {}}))
    data = {PROJECT: (1, {}), BRIEF: (1, b), PARTS: (0, None)}

    def read(keys):
        return {k: data[k] for k in keys}

    one = upsert(section("a A01 A02", waiting="A01", distribution="A01"), read)
    data[PARTS] = (1, one)
    patch = dict(
        section="a",
        expected_revision=1,
        decision="door",
        add=["A01 patient A02"],
        remove=[],
        waiting="",
        through="",
        distribution="",
    )
    row = adjust(patch, read)["sections"]["a"]
    assert row["waiting"] == row["distribution"] == "A01"
    row = adjust(patch | dict(distribution="!"), read)["sections"]["a"]
    assert row["waiting"] == "A01" and row["distribution"] == ""


def test_cluster_publication_refuses_prior_format_and_wrong_review():
    from tools.cluster import design_tools, REVIEW
    from experiments.campus.run import frozen

    select = next(t for t in design_tools(frozen("M")) if t.name == "select_ground_floor")
    data = {STUDY: (2, make({}, intent={"units": []})), REVIEW.publishes: (0, None)}

    def read(keys):
        return {k: data[k] for k in keys}

    args = dict(expected_revision=0, study_revision=2, candidate=1, decision="offline")
    with pytest.raises(ToolError, match="traffic/1"):
        select.run(args, read)
    data[STUDY] = (2, make({}, intent={"version": "traffic/1"}))
    for ver, index, errors in [(1, 1, []), (2, 2, []), (2, 1, ["bad door"])]:
        data[REVIEW.publishes] = (1, make({}, study_revision=ver, candidate=index, errors=errors))
        with pytest.raises(ToolError, match="复核"):
            select.run(args, read)


def test_claim_about_waiting_requires_assignment_and_transit():
    g = dict(nodes={"B01": dict(group="B", kind="waiting", transit=False)}, relations=[])
    with pytest.raises(ToolError, match="分配"):
        assertions("B01承担候诊分配", g)
    g["nodes"]["B01"].update(transit=True, distribution=True)
    g["relations"] = [dict(id=k, type="serves", a="B01", b=k, level="must") for k in ("B02", "B03")]
    assert assertions("B01承担候诊分配", g) == ["B02", "B03"]
