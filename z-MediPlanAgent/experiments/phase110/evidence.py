"""Read sealed design runs and compare the same ordered tasks offline."""

import json
from itertools import combinations
from pathlib import Path

import networkx as nx

from core.store import Store
from tools.group_design import handoff
from layout_engine import solve, measure
from layout_engine.structure import network
from layout_engine.validation import fingerprint
from experiments.phase19.records import events
from experiments.phase20.analysis import compare, reconstruct
from experiments.phase20.atlas import inputs as prior
from experiments.circulation.analysis import measure as offline
from .run import HOME, GOAL, read, frozen

DEST = Path(__file__).resolve().parents[3] / "docs/phase1.10"
SOURCE = Path(__file__).with_name("B.json")
LABELS = ("D04", "D05", "D06")
TITLES = ("两科候诊直接接诊室", "候诊与诊疗分组，多点连通", "独立候诊室与药房直通")


def history(label):
    old = label.startswith("C")
    stage = (HOME.parent / "phase20" if old else HOME) / label
    cfg = read(stage / "run.json")
    assert cfg["goal"] == [GOAL, "--task-steps", "110"]
    assert read(stage / "seed.json")["project"] == read(SOURCE)
    result = read(stage / "result.json")
    assert result["status"] == "completed" and result["delivery"]["current"]
    log = events(stage)
    roles = ("lead", "analyst", "topology", "layout")
    assert not {e.get("agent") for e in log} - set(roles) - {None}
    tools = [e["receipt"] for e in log if e["kind"] == "tool_result"]
    assert {e["agent"] for e in log if e["kind"] == "tool_result" and e["receipt"]["ok"]} == set(roles)
    if not old:
        assert not any(
            "review" in e["tool"] or e["tool"] in ("measure_floor_layout", "inspect_ground_study")
            for e in tools
        )
    calls = [json.loads(line) for line in (stage / "usage.jsonl").read_bytes().splitlines()]
    t = read(stage / "timing.json")
    n = [sum(e["kind"] == "model_finished" and e["agent"] == r for e in log) for r in roles]
    assert sum(n) == len(calls) == t["requests"] and not t["missing"]
    assert t["total_tokens"] == sum(c["usage"]["total_tokens"] for c in calls)
    return dict(
        label=label,
        commit=cfg["commit"][:8],
        roles=n,
        delegated=sum(e["kind"] == "delegated" for e in log),
        reads=sum(e["tool"] in ("read_state", "read_artifact") and e["ok"] for e in tools),
        failures=sum(not e["ok"] for e in tools),
        seconds=t["seconds"],
        prompts=t["prompt_tokens"],
        output=t["completion_tokens"],
        model=cfg["model"],
    )


def capture(label):
    stage = HOME / label
    assert read(stage / "seal.json") == frozen(label)
    # Never initialize a writable Store on the sealed snapshot.
    db = Store(stage / "project.sqlite3")
    original = read(stage / "original.json")
    assert handoff(db) == original
    floor = original["floor"]
    program = db.read(["design_brief"])["design_brief"][1]
    d = floor["delivery"]
    candidates = db.read_revision("ground_study", d["study_revision"])[0]["trials"]
    trial = candidates[d["candidate"] - 1]
    assert not trial["errors"] and trial["plan"] == floor["plan"]
    p = read(SOURCE)
    changes = {
        k: r["area"] for k, r in program["problem"]["rooms"].items() if r["area"] != p["rooms"][k]["area"]
    }
    return dict(
        label=label,
        seats=program["waiting"],
        changes=changes,
        intent=floor["intent"],
        control=trial["control"],
        index=d["candidate"],
        valid=[not c["errors"] for c in candidates],
        checksum=fingerprint(original["check"]),
        sealed=frozen(label),
    )


def rebuild(record):
    p = read(SOURCE)
    for k, area in record["changes"].items():
        r = p["rooms"][k]
        assert r["area"] <= area <= r["cap"]
        r["area"] = area
    o = record["intent"]
    f = solve(p, o, **record["control"])
    g = measure(p, o, f)
    assert not g["errors"] and g["reachable"] == 69 and fingerprint(g) == record["checksum"]
    return dict(problem=p, intent=o, plan=f, label=record["label"], record=record, check=offline(p, o, f))


def public():
    s = (DEST / "README.md").read_text("utf8").split("<!-- inputs -->")[1]
    return json.loads(s.split(chr(96) * 3 + "json")[1].split(chr(96) * 3)[0])


def cases(data):
    designs = [rebuild(r) for r in data["designs"]]
    for a, b in combinations(designs, 2):
        assert not nx.is_isomorphic(network(a["plan"]), network(b["plan"]))
    return [reconstruct(r) for r in prior()["designs"]] + designs


def records():
    labels = ["C10", "C11", "C12", "D01", "D02", "D03", *LABELS]
    return dict(runs=[history(k) for k in labels], designs=[capture(k) for k in LABELS])


def sheets(views, dest):
    from experiments.phase19.drawing import setup
    from experiments.phase19.plates import floor

    c = setup(dest)
    c.phase = "1.10"
    c.setTitle("中型综合门诊 B · 首层平面")
    c.setAuthor("MediPlan V2")
    for i, v in enumerate(views, 1):
        splits = [e["anchor"] for k, e in v["plan"]["entries"].items() if k.startswith("split:")]
        label = "分入口 " + "、".join(splits) + "  /  主入口" if splits else "主入口"
        floor(
            c, v | dict(title=TITLES[i - 1], letter=f"{i:02}"),
            sheet="B   /   首层图纸", patient_label="预约室内均程", primary=label,
        )
    c.save()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-local", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    data = public()
    if args.check_local:
        assert records() == data
    views = cases(data)
    for v in views:
        metrics = compare(v)
        del metrics["profile"]
        print(v["label"], metrics)
    if args.out:
        sheets(views[3:], args.out)
