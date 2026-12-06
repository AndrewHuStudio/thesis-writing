"""Replay the twelve recorded Jiaxing seeds with production candidate fallback."""
from functools import partial
import json
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BACKEND = ROOT / "s-门诊平面生成系统/backend"
PREVIOUS = HERE.parent / "20261203_必需直连多种子复测/jiaxing"
sys.path.insert(0, str(BACKEND))

from integrations.models import infer
from integrations.resources import read_vocabulary
from orchestration.generation_request import generation_input, generation_report
from orchestration.workflow import execute


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    config = read(PREVIOUS / "config.json")
    source = read(BACKEND / "examples/jiaxing_nuclear_medicine.json") | dict(compare_schemes=False)
    vocab = read_vocabulary()
    rows = []
    for seed in config["seeds"]:
        old = read(PREVIOUS / f"{seed}.json")
        state = generation_input(source, source["program"], vocab)
        with patch("agents.topology.infer", partial(infer, candidate_seed=seed)):
            state = execute(state, vocab, None, confirmed=True, emit=lambda event: None)
        result = generation_report(source, state)
        assert result["prediction"]["layout_boxes_local_m"] == old["prediction"]["layout_boxes_local_m"]
        assert result["prediction"]["models"] == old["prediction"]["models"]
        attempts = result["attempts"]
        for before, after in zip(old["attempts"], attempts, strict=False):
            assert all(after[k] == v for k, v in before.items())
        if result["layout"]:
            assert len(attempts[-1]["connection_checks"]) == 3
            assert all(row["passed"] for row in attempts[-1]["connection_checks"])
        rows.append(dict(seed=seed, original_success=bool(old["layout"]), success=bool(result["layout"]),
                         original_attempt_count=len(old["attempts"]), attempts=attempts))
        print(seed, bool(result["layout"]), len(attempts), flush=True)
    evidence = dict(config=config, models=result["prediction"]["models"], rows=rows)
    (HERE / "嘉兴12组复跑.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
