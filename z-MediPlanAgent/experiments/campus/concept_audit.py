"""Read-only independent measurements and paired comparisons for the recorded batch."""

import json
from itertools import combinations
from core.workspace import ACCEPTANCE
from .concept_metrics import summary, contrast
from .run import frozen
from tools.floor_input import checked_graph
from layout_engine.validation import measure


def load(p):
    return json.loads(p.read_bytes())


def plans(batch):
    matrix = batch / "matrix"
    for key in ("B23", "B53", "C23", "C53"):
        src = ACCEPTANCE / "03a-1223"
        base = load(src / (key[0] + ".json"))
        trial = load(src / "matrix" / key / "result.json")
        yield key, dict(
            intent=dict(version="traffic/1", graph=base["graph"], sizes=base["sizes"], internal=base["internal"]),
            plan=trial["plan"],
            concept=None,
        )
    for folder in sorted(f for f in matrix.iterdir() if f.is_dir()):
        result = load(folder / "result.json")
        data = load(folder / "input.json")["data"]
        assert data["brief"]["problem"] == frozen("M")
        for i, item in enumerate(result.get("candidates", [])):
            intent = item["intent"] | dict(concept=data["concept"])
            assert checked_graph(data["brief"], intent["graph"], intent["sizes"]) == intent["graph"]
            measured = measure(frozen("M"), intent, item["plan"])
            assert not measured["errors"] and measured["plan_id"] == item["check"]["plan_id"]
            event = load(folder / f'trial-{item["phase"]}-{item["turn"]}.json')
            assert event["errors"] == [] and event["selected"] == item["selected"]
            yield folder.name + chr(97 + i), dict(
                intent=intent,
                plan=item["plan"],
                concept=data["concept"],
                phase=item["phase"],
                turn=item["turn"],
                choices=item["selected"],
            )


def audit(root):
    facts = {}
    for k, d in plans(root):
        m = summary(d["intent"], d["plan"], d["concept"])
        print(
            k,
            m["plan_id"][:12],
            m["depth"]["D02"],
            m["shared"],
            m["posts"]["count"],
            m["room_aspect"],
            m["public"]["hall"]["ratio"],
            flush=True,
        )
        facts[k] = m
    pairs = {a + "-" + b: contrast(facts[a], facts[b]) for a, b in combinations(facts, 2)}
    return dict(facts=facts, pairs=pairs)


if __name__ == "__main__":
    import sys

    root = ACCEPTANCE / sys.argv[1]
    result = audit(root)
    with (root / sys.argv[2]).open("x", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
