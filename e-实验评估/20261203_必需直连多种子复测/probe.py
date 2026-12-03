"""For persistent failures, send each of the four original candidates to the same search."""
import argparse
import importlib
from pathlib import Path
from unittest.mock import patch

from sweep import HERE, SEEDS, generate, read, save
from agents.generation import generation
from integrations.models import infer
from integrations.resources import read_vocabulary


def force_candidate(seed, index, expected):
    def choose(model, inputs, candidates):
        assert candidates == 4
        boxes, selected = generate(model, inputs, candidates=1, seed=seed+index)
        assert selected["constraint_scores"][0] == expected["constraint_scores"][index]
        return boxes, dict(expected, selected_candidate=index)
    return choose


def probe():
    predictor = importlib.import_module("boundary_layout.predict")
    vocab = read_vocabulary()
    rows = []
    for seed in SEEDS:
        b, c = (read(HERE/tag/f"{seed}.json") for tag in ("jiaxing","jiaxing_rerank"))
        if b["layout"] is not None or c["layout"] is not None:
            continue
        original = b["prediction"]["candidate_selection"]
        for index in range(original["candidates"]):
            with patch.object(predictor, "generate", force_candidate(seed, index, original)):
                pred = infer(b["boundary"], b["program"], vocab, access_scores=b["prediction"]["access_scores"])
            state = dict(boundary=b["boundary"], program=b["program"], advice=b["advice"], prediction=pred)
            output = generation(state, emit=lambda *_args, **_kwargs: None)
            for report in (b,c):
                if report["prediction"]["candidate_selection"]["selected_candidate"] == index:
                    assert report["prediction"]["layout_boxes_local_m"] == pred["layout_boxes_local_m"]
                    assert output["attempts"] == report["attempts"]
            rows.append(dict(seed=seed, index=index, passed="layout" in output, attempts=output["attempts"],
                             boxes_local_m=pred["layout_boxes_local_m"]))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE/"持续失败种子的全部候选.json")
    args = parser.parse_args()
    rows = probe()
    save(args.output, rows)
    print([(r["seed"], r["index"], r["passed"], len(r["attempts"])) for r in rows])
