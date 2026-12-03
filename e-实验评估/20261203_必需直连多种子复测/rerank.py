"""Paired diagnostic: use confirmed room pairs only when selecting among the original four candidates."""
import argparse
from itertools import combinations
from pathlib import Path

from shapely.geometry import Polygon, box

from sweep import HERE, SEEDS, generate, read, run
from domain.layout import shared_door


def selector(state, seed):
    rooms = state["program"]["rooms"]
    pairs = state["program"]["required_connections"]
    door = state["program"]["door_width_m"]
    xmin, ymin, xmax, ymax = Polygon(state["boundary"]["local_ring"]).bounds
    span = max(xmax - xmin, ymax - ymin)

    def choose(model, inputs, candidates):
        predictions, rows, ranks = [], [], []
        for i in range(candidates):
            prediction, info = generate(model, inputs, candidates=1, seed=seed+i)
            predictions.append(prediction)
            shapes = {}
            for room, row in zip(rooms, prediction.cpu().tolist(), strict=True):
                x, y, w, h = row
                shapes[room["id"]] = box((x-w/2)*span+xmin, (y-h/2)*span+ymin,
                                         (x+w/2)*span+xmin, (y+h/2)*span+ymin)
            gaps, overlaps, ready = [], [], 0
            for left, right in pairs:
                a, b = shapes[left], shapes[right]
                gaps.append(a.distance(b))
                overlap = a.intersection(b).area
                overlaps.append(overlap)
                if overlap <= 1e-7 and shared_door(a, b, door):
                    ready += 1
            original_score = info["constraint_scores"][0]
            overlapping_pairs = sum(overlap > 1e-7 for overlap in overlaps)
            ranks.append((-ready, overlapping_pairs, sum(gaps), original_score, i))
            rows.append(dict(index=i, seed=seed+i, ready=ready, overlapping_required_pairs=overlapping_pairs,
                             sum_required_gaps_m=sum(gaps), original_score=original_score,
                             all_room_overlap_m2=sum(a.intersection(b).area for a,b in combinations(shapes.values(), 2))))
        chosen = min(ranks)[-1]
        return predictions[chosen], dict(candidates=candidates, seed=seed, selected_candidate=chosen,
            constraint_scores=[r["original_score"] for r in rows], selection_uses_reference_layout=False,
            candidate_diagnostics=rows)

    return choose


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("pediatrics", "jiaxing"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--seeds", nargs="+", type=int, default=SEEDS)
    args = parser.parse_args()
    failures = sum(read(HERE / args.case / f"{seed}.json")["status"] == "no_layout_found" for seed in SEEDS)
    if failures < 2:
        raise ValueError("The baseline did not exhaust its retries for two or more seed groups")
    run(args.case, args.output, args.seeds, selector)
