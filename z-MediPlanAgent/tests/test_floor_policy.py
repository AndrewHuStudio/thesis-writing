"""Synthetic local policy tests. No project files or saved poses required."""
from ortools.sat.python import cp_model as cp
from layout_engine.floor_policy import (
    Occupation, admit, member_bounds, support_span, axis_limit, envelope_errors,
)
from layout_engine.coordination_graph import reservation_search
from layout_engine.handoff11 import outdoor_observations, protected
from layout_engine.branch_pool import proposal
from layout_engine.floor_concept import structural_limits
from layout_engine.floor_observation import diagnosis


def test_no_box_or_planning_target_as_member_minimum():
    result = member_bounds({"pod": ["u", "v"]},
                           {k: dict(area=9, short=2, programme_target=80) for k in "uv"})
    assert result == {"pod": 2 * 32**2}


def trial(eager=False, fixed=False):
    p = {"gross": [1, 120]}
    model = cp.CpModel()
    account = Occupation(p, "assembly", None, {})
    q = model.new_int_var(0, int(not fixed), "choice")
    choices = [({"a": [0, 0, 120, 100]}, {}, 0),
               ({"a": [0, 0, 40, 100], "b": [100, 0, 120, 30]}, {}, 1)]

    def select(costs):
        val = model.new_int_var(min(costs), max(costs), "use")
        model.add_element(q, costs, val)
        return val

    account.offer("pod", q, choices, select, eager)
    if eager:
        account.apply(model)
    model.minimize(q)
    s = cp.CpSolver()
    s.parameters.num_search_workers = 1
    status = s.solve(model)
    return admit(model, {}, account, s, status, .3, 3, 1, reservation_search)


def test_delayed_and_eager_count_only_occupied_cells():
    for eager in (True, False):
        _, status, trace, spent = trial(eager)
        assert status == cp.OPTIMAL
        assert trace["accepted"]["occupied_m2"] == 46
        assert ("rejected" in trace) != eager and spent < .3
    assert trial(fixed=True)[1] == cp.INFEASIBLE
    assert axis_limit({"gross": [1, 2500]}) == 246810


def test_unsupported_back_cell_cannot_be_admitted_on_timeout():
    m = cp.CpModel()
    m.add_bool_or([True])
    a = Occupation({"gross": [0, 2500]}, "guide", None, {"x": support_span(8)})
    a.cell("x", {"area": 399, "short": 2}, 0, 202, 202)
    s = cp.CpSolver()
    s.parameters.num_search_workers = 1
    status = s.solve(m)
    _, z, trace, used = admit(m, {"x":[0,0,202,202]}, a, s, status, 0, 1, 1, reservation_search)
    assert z == cp.UNKNOWN and used == 0
    assert trace["rejected"]["span"]["x"]["maximum_m"] == 16.6


def test_exterior_clear_does_not_make_a_gap_legal():
    c = dict(exterior_uses=[dict(use="recess", node="a", side=0, depth=1)],
             reserve_domain={"exterior": [[0,0],[12,0],[12,12],[0,12]]})
    gap = dict(outline=[[1,1],[3,1],[3,4],[1,4]])
    plan = {"boxes":{"a":[3,1,5,4]}}
    record = list(outdoor_observations(c, plan, [gap]))[0]
    assert record["clear"] and record["coincident_void_m2"] == 4.2
    assert list(envelope_errors(dict(axis_holes=[],wall_cavities_m2=[],unassigned_m2=6)))==["enclosure"]
    plan["boxes"]["x"]=[1,1,2,2]
    assert list(protected(c, plan))


def test_screening_does_not_release_explicit_span():
    c = dict(pitch=8, form=dict(spec={"spans":{"staff":1}}))
    m = cp.CpModel()
    structural_limits(m, {"staff":[0,0,81,90]}, proposal(c, "screen"))
    assert cp.CpSolver().solve(m) == cp.INFEASIBLE


def test_report_names_incident_mandatory_links_and_scopes_observation():
    g = dict(nodes={"a":{"group":"public"}},relations=[dict(a="a",b="b",id="e",level="must")])
    lost = dict(by_node_m2={"a":110},span={},occupied_m2=110,axis_ceiling_m2=100,overflow_m2=10)
    data = dict(status="UNKNOWN",occupation=dict(stage="guide",rejected=lost))
    info, = diagnosis({"graph":g},{"coarse":data,"events":[]})
    assert info["relations"] == ["e"] and info["over_m2"]==10 and info["recovery"]=="UNKNOWN"
