"""Replay each search failure and inspect the retained partial placements at the exact stop."""
import argparse
from pathlib import Path

from sweep import SEEDS, read, save
from domain.geometry import EPS
from domain.inputs import DesignError
from domain.layout import generate_layout, place_rooms, shared_door


def clashes(bounds, other):
    a,b,c,d = bounds
    x,y,u,v = other
    return max(0, min(c,u)-max(a,x)) * max(0, min(d,v)-max(b,y)) > EPS


def stop_evidence(f):
    rid = f["room_id"]
    pending = f["required"]
    supports = {neighbour for pair in pending if rid in pair for neighbour in pair if neighbour != rid}
    prior = set(f["beam"][0][1])
    neighbours = sorted(supports & prior)
    tested, clear, viable = 0, 0, 0
    individual = {key: 0 for key in neighbours}
    placed_pairs = sorted(pair for pair in pending if set(pair) <= prior)
    for _, placed in f["beam"]:
        assert set(placed) == prior
        assert all(shared_door(placed[a][0], placed[b][0], f["door_width"]) for a,b in placed_pairs)
        occupied = [entry[0].bounds for entry in placed.values()]
        for _, bounds, option in f["candidates"]:
            tested += 1
            if any(clashes(bounds, other) for other in occupied):
                continue
            clear += 1
            supported = [key for key in neighbours if shared_door(option[0], placed[key][0], f["door_width"])]
            for key in supported:
                individual[key] += 1
            viable += len(supported) == len(neighbours)
    assert viable == 0
    return dict(stopped_room=rid, earlier_rooms=sorted(prior), required_neighbours_already_placed=neighbours,
                retained_partial_layouts=len(f["beam"]), room_candidate_count=len(f["candidates"]),
                tested_combinations=tested, nonoverlap_combinations=clear, supported_counts=individual,
                already_supported_pairs_in_partials=placed_pairs, feasible_combinations=viable,
                cause="no_corridor_fronting_option" if not f["candidates"] else
                      "no_unoccupied_position" if clear == 0 else "required_door_unavailable")


def replay(report, attempt):
    expected = attempt["issues"][0]
    assert expected["code"] == "search_failed"
    try:
        generate_layout(report["boundary"], report["program"], report["prediction"], report["advice"], attempt["attempt"]-1)
    except DesignError as exc:
        assert str(exc) == expected["detail"]
        tb = exc.__traceback__
        while tb:
            if tb.tb_frame.f_code is place_rooms.__code__:
                return stop_evidence(tb.tb_frame.f_locals)
            tb = tb.tb_next
        raise
    raise AssertionError("Reported search failure did not reproduce")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    evidence = []
    for seed in SEEDS:
        report = read(args.folder / f"{seed}.json")
        for attempt in report["attempts"]:
            if not attempt["passed"]:
                evidence.append(dict(seed=seed, attempt=attempt["attempt"], **replay(report, attempt)))
    save(args.folder / "failure_evidence.json", evidence)
    print(args.folder.name, len(evidence), "failed attempts reproduced")
