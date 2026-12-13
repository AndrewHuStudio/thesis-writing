"""Re-audit primary and diagnostic families, and measure earlier 02D layouts unchanged."""
from collections import Counter
import csv
from functools import cache
from pathlib import Path
import sys

from shapely import box, LineString, union_all

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.workspace import ACCEPTANCE
from experiments.layout02d_verify import reference
from experiments.layout02e import budget_limits, merge_parts
from experiments.layout02e_use import evidence
from experiments.layout_evidence import read, save, shape
from tools.layout_geometry.audit import fingerprint

D = ACCEPTANCE/"layout02d-20261213"


def verify_geometry(layout,audit,info,n,legacy=False):
    inp,preflight,graph,domain = reference(n)
    assert audit["status"] == info["geometry"] == "passed"
    assert audit["layout"]["sha256"] == info["geometry_sha256"] == fingerprint(layout)
    assert all(layout[k] == inp[k] for k in ("site","brief_revision","topology_revision"))
    assert {frozenset((d["from_id"],d["to_id"])) for d in layout["openings"] if d["to_id"]} == {
        frozenset(edge) for edge in graph.edges}
    assert all(abs(LineString(d["segment"]).length-1.2)<1e-6 for d in layout["openings"])
    assert all(d["status"]=="valid" for d in audit["openings"])
    assert all(a["status"]==("realized" if a["kind"]=="access" else "no_valid_opening")
               for a in audit["access"])
    assert all(r["status"]=="realized" for r in audit["circulation"]+audit["via"])
    assert not any(t["missing_ids"] for t in audit["entrances"]["assignments"])
    rooms = {s["id"]:shape(s) for s in layout["spaces"]}
    assert set(rooms)==set(graph)
    footprint = union_all(list(rooms.values()))
    assert abs(footprint.area-sum(t.area for t in rooms.values())) < 1e-6
    assert (footprint-union_all([shape(z) for z in inp["site"]["buildable_areas"]])).area < 1e-6
    for d in audit["openings"]:
        if d["to_id"] is None:
            assert (LineString(d["approach"]["points_m"]) & footprint).length < 1e-6
    if legacy:
        return
    assert not footprint.interiors
    selected = info["attempts"][info["selected"]]
    assert selected["layout"] == layout
    composites = selected["parts_mm"]
    for k,room in rooms.items():
        x,y,u,v = room.bounds
        if k in composites:
            rebuilt = merge_parts([box(*p) for p in composites[k]])
            from shapely.affinity import scale
            assert room.equals(scale(rebuilt,.001,.001,origin=(0,0)))
            low,high = budget_limits(preflight["domains"][k][0],graph.degree[k])
            assert low <= room.area <= high
        else:
            assert room.equals(room.envelope) and (u-x,v-y) in domain[k]


@cache
def measured(digest, first):
    return evidence(read(first/"floor_layout.json"),read(first/"audit.json"))


def main(root):
    rows, first_path = [], {}
    attempts, counts = Counter(), Counter()
    records = [p.parent for b in ("main","checks") for p in sorted((root/b).glob("formal*/*/*/*/result.json"))]
    legacy = [D/f"eight/formal{n}/{m}/2029" for n in (17,21) for m in "ABC"]
    legacy.extend([D/f"eight/formal{n}/C/2029/offset" for n in (17,21)])
    legacy.extend([D/"return/straight8", D/"return/fold8", D/"guard/fold8"])
    for n in (17,21,35):
        inp, preflight, _, _ = reference(n)
        folder = root/f"main/formal{n}"
        assert read(folder/"inputs.json")==inp
        assert fingerprint(read(folder/"preflight.json")) == fingerprint(preflight)
        if n==35:
            assert len(preflight["K33"])==4 and not list(folder.rglob("floor_layout.json"))
    for p in records + legacy:
        old = p in legacy
        info = read(p/"result.json")
        sign = p.relative_to(D if old else root).as_posix()
        item = dict(run=sign, status=info["status"], legacy=old)
        rows.append(item)
        if not old:
            n = int(p.parents[2].name[6:])
            item.update(case=n, mode=p.parent.name, form=p.parents[1].name, seed=int(p.name),
                        seconds=info["generation_wall_s"], min_rear=info.get("work_minimum_m2"))
            assert info["input_hash"]==reference(n)[1]["input_hash"]
            assert info["strategy"]["seed"]==int(p.name)
            assert info["strategy"]["workers"]==8 and info["strategy"]["seconds"]==30
            counts[(sign.split("/")[0],info["status"])] += 1
            attempts.update(t["status"] for t in info["attempts"])
        if info.get("geometry")!="passed":
            assert info["status"] in ("restricted_infeasible","no_candidate")
            continue
        layout, audit = read(p/"floor_layout.json"), read(p/"audit.json")
        n = len(layout["spaces"])
        verify_geometry(layout,audit,info,n,old)
        digest = fingerprint(layout)
        m = info["metrics"]
        stats, data = measured(digest,first_path.setdefault(digest,p))
        if not old:
            save(p/"usage.json",data)
            assert info["attempts"][info["selected"]]["absolute_error"]==stats["E"]
            if info["attempts"][info["selected"]]["usage"]:
                assert stats["fit"]==3
            if info["mode"]=="cap":
                assert m["corridor_m2"] <= (99 if n==17 else 90)
        staff = "topology:work_link:1" if n==17 else "brief:staff_hall:1"
        shared = next((v["shared_path_m"] for v in m["flow_contacts"]
                       if set(v["kinds"])=={"clean_supply","soiled_material"}),None)
        item.update(stats,case=n, hash=digest,selected=info.get("selected"),area=m["occupied_m2"],
                    gap=m["courtyard_holes_m2"],traffic=m["corridor_m2"],hall=m["waiting_area_m2"],
                    work=next(s["area_m2"] for s in audit["spaces"] if s["id"]==staff),
                    groups=m["continuous_group_count"],direct=m["approved_access_realized"],shared=shared,
                    patient=m["flows"]["patient"]["mean_m"],p90=m["flows"]["patient"]["p90_m"],
                    staff=m["flows"]["staff"]["mean_m"],coverage=stats["band"]/m["corridor_m2"])
    save(root/"metrics.json",rows)
    with (root/"metrics.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        writer = csv.DictWriter(fp,fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)
    summary = dict(records=len(records),by_status={"/".join(k):v for k,v in counts.items()},
                   branches=attempts,prior=len(legacy),geometry=sum("hash" in row for row in rows),
                   blocked=[row["run"] for row in rows if row.get("blocked")], inputs={
                       n:reference(n)[1]["input_hash"] for n in (17,21,35)})
    assert len(records)==66 and len(set(v["run"] for v in rows))==len(rows)
    save(root/"verification.json",summary)
    print(summary)


if __name__=="__main__":
    main(Path(sys.argv[1]))
