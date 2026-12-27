"""Actual occupied cells may interleave only without a physical collision."""
from layout_engine.coordination_graph import coordinate

def solve(exact, cell):
    poly=dict(polygon=dict(exterior=[[0,0],[30,0],[30,30],[0,30]]))
    p=dict(layout_site=dict(units="m",boundary=poly,buildable_areas=[poly]))
    g=dict(nodes={"a":dict(group="wing"),"b":dict(group="wing"),"c":dict(group="back")},relations=[])
    offers={"wing":[dict(result=dict(status="verified",plan=dict(boxes={"a":[0,0,3,7],"b":[3,0,8,3]})),graph=dict(relations=[]),ports={})]}
    sizes={"c":dict(area=3,cap=100,short=1,aspect=6)}
    return coordinate(p,g,sizes,offers,exact=exact,retain=dict(wing=[20,20,100,90,0],c=cell),budget=0.3)

def test_envelope_is_not_a_physical_collision():
    assert solve(False,[50,50,80,80])["status"]=="INFEASIBLE"
    q=solve(True,[50,50,80,80])
    assert q["status"]=="OPTIMAL" and q["boxes"]["c"]==[5,5,8,8]

def test_actual_overlap_still_rejected():
    assert solve(True,[49,50,80,80])["status"]=="INFEASIBLE"
