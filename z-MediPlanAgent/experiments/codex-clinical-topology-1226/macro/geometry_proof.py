"""Exact dm checks for these two failed receiver arrangements, not a floor solver."""
import json
from math import ceil
from itertools import product
from shapely import box, union_all
from regions import HERE, inputs, replay, rotations


def check(n):
    record = json.loads((HERE / f"region{n}.json").read_bytes())
    p, d = inputs(193)
    assert record["graph_hash"] == replay.digest(d["graph"])
    groups = record["offers"]
    branches = [u for u in groups if u.endswith(("_public_0", "_public_1"))]
    staff, = [u for u in groups if u.endswith("_staff")]
    assert [record["options"][k] for k in branches + [staff]] == [[3,5],[3,5],[5,12]]
    contacts = [e for e in record["contacts"] if e["id"] in record["sufficient"]]
    assert len(contacts) == 5
    work = next(e["b"] for e in contacts if e["a"] == "staff_node")
    waiting, = {e["a"] for e in contacts if e["type"] == "open"}
    assert d["graph"]["nodes"][waiting]["kind"] == "waiting"
    assert all(e["level"] == "must" and e["type"] in ("door","open") for e in contacts)
    def frontage(e):
        width = ceil(10*e.get("width", 1.8 if e["type"]=="open" else 1.1))
        return 2*(ceil(width/2)+3)
    assert all(frontage(e) == (18 if e["type"]=="door" else 24) for e in contacts)
    def poses(offer):
        return list(rotations(dict(ports=offer["ports"],result=dict(plan=dict(boxes=offer["boxes"])))))
    def same_face(k, room):
        turns = poses(groups[k][1])
        assert len(turns) == 8
        info = []
        links = [e for e in contacts if e["id"] in groups[k][1]["ports"]]
        peers = [e["a"] if e["b"] == room else e["b"] for e in links]
        assert len(peers) == len(set(peers)) and all(room in (e["a"],e["b"]) for e in links)
        for rects, faces in turns:
            side, = set(faces.values())
            j = 1 - side%2
            span = rects[room][j+2]-rects[room][j]
            # Different rectangles on one side have disjoint tangent intervals.
            # With three receivers, the middle one cannot overhang either end.
            if len(links) == 2:
                need = sum(map(frontage, links))
            else:
                assert len(links)==3 and all(frontage(e)==18 for e in links)
                need = 36 + min(ceil(10*d["sizes"][u]["short"]-1e-7)+2 for u in peers)
            assert need > span
            info.append(dict(face="WSEN"[side], available=span, necessary=need))
        return dict(unit=k, room=room, slot=record["options"][k][1], peers=peers, poses=info)

    conflicts = [same_face(staff,work)]
    # Normalize the entire configuration by the inverse pose of the staff group.
    # The only remaining work offer is slot 5, a filled 79 x 84 dm rectangle.
    blocks, wf = poses(groups[staff][0])[0]
    assert blocks[work] == [0,0,26,84]
    assert union_all([box(*v) for v in blocks.values()]).equals(box(0,0,79,84))
    entry, = [e for e in contacts if e["a"] == "staff_node"]
    assert wf[entry["id"]] == 0 and d["sizes"]["staff_node"]["short"] >= 2.4
    choices = []
    for unit in branches:
        door, = [e for e in contacts if e["a"]==work and e["id"] in groups[unit][0]["ports"]]
        link, = [e for e in contacts if e["a"]==waiting and e["id"] in groups[unit][0]["ports"]]
        corridor = door["b"]
        assert corridor == link["b"]
        conflicts.append(same_face(unit, corridor))
        sides = []
        for rects, faces in poses(groups[unit][0]):
            side = wf[door["id"]]
            if faces[door["id"]] != (side + 2) % 4:
                continue
            x, y, u, v = rects[corridor]
            assert side in (1,3) and u-x == 34 and faces[link["id"]] in (0,2)
            sides.append((side, faces[link["id"]]))
        assert len(sides) == 2
        choices.append(sides)
    # Staff contacts span 18 dm or more. Thus left endpoint of either branch
    # lies in [18-34,26-18]=[-16,8]. Waiting extends from below y=0 to above y=84.
    # On the east it starts inside the staff block. On the west its right edge
    # must be <= -26 to clear the staff entrance receiver reaching in from x=0.
    # Opposite choices require waiting's left >= 18 and its right <= 8.
    reasons = []
    for (sa,a),(sb,b) in product(*choices):
        assert {sa,sb} == {1,3}
        if a==b==2:
            assert 0 < 18 <= 42 < 79
            why = "waiting left in [18,42] intersects filled work group [0,79]"
        elif a==b==0:
            assert -16 > -26
            why = "waiting right in [-16,8] obstructs staff_node [-26,0] or work group"
        else:
            assert 18 > 8
            why = "waiting left >=18 exceeds right <=8"
        reasons.append(dict(waiting_side=["WSEN"[a],"WSEN"[b]], conflict=why))
    return dict(region=n,service=record["service"],seed=record["seed"],input_hash=record["input_hash"],
                unit="dm",scope="Only these verified local shape slots with all poses, not all graph realizations",
                contacts=record["sufficient"], same_face=conflicts,
                remaining=dict(slots=[3,3,5], units=branches+[staff], normalized_staff=blocks,
                               longitudinal_waiting_span="covers y=0..84", cases=reasons))


if __name__ == "__main__":
    path = HERE/"geometry-proof.json"
    if path.exists():
        raise FileExistsError(path)
    results = [check(n) for n in (24,25)]
    replay.save(path,results)
    for r in results:
        print(r["region"], r["service"], [(i["unit"], i["slot"], i["poses"][0]) for i in r["same_face"]],
              "remaining", r["remaining"]["cases"])
