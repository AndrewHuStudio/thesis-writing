from copy import deepcopy
import pytest
from core.tools import ToolError
from tools.commission_contract import normalize_context,compile_project,program,organize,study

def context(mode):
    land=dict(polygon=dict(exterior=[[0,0],[40,0],[40,40],[0,40]]))
    site=dict(units="m",boundary=land,buildable_areas=[land],entrance_anchors=[
        dict(id="a",role="patient",point=[10,0],primary=True),
        dict(id="b",role="patient",point=[40,10],groups=["ENT"]),
        dict(id="c",role="staff",point=[0,10]),
        dict(id="d",role="logistics",point=[10,40]),
        dict(id="e",role="waste",point=[40,30])])
    return normalize_context(dict(project=dict(layout_site=site),source="test source",mode=mode,schedule=[
        dict(key="s1",group="GP",kind="consultation",name="诊室",count=2),
        dict(key="s2",group="ENT",kind="hall",name="耳鼻喉候诊",count=1,minimum_seats=12),
        dict(key="v",group="ENT",kind="landscape",name="挑空",count=1,walkable=False)]))

@pytest.mark.parametrize("mode",["detailed","demand-derived"])
def test_explicit_role_contract_preserves_rooms_and_all_gates(monkeypatch,mode):
    monkeypatch.setenv("MEDIPLAN_ACCESS_MODEL","none")
    p=context(mode)["project"];c=compile_project(p)
    assert len(c["rooms"])==3 and len(c["entrances"])==5 and c["beds"] is None and c["peak_hour"] is None
    assert all(r.get("planning_basis") and r["area"] for r in c["rooms"].values())
    assert len(c["destination_obligations"])==3
    assert len(c["geometry_only"])==1 and "v:01" not in c["rooms"]
    data={"project":(1,p)}
    read=lambda keys:{k:data.get(k,(0,None)) for k in keys}
    b=program(dict(project_revision=1,contract_sha256=c["source_contract_sha256"],decision="exact"),read)
    assert b["prediction"]["status"]=="disabled"
    data["design_brief"]=(1,b)
    a=dict(brief_revision=1,decision="public route",nodes=[dict(id=k,role=role)for k,role in [("root","patient"),("secondary","patient"),("staff","staff"),("supply","logistics"),("dirty","waste")]],
        groups=dict(GP="root",ENT="secondary"),public_links=[["root","secondary"]],
        entrances=dict(a="root",b="secondary",c="staff",d="supply",e="dirty"),review=[])
    for broken in (a|dict(entrances={k:v for k,v in a["entrances"].items()if k!="b"}),a|dict(entrances=a["entrances"]|{"b":"dirty"}),a|dict(groups=dict(GP="root",ENT="root"))):
        with pytest.raises(ToolError):organize(broken,read)
    o=organize(a,read);data["ground_organization"]=(1,o)
    assert set(o["intent"]["gates"])==set("abcde")
    assert o["intent"]["gates"]["b"]["groups"]==["ENT"]
    result=study(dict(organization_revision=1,decision="preflight"),read)
    assert result["trials"][0]["errors"]==["clinical_route_validation","role_id_geometry_compiler"]
    assert "plan" not in result["trials"][0]

def test_geometry_ingress_uses_physical_ids_not_fixed_names():
    from tools.traffic_intent import decode_graph
    p=context("detailed")["project"];c=compile_project(p)
    p["rooms"]={k:dict(name=r["name"],area=r["area"],cap=r["max_area"],short=r["mindim"])for k,r in c["rooms"].items()}
    p["brief"]={"lobby":10}
    groups=[dict(id="pod",rooms=" ".join(p["rooms"]),waiting="s2:01",through="s2:01",distribution="")]
    hubs=[dict(id=id,group="public"if role=="patient"else "back",name=id,minimum=12,maximum=80,short=3)for id,role in [("root","patient"),("secondary","patient"),("staff","staff"),("supply","logistics"),("dirty","waste")]]
    a=dict(groups=groups,hubs=hubs,links=[dict(id="public_link",a="root",targets="secondary",mode="open",basis="public organization")],
           entrances=[dict(gate=k,node=n)for k,n in zip("abcde",["root","secondary","staff","supply","dirty"])])
    g,s=decode_graph(a,p)
    edges={e["b"][1:]:e for e in g["relations"]if e["type"]=="interface"}
    assert set(edges)==set("abcde") and edges["a"]["primary"] and edges["a"]["width"]==3
    assert edges["b"]["entrance_role"]=="patient" and edges["b"]["width"]==1.6
    assert edges["d"]["entrance_role"]=="logistics" and "logistics"in edges["d"]["roles"]
    assert edges["e"]["entrance_role"]=="waste" and "waste"in edges["e"]["roles"]
    a["entrances"][1]["node"]="dirty"
    with pytest.raises(ToolError):decode_graph(a,p)
