"""Paired 02E repair for opposing walls when a receiver touches two sides."""
from copy import deepcopy
from itertools import permutations
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from shapely import LineString

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.store import Store
from core.workspace import TEMP
from experiments.layout02c import candidate_receipt,copy_db
from experiments.layout02e_use import evidence, fit_rooms
from experiments.layout_evidence import C, shape, read, save
from tools.layout_geometry.audit import fingerprint


def opposite(plan, kinds):
    result = deepcopy(plan)
    rooms = {s["id"]:shape(s) for s in plan["spaces"]}
    _, original = fit_rooms(plan,kinds,False)
    for k, witness in original.items():
        if witness:
            continue
        indices = [i for i,d in enumerate(plan["openings"]) if k in (d["from_id"],d["to_id"])]
        if len(indices)!=2:
            continue
        x,y,u,v = rooms[k].bounds
        for order in permutations(indices):
            candidate = deepcopy(result)
            segments = []
            for idx,level in zip(order,(y,v)):
                d = candidate["openings"][idx]
                other = d["from_id"] if d["to_id"]==k else d["to_id"]
                edge = LineString([(x,level),(u,level)]) & rooms[other].boundary
                if edge.geom_type!="LineString" or edge.length < 1.3:
                    break
                segments.append(edge.bounds)
            if len(segments)!=2:
                continue
            lo = max(t[0] for t in segments)+.05
            hi = min(t[2] for t in segments)-1.25
            if hi < lo-1e-6:
                continue
            for left in (lo,hi):
                for idx,level in zip(order,(y,v)):
                    candidate["openings"][idx]["segment"] = [[round(left,4),level],[round(left+1.2,4),level]]
                if fit_rooms(candidate,kinds,False)[1][k]:
                    result = candidate
                    break
            if fit_rooms(result,kinds,False)[1][k]:
                break
    return result


def main(root):
    src = root/"checks/formal17/turn0/end/2029"
    runs = read(src/"result.json")
    inp = read(root/"main/formal17/inputs.json")
    kinds = {v["id"]:v["semantics"]["type"] for v in inp["spatial_topology"]["instances"]}
    assert fingerprint(inp)==runs["input_hash"]
    summary = []
    with TemporaryDirectory(dir=TEMP) as tmp:
        db = Path(tmp)/"copy.sqlite3"
        copy_db(C/"optimization-17/formal17/source.sqlite3",db)
        store = Store(db)
        for item in runs["attempts"]:
            if "layout" not in item:
                continue
            old = item["layout"]
            new = opposite(old,kinds)
            assert new["spaces"]==old["spaces"]
            changes = []
            for a,b in zip(old["openings"], new["openings"],strict=True):
                assert a | {"segment":b["segment"]} == b
                if a!=b:
                    changes.append(b["id"])
            for label,layout in (("original",old),("repaired",new)):
                dest = root/"corner"/str(item["variant"])/label
                dest.mkdir(parents=True,exist_ok=False)
                info = dict(source=fingerprint(old),status=label,strategy=runs["strategy"],
                            input_hash=runs["input_hash"],changed=changes if label=="repaired" else [])
                candidate_receipt(dest,store,layout,info)
                assert info["geometry"]=="passed"
                row,detail = evidence(layout,read(dest/"audit.json"))
                save(dest/"usage.json",detail)
                assert row["blocked"]==0
                summary.append(row | dict(case=dest.relative_to(root).as_posix(),changed=info["changed"]))
    save(root/"corner/results.json",summary)


if __name__=="__main__":
    main(Path(sys.argv[1]))
