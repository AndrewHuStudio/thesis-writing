from layout_engine.coordination_graph import coordinate
from layout_engine.fit_detail import cuts
def test_exact_wall_contact_without_inferred_door():
    poly=dict(exterior=[[0,0],[20,0],[20,10],[0,10]])
    p=dict(layout_site=dict(units="m",boundary=dict(polygon=poly),buildable_areas=[dict(polygon=poly)]))
    g=dict(nodes={"a":dict(group="back"),"b":dict(group="back")},relations=[dict(id="required_wall",a="a",b="b",type="wall",level="must",width=1.2,roles=[])])
    sizes={k:dict(area=4,cap=30,short=1.5)for k in ("a","b")}
    def run(y):
        return coordinate(p,g,sizes,{},exact=True,retain={"a":[10,10,40,40],"b":[40,y,70,y+30]},
                          budget=.3,diagnose_contacts=True)
    q=run(28);assert q["status"]=="OPTIMAL" and cuts(g,q)==[]
    q=run(29);assert q["status"]=="INFEASIBLE"
    assert [e["id"]for e in q["assumption_diagnostic"]["core"]]==["required_wall"]
