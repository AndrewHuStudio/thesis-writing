"""A waiting area receives actual traffic fronts, not just mirrored rectangles."""
from copy import deepcopy

from layout_engine.front_options import inventory, regional_choices


def test_offers_keep_room_paths_and_reserve_post_clearance_without_changing_inputs():
    rooms = ["a", "b", "c", "d"]
    nodes = {k:dict(group="pod", name=k, kind="room", transit=False) for k in rooms}
    nodes["hall"] = dict(group="pod", name="hall", kind="traffic", transit=True)
    nodes["wait"] = dict(group="shared", name="wait", kind="waiting", transit=True)
    link = dict(level="must", roles=["patient"], source="design", basis="independent direct access")
    edges = [link | dict(id=k,a="hall",b=k,type="door",width=1.1) for k in rooms]
    edges.append(link | dict(id="branch",a="wait",b="hall",type="open",width=1.8))
    graph = dict(version="traffic/1", nodes=nodes, relations=edges)
    sizes = {k:dict(area=15, cap=21, short=2.95, programme_target=17) for k in rooms}
    sizes["hall"] = dict(area=22.77, short=3, cap=40.986, aspect=20)
    frozen = deepcopy((graph, sizes))
    options = inventory(graph,sizes,"pod",dict(solver_mode="site-capacity/1",stretch=1,seed=17,local=.12))
    valid = [i for i,opt in enumerate(options) if opt["result"]["status"]=="verified"]
    choices = regional_choices(options, valid, sizes, 7.8, 0)
    assert len(choices)==2
    face_counts = set()
    for i in choices:
        result = options[i]["result"]
        assert set(result["plan"]["boxes"])==set(rooms)|{"hall"}
        assert {d["id"] for d in result["plan"]["doors"]}==set(rooms)|{"branch"}
        x,y,u,v = result["plan"]["boxes"]["hall"]
        assert min(u-x,v-y) - .36 >= 3 - 1e-6
        face_counts.add(len({result["check"]["faces"][k] for k in rooms}))
    assert len(face_counts)==2
    assert (graph, sizes)==frozen
