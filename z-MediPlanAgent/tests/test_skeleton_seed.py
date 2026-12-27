from layout_engine.skeleton_seed import connected_seeds
from layout_engine.coordination_graph import coordinate

def test_current_witness_guides_adjacent_actual_cells_without_fixing_coordinates():
    poly=dict(exterior=[[0,0],[15,0],[15,8],[0,8]])
    p=dict(layout_site=dict(units="m",boundary=dict(polygon=poly),buildable_areas=[dict(polygon=poly)]))
    def e(i,a,b):return dict(id=i,a=a,b=b,type="door",level="must",width=1.1,roles=["staff"])
    g=dict(nodes={k:dict(group="pod"if k in "AB"else "back")for k in "LABR"},relations=[e("w","L","A"),e("inside","A","B"),e("e","B","R")])
    opt=dict(unit="pod",graph=dict(relations=[e("w","A","@L")|dict(type="interface"),e("e","B","@R")|dict(type="interface")]),
             ports=dict(w="W",e="E"),result=dict(status="verified",plan=dict(boxes={"A":[0,0,3,3],"B":[3,0,6,3]})))
    pool={"pod":[opt]}
    state=dict(L=[10,10,40,50],R=[100,10,130,50])
    hint,report=connected_seeds(p,g,pool,state)
    assert "pod"in hint and report["placed"][0]["contacts"]==2
    q=coordinate(p,g,{k:dict(area=8,short=2,cap=13)for k in "LR"},pool,budget=.3,seed=1,exact=True,hint=hint)
    assert q["status"]=="OPTIMAL"

def test_seed_reaches_clinical_group_through_free_waiting_hall():
    poly=dict(exterior=[[0,0],[30,0],[30,30],[0,30]])
    p=dict(layout_site=dict(units="m",boundary=dict(polygon=poly),buildable_areas=[dict(polygon=poly)]))
    def e(id,a,b):return dict(id=id,a=a,b=b,type="open",level="must",width=1.8,roles=["patient"])
    g=dict(nodes={"hall":dict(group="public"),"wait":dict(group="waitpod"),"a":dict(group="clinic"),"b":dict(group="clinic")},
           relations=[e("h","hall","wait"),e("w","wait","a"),e("i","a","b")])
    opt=dict(unit="clinic",graph=dict(relations=[e("w","a","@wait")|dict(type="interface")]),ports={"w":"W"},
             result=dict(status="verified",plan=dict(boxes={"a":[0,0,3,3],"b":[3,0,6,3]})))
    sizes={"wait":dict(area=10,cap=20,short=2,programme_target=15)}
    hint,report=connected_seeds(p,g,{"clinic":[opt]},{"hall":[100,100,150,150]},singletons={"waitpod":"wait"},sizes=sizes)
    assert "wait"in hint and "clinic"in hint
    assert len(hint["wait"])==4
    assert any(r["continuous_single"]for r in report["placed"])
