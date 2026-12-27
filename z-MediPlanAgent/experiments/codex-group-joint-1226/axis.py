"""Necessary common-front bound for a FIXED set of measured regional offers."""
from collections import defaultdict
import json

from baseline import ROOT, save, replay
from layout_engine.coordination_graph import rotations
from layout_engine.orthogonal import FACES


def load(arm):
    meta = json.loads((ROOT / f"checkpoints/study-{arm}-193-new.json").read_bytes())
    receipt = json.loads((replay.ACCEPTANCE / meta["receipt"]).read_bytes())
    return receipt["study"]["geometry_trial"]["search"]["events"][0]["position"]["partition"]


def barrier(cells, faces, ends):
    """Check continuous material between contacts, not bounding rectangle overlap."""
    if len(set(faces.values())) != 1:
        return
    i = next(iter(faces.values()))
    j = 1-i%2
    a, b = (cells[k] for k in ends)
    if a[i] != b[i]:
        return
    plane = a[i]
    side = [(v[j],v[j+2]) for v in cells.values() if v[i] == plane]
    lo,hi = min(a[j],b[j]),max(a[j+2],b[j+2])
    edge = lo
    for u,v in sorted(side):
        if u <= edge:
            edge = max(edge,v)
    if edge < hi:
        return
    return dict(face=FACES[i],axis_dm=plane,occupied_dm=[lo,hi],
                terminal_dm=[[a[j],a[j+2]],[b[j],b[j+2]]])


def proof(part):
    constraints = defaultdict(list)
    rows = {}
    ports = part["port_compatibility"]
    for region in part["local"]:
        w,key = region["witness"],region["region"]
        if w.get("mode") != "joint" or not region["offer"]:
            continue
        h = w["topology"]
        ends = [h["wait"],h["work"]]
        options = [q for q in w["candidates"] if q["result"]["accepted"]]
        assert len(options)==len(ports["joint_slots"][key])
        readings = []
        for slot, q in enumerate(options):
            data = dict(ports=ports["joint_slots"][key][slot],
                        result=dict(plan=dict(boxes={k:q["cp"]["boxes"][k] for k in
                                    region["offer"]["result"]["plan"]["boxes"]})))
            for i,(cells, faces) in enumerate(rotations(data)):
                if 8*slot+i in ports["domains"][key]:
                    readings.append(barrier(cells,faces,ends))
        assert readings and len(readings)==len(ports["domains"][key])
        pair = (h["patient"],h["staff"])
        rows[key] = dict(hosts=pair, endpoints=ends, service=h["feedback"]["service"],
                         measured=readings, contacts=list(region["offer"]["ports"]))
        if all(readings):
            constraints[pair].append(key)
    conflicts = [dict(hosts=pair,regions=ids,above_limit=len(ids)-2)
                 for pair,ids in constraints.items() if len(ids)>2]
    return dict(orientations=rows,conflicts=conflicts,
                scope="Only these macro offers and the two unsplit, disjoint rectangular receivers. "
                      "No infeasibility inference for the brief, other shapes or the other turn.")


if __name__ == "__main__":
    result = proof(load("joint"))
    print(result["conflicts"])
    assert {tuple(c["hosts"]):c["above_limit"] for c in result["conflicts"]} == {
        ("east","staff_node"):1, ("hall","staff_node"):2}
    save("checkpoints/04.json",result)
