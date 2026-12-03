"""Check every accepted room and mandatory opening against the actual room polygons."""
import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
from statistics import mean

from shapely.geometry import LineString, Polygon, box

from sweep import HERE, SEEDS, file_hash, read, save

TOL = 1e-6


def check_geometry(report, rings, doors):
    brief = report["program"]
    ids = {r["id"] for r in brief["rooms"]}
    assert set(rings) == ids | {"@corridor"}
    shapes = {rid: Polygon(points) for rid, points in rings.items()}
    assert all(shape.is_valid and shape.area > 0 for shape in shapes.values())
    assert all(r["min_area_m2"]-TOL <= shapes[r["id"]].area <= r["max_area_m2"]+TOL for r in brief["rooms"])
    frame = report["boundary"]
    site = Polygon([[o + x*u + y*v for o,u,v in zip(frame["origin"], frame["axis_x"], frame["axis_y"])]
                    for x,y in frame["local_ring"]])
    assert sum(x.intersection(y).area for x,y in combinations(shapes.values(), 2)) <= TOL
    assert sum(shape.difference(site).area for shape in shapes.values()) <= TOL
    observed = {}
    for door in doors:
        line = LineString(door)
        pair = tuple(sorted(rid for rid, shape in shapes.items() if shape.boundary.buffer(TOL).covers(line)))
        assert len(pair) == 2 and pair not in observed and abs(line.length-brief["door_width_m"]) <= TOL
        observed[pair] = line
    required = {tuple(pair) for pair in brief["required_connections"]} | {("@corridor", rid) for rid in ids}
    published = {tuple(sorted(d["pair"])): LineString(d["line"]) for d in report["layout"]["doors"]}
    assert required <= observed.keys() == published.keys()
    assert all(published[p].equals(line) for p,line in observed.items())
    return {" / ".join(pair): dict(width_m=observed[tuple(pair)].length, endpoints=list(observed[tuple(pair)].coords))
            for pair in brief["required_connections"]}


def summarize(folder):
    config = read(folder / "config.json")
    assert config["seeds"] == list(SEEDS)
    failure_rows = read(folder / "failure_evidence.json")
    stopped = Counter((row["cause"], row["stopped_room"], tuple(row["required_neighbours_already_placed"]))
                      for row in failure_rows)
    data, checksum_sets = [], {}
    for seed in SEEDS:
        report = read(folder / f"{seed}.json")
        pred, layout = report["prediction"], report["layout"]
        checksums = {key: model["sha256"] for key, model in pred["models"].items()}
        if checksum_sets:
            assert checksums == checksum_sets
        checksum_sets = checksums
        selection = pred["candidate_selection"]
        shapes = {rid: box(x-w/2,y-h/2,x+w/2,y+h/2) for rid,(x,y,w,h) in pred["layout_boxes_local_m"].items()}
        pairs = report["program"]["required_connections"]
        verified = None
        if layout is not None:
            assert report["attempts"][-1]["passed"] and report["status"] == "completed"
            verified = check_geometry(report, layout["rooms"] | {"@corridor": layout["corridor"]},
                                      [d["line"] for d in layout["doors"]])
        else:
            assert report["status"] == "no_layout_found" and len(report["attempts"]) == 2
        failures = [r for r in failure_rows if r["seed"] == seed]
        assert [r["attempt"] for r in failures] == [a["attempt"] for a in report["attempts"] if not a["passed"]]
        data.append(dict(seed=seed, candidate_index=selection["selected_candidate"],
             first_pass=report["attempts"][0]["passed"], completed=bool(layout), retries=len(report["attempts"])-1,
             initial_pair_gap_sum_m=sum(shapes[a].distance(shapes[b]) for a,b in pairs),
             initial_overlap_m2=sum(a.intersection(b).area for a,b in combinations(shapes.values(),2)),
             verified_required_doors=verified, stops=[r["stopped_room"] for r in failures]))
    first = sum(r["first_pass"] for r in data)
    passed = sum(r["completed"] for r in data)
    return dict(seed_groups=len(data), first_pass=first, passed_after_retry=passed-first,
                exhausted=len(data)-passed, passed=passed, total_retries=sum(r["retries"] for r in data),
                weights_sha256=checksum_sets, mean_initial_pair_gap_sum_m=mean(r["initial_pair_gap_sum_m"] for r in data),
                mean_initial_overlap_m2=mean(r["initial_overlap_m2"] for r in data),
                search_stops=[dict(cause=c, room=r, neighbours=n, attempts=count) for (c,r,n),count in stopped.items()],
                runs=data)


def paired(base, changed):
    gains, losses, different = [], [], []
    for row, other in zip(base["runs"], changed["runs"], strict=True):
        seed = row["seed"]
        b, c = (read(HERE / folder / f"{seed}.json") for folder in ("jiaxing", "jiaxing_rerank"))
        assert seed == other["seed"] and all(b[k] == c[k] for k in ("program","boundary","advice"))
        bp, cp = b["prediction"], c["prediction"]
        assert all(bp[k] == cp[k] for k in ("models", "access_scores", "brief_area_ranges_m2", "area_decoder"))
        bs, cs = bp["candidate_selection"], cp["candidate_selection"]
        assert all(bs[k] == cs[k] for k in ("seed","candidates","constraint_scores"))
        if row["candidate_index"] == other["candidate_index"]:
            assert bp["layout_boxes_local_m"] == cp["layout_boxes_local_m"] and b["attempts"] == c["attempts"]
        else:
            different.append(seed)
        if row["completed"] != other["completed"]:
            (gains if other["completed"] else losses).append(seed)
    return dict(changed_selection=different, gained=gains, lost=losses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE/"多种子结果.json")
    args = parser.parse_args()
    result = {tag: summarize(HERE/tag) for tag in ("pediatrics", "jiaxing", "jiaxing_rerank")}
    result["paired"] = paired(result["jiaxing"], result["jiaxing_rerank"])
    sample = HERE / "Rhino_10020"
    rhino = read(sample / "readback.json")
    report = read(HERE / "jiaxing_rerank/10020.json")
    assert rhino["units"] == "Meters"
    assert set(rhino["room_areas_m2"]) == set(report["layout"]["rooms"])
    assert all(abs(Polygon(rhino["rings"][rid]).area - area) <= TOL for rid,area in rhino["room_areas_m2"].items())
    result["rhino_10020"] = dict(version=rhino["rhino"], units=rhino["units"],
        room_count=len(rhino["room_areas_m2"]), total_doors=len(rhino["door_curves"]),
        required_doors=check_geometry(report, rhino["rings"], rhino["door_curves"]),
        file_sha256=file_hash(sample / "嘉兴核医学_10020.3dm"))
    save(args.output, result)
