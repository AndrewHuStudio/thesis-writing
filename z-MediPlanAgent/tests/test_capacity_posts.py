"""Protruding posts can block a straight band even outside room interiors."""
from layout_engine.post_grid import posts
from layout_engine.floor_check import support_plan, passage_errors


def test_end_posts_leave_a_shared_three_metre_band():
    plan = dict(boxes={"hall":[0,0,15.6,3.4],"A":[0,3.4,15.6,8]},doors=[])
    grid = [[0,7.8,15.6],[1.7,8]]
    default = posts(plan,7.8,1,None,{},reference=grid)
    assert [0,1.7] in default["columns"]
    # Reuse the same walls, reference grid and search budget.
    record = {}
    graph = dict(nodes={"hall":dict(transit=True),"A":dict(transit=False)})
    sizes = {"hall":dict(short=3)}
    position = dict(partition=dict(joint_macro=dict(capacity_refinement={})))
    assert support_plan(plan,{},graph,sizes) is plan
    trial = posts(support_plan(plan,position,graph,sizes),7.8,1,None,record,reference=grid)
    assert "_strip_widths" not in plan
    assert len(trial["columns"]) == len(default["columns"]) == 6
    assert trial["grid"] == default["grid"]
    assert all(y <= .12+1e-7 or y >= 3.28-1e-7 for x,y in trial["columns"])
    assert "hall" in record["protected_strips"]
    assert passage_errors(plan | trial, graph, sizes) == []
    assert "hall" in passage_errors(plan | default, graph, sizes)[0]


def test_end_columns_on_opposite_sides_must_share_one_band():
    plan = dict(boxes={"hall":[0,0,15,3.3]},columns=[[0,0],[15,3.3]])
    graph = dict(nodes={"hall":dict(transit=True)})
    sizes = dict(hall=dict(short=3))
    assert passage_errors(plan,graph,sizes)
    assert not passage_errors(plan | dict(columns=[[0,0],[15,0]]),graph,sizes)
