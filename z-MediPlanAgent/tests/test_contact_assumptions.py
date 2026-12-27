from layout_engine.coordination_graph import coordinate

def test_assumptions_reveal_impossible_required_frontage_without_accepting_relaxed_geometry():
    polygon=dict(exterior=[[0,0],[20,0],[20,10],[0,10]])
    p=dict(layout_site=dict(units="m",boundary=dict(polygon=polygon),buildable_areas=[dict(polygon=polygon)]))
    g=dict(nodes={"a":dict(group="back"),"b":dict(group="back")},
           relations=[dict(id="required_front",a="a",b="b",type="door",level="must",width=1.1,roles=["staff"])])
    sizes={k:dict(area=4,cap=20,short=1.5)for k in ("a","b")}
    result=coordinate(p,g,sizes,{},exact=True,retain={"a":[10,10,40,40],"b":[60,10,90,40]},
                      budget=.3,diagnose_contacts=True)
    assert result["status"]=="INFEASIBLE" and "boxes" not in result
    core=result["assumption_diagnostic"]["core"]
    assert [e["id"]for e in core]==["required_front"]
    feasible=coordinate(p,g,sizes,{},exact=True,retain={"a":[10,10,40,40],"b":[40,10,70,40]},
                        budget=.3,diagnose_contacts=True)
    assert feasible["status"]=="OPTIMAL" and "core" not in feasible["assumption_diagnostic"]
