"""Known walkable platforms survive projection; geometric voids are not doors."""
from tools.group_brief import forecast

def test_only_design_semantics_pass_through(monkeypatch):
    from tools import medigraph
    monkeypatch.setenv("MEDIPLAN_ACCESS_PACKAGE","hierarchical-165-47/1")
    seen=[]
    def inference(request, model, budget, *, package):
        assert package == "hierarchical-165-47/1"
        assert model == "GCN"
        seen.append(request)
        return dict(model=model,candidates=[])
    monkeypatch.setattr(medigraph,"_hierarchical",inference)
    rooms={
       "platform":dict(kind="service",name="景观平台",scope="shared_public_service",zone="Z01",level="open_space",walkable=True,coordinates=[9,9],doors=["unknown"]),
       "consult":dict(kind="consultation",name="诊室"),
       "upper_void":dict(kind="landscape",name="中庭挑空",walkable=False,polygon=[[0,0],[5,5]]),
    }
    receipt=forecast(rooms,model="GCN")
    assert receipt["feature_protocol"] == "hierarchical-165-47/1"
    assert receipt["excluded_nonphysical_ids"]==["upper_void"]
    assert {x["id"]for x in seen[0]["spaces"]}=={"platform","consult"}
    platform=next(x for x in seen[0]["spaces"]if x["id"]=="platform")
    assert platform["semantics"]["type"]=="service" and platform["semantics"]["level"]=="open_space"
    assert set(platform)=={"id","name","semantics"}
    assert "doors" not in str(seen[0]) and "coordinates" not in str(seen[0])
