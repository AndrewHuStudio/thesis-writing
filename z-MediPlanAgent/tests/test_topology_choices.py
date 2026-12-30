"""Topology owns service allocation and access. Ranking confers no opening rights."""

import pytest

from core.tools import ToolError
from layout_engine.contacts11b import inputs
from tools.campus_patterns import preferences
from tools.organization11 import rank, receipt


def review(scores, **structure):
    b = dict(prediction=dict(candidates=[
        dict(from_id="W", to_id=f"R{j}", logit=v) for j, v in enumerate(scores, 1)
    ]))
    i = dict(building=dict(structure=dict(scoring=True, **structure)), review=[
        dict(id=f"P{j}", a="W", b=f"R{j}", logit=v, action="prefer", reason="service")
        for j, v in enumerate(scores, 1)
    ])
    return i, b


def test_equal_scores_reach_layout_as_equals_regardless_of_review_order():
    i, b = review([3.3874] * 4, limit=6)
    for rows in (i["review"], i["review"][::-1]):
        ranked = rank(i | dict(review=rows), b)
        d = dict(preference=ranked, graph=dict(nodes=dict.fromkeys(["W", "R1", "R2", "R3", "R4"])))
        edges = inputs(d, "simulated", "rank")["edges"]
        assert len(edges) == 4
        assert len({e["weight"] for e in edges}) == 1


def test_only_explicit_budget_can_defer_a_preference_and_cannot_break_ties():
    i, b = review([9, 5, 4, 3, 2, 1, 1, 0])
    i["review"][0]["action"] = "reject"
    assert len(preferences(i, b)) == 7
    i["ranked"] = rank(i, b)
    assert [e["disposition"] for e in receipt(i)] == ["reject"] + ["selected"] * 7
    i["building"]["structure"]["limit"] = 5
    with pytest.raises(ToolError) as error:
        rank(i, b)
    assert set(error.value.affected_entities) == {"P6", "P7"}
    i["building"]["structure"]["limit"] = 4
    assert [e["id"] for e in rank(i, b)] == ["P2", "P3", "P4", "P5"]
    i["building"]["structure"]["limit"] = 0
    assert rank(i, b) == []


def compile_access(waiting="quiet", *, second_wait=False, imaging=False, care=False, work="rear",
                   near=(), **geometry):
    from agents.layer_design import variants
    from layout_engine.programme_area import policy
    from tools.decisions13 import network
    from tools.layered_program import programme

    rooms = {}
    for service, kind, count in [("A", "examination", 6), ("B", "office", 4), ("C", "office", 4)]:
        for j in range(count):
            k = service + str(j)
            rooms[k] = dict(activity=k, name=k, kind=kind, zone="Z03", service=service)
    rooms["W"] = dict(activity="wait", name="wait", kind="hall", zone="Z03", service="A")
    if second_wait:
        rooms["V"] = rooms["W"] | dict(name="waiting2")
    if imaging:
        rooms["W"].update(activity="影像候诊")
        for j in range(3):
            rooms[f"M{j}"] = dict(activity="CT机房", name=f"CT{j}", kind="imaging", zone="Z03", service="A")
            rooms[f"T{j}"] = dict(activity="CT控制", name=f"work{j}", kind="office", zone="Z03", service="A")
    if care:
        for name, kind in [("护士站", "office"), ("观察", "observation"), ("取药", "pharmacy_counter"),
                           ("取药等候", "hall"), ("调剂", "pharmacy"), ("药库", "storage"),
                           ("污洗", "waste_handling"), ("污物暂存", "waste_handling")]:
            rooms[name] = dict(activity=name, name=name, kind=kind, zone="Z03", service="A")
    for r in rooms.values():
        r.update(area=15, cap=25, short=3, places=1)
    site = dict(
        boundary=dict(polygon=dict(exterior=[[0, 0], [60, 0], [60, 60], [0, 60]])),
        entrance_anchors=[dict(id=k, point=pt) for k, pt in
                          zip(["main", "staff", "logistics", "waste"], [[0, 30], [30, 0], [30, 60], [60, 30]])],
    )
    p = dict(commission09={}, rooms=rooms, brief=dict(lobby=30, occupants=8), gross=[200, 600], layout_site=site,
             trips=[dict(id="discard", role="waste", gate="waste", stops=["@", "A0", "@"])])
    if care:
        p["trips"][0]["stops"] = ["@", "A0", "污洗", "污物暂存", "@"]
        p["trips"].append(dict(id="stock", role="logistics", gate="logistics", stops=["@", "药库", "@"]))
    b = dict(problem=p, clinical=dict(rooms=rooms, requirements=[]),
             prediction=dict(input_sha256="test", candidates=[]))
    raw = dict(
        public=[dict(id="P", name="public", parent="main", services=["A"], shape="hall")],
        back=[dict(id=k, name=k, parent="P", gates=[g]) for k, g in
              zip(["S", "L", "D"], ["staff", "logistics", "waste"])],
        pitch=8, outline="compact", waiting=waiting, network="explicit", near=list(near), geometry=geometry,
    )
    a = dict(concept=network(raw, {"A", "B", "C"}), review=[], typology_review={})
    i = programme(a, b, {})
    i["coordination"] = dict(entrance="face", work=work, observe="观察", pharmacy="handover")
    i["area_policy"] = policy(p)
    d, report = next(variants(i, b))
    if not d:
        raise ValueError(report["errors"][0])
    return d


def test_quiet_and_rear_are_not_replaced_by_count_triggered_aisles():
    d = compile_access()
    assert d["access"]["A1"] == [("P", "patient")]
    assert d["access"]["B1"] == [("S", "work")]
    assert d["access"]["C2"] == [("S", "work")]
    nodes = d["graph"]["nodes"]
    assert {k for k, n in nodes.items() if n["kind"] == "traffic"} == {"P", "S", "L", "D"}
    assert nodes["B1"]["group"] != nodes["C2"]["group"]
    assert nodes["A1"]["group"] == nodes["A5"]["group"]


def test_grouping_capacity_cannot_choose_a_clinical_entrance():
    for batch in (2, 3):
        d = compile_access("distribute", batch=batch)
        assert d["access"]["A0"] == [("W", "patient"), ("D", "disposal")]
        disposal = next(e for e in d["graph"]["relations"] if (e["a"], e["b"]) == ("D", "A0"))
        assert disposal["roles"] == ["waste"]


def test_ambiguous_waiting_assignment_needs_feedback_not_the_first_room():
    assert compile_access("quiet", second_wait=True)["access"]["A1"] == [("P", "patient")]
    with pytest.raises(ValueError) as error:
        compile_access("distribute", second_wait=True)
    assert all(k in str(error.value) for k in ("候诊", "W", "V"))


def test_shared_imaging_waiting_is_not_cut_off_after_two_pairs():
    d = compile_access("distribute", imaging=True, work="local")
    walls = {frozenset((e["a"], e["b"])) for e in d["graph"]["relations"] if e["type"] == "wall"}
    for j in range(3):
        assert d["access"][f"M{j}"] == [("W", "patient")]
        assert d["access"][f"T{j}"] == [("W", "work")]
        assert frozenset((f"M{j}", f"T{j}")) in walls


def test_service_interfaces_do_not_authorize_unrequested_corridors():
    d = compile_access("quiet", care=True)
    assert d["access"]["护士站"] == [("S", "work")]
    assert d["access"]["观察"] == [("P", "patient")]
    assert d["access"]["污洗"] == [("D", "disposal")]
    assert d["access"]["药库"] == [("L", "supply")]
    assert d["access"]["取药"] == [("取药等候", "window"), ("S", "work")]
    assert d["access"]["调剂"] == [("S", "work")]
    walls = {frozenset((e["a"], e["b"])) for e in d["graph"]["relations"] if e["type"] == "wall"}
    assert walls == {frozenset(("取药", "调剂")), frozenset(("护士站", "观察"))}


def test_rear_assignment_keeps_machine_control_off_the_patient_front():
    d = compile_access("distribute", imaging=True, work="rear")
    assert d["access"]["M0"] == [("W", "patient")]
    assert d["access"]["T0"] == [("S", "work")]


def test_local_pharmacy_work_uses_its_controlled_front_without_extending_supply_rights():
    d = compile_access(care=True, work="local")
    assert d["access"]["调剂"] == [("L", "work")]
    edge = next(e for e in d["graph"]["relations"] if e["b"] == "调剂" and e["type"] == "door")
    assert edge["roles"] == ["staff"]



def test_affinity_must_not_silently_target_the_first_room_batch():
    d = compile_access(near=[["B", "C"]])
    nodes = d["graph"]["nodes"]
    assert d["concept"]["near"] == [[nodes["B1"]["group"], nodes["C2"]["group"]]]
    with pytest.raises(ValueError, match="near"):
        compile_access(batch=2, near=[["B", "C"]])
