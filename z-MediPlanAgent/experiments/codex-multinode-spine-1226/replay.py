"""Offline registered Topology and Layout, preserving each case's original inputs and budget.

Use as a script. The upstream 'cases' module imports its own 'replay' by name.
The experiment module supplies a context manager experiment(n) in this directory.
"""
from collections import Counter
from contextlib import nullcontext
from copy import deepcopy
from importlib import import_module
from pathlib import Path
from time import perf_counter
import json
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "codex-group-joint-1226"
sys.path.insert(0, str(PREVIOUS))
from baseline import PREV, replay
from cases import choose, data, proposal, runtime
from core.store import Store
from jsonschema import validate

sys.path.insert(0, str(HERE))


def registered(rt, role, name, args, store):
    assert name in rt.agents[role].tools
    tool = rt.tools[name]
    validate(args, tool.parameters)
    print("registered", role, name, replay.digest(args), flush=True)
    return tool.run(args, store.read)


def prepare(n, out):
    origin, layout = replay.source(n)
    frozen = json.loads((PREVIOUS / f"paired/{n}-group.json").read_bytes())
    expected = json.loads((PREVIOUS / f"checkpoints/study-control-{n}-new.json").read_bytes())
    assert replay.digest([origin, layout]) == frozen["source_hash"] == expected["original"]
    design = {k: v for k, (_, v) in origin.items() if k != "ground_organization"}
    storage = Store(out / "organize.sqlite3")
    storage.seed(design)
    runtime(n, storage)  # establish this case-specific execution flags for baseline compilation
    args = proposal(n) | dict(clinical_routes=choose(design["design_brief"]))
    assert args == frozen["args"]
    compiled = {}
    original = origin | {"ground_organization": (1, frozen["organization"])}
    for index, metrics in frozen["variants"].items():
        p, d = data(n, int(index), original)
        prefix = f"{n}-new" + (f"-v{index}" if int(index) else "")
        reference = json.loads((PREV / f"inputs/{prefix}-compiled.json").read_bytes())
        assert replay.digest(d) == replay.digest(reference)
        assert len(p["rooms"]) == n and p["gross"] == metrics["gross"]
        assert replay.digest(p["rooms"]) == metrics["room_hash"]
        assert replay.digest(p["layout_site"]) == metrics["site_hash"]
        compiled[index] = replay.digest(d)
    base = replay.digest([original, layout])
    assert base == frozen["input_sha256"] == expected["input_sha256"]
    return origin, layout, frozen, expected, storage, args, base, compiled


def measure(study, n):
    trial = study["geometry_trial"] if n == 193 else study["trials"][0]
    if trial is None:
        raise RuntimeError(f"No geometry trial, inspect raw receipt: {study['report']}")
    searches = [trial.get("search", {})] if n == 193 else [s["solver"] for s in study["search"]]
    turns = []
    for index, search in enumerate(searches):
        for event in search.get("events", []):
            pos = event["position"]
            cap = pos.get("partition", {}).get("joint_macro", {}).get("capacity_refinement", {})
            sub = cap.get("joint_receivers", {})
            turns.append(dict(variant=index, turn=event["turn"], status=pos["status"],
                              errors=event["errors"], joint_pair=sub.get("service_pair"),
                              joint_nodes=sub.get("nodes"), partial=sub.get("witness", {}).get("status")))
    return dict(control=trial["control"], seed=trial["control"]["seed"], plan="plan" in trial,
                errors=trial["errors"], floor_errors=study["trials"][0]["errors"], rounds=turns,
                status=dict(Counter(t["status"] for t in turns)))


def run(n, module, label):
    if not label.isascii() or not label.replace("-", "").replace("_", "").isalnum() or not module.isidentifier():
        raise ValueError("Use a unique local label and module name")
    target = f"{label}-{module}-{n}"
    path = HERE / "checkpoints" / f"{target}.json"
    if path.exists():
        raise FileExistsError(path)
    out = replay.ACCEPTANCE / HERE.name / target
    out.mkdir(parents=True, exist_ok=False)
    origin, args, frozen, expected, storage, call, base, compiled = prepare(n, out)
    print("validated", n, target, base, flush=True)
    ctx = nullcontext() if module == "control" else import_module(module).experiment(n)
    with ctx:
        org = registered(runtime(n, storage), "topology", "organize_ground_floor", call, storage)
        # Match JSON storage semantics (including tuple-to-list conversion).
        org = json.loads(json.dumps(org, ensure_ascii=False, allow_nan=False))
        normalized = deepcopy(org)
        intent = normalized["intent"]
        network = intent.pop("staff_network", None)
        if network is not None:
            from layout_engine.validation import fingerprint
            assert intent["binding"] == fingerprint({k: v for k, v in org["intent"].items() if k != "binding"})
            intent["binding"] = frozen["organization"]["intent"]["binding"]
        assert normalized == frozen["organization"]
        assert module != "control" or network is None
        assert all(storage.read([k])[k] == v for k, v in origin.items() if k != "ground_organization")
        revised = origin | {"ground_organization": (1, org)}
        actual = replay.digest([revised, args])
        replay.save(out / "organization.json", org)
        db = Store(out / "layout.sqlite3")
        db.seed({k: v for k, (_, v) in revised.items()})
        assert db.read(revised) == revised
        start = perf_counter()
        study = registered(runtime(n, db), "layout", "study_ground_floor", args, db)
        elapsed = round(perf_counter() - start, 3)
        assert replay.digest([db.read(revised), args]) == actual
    raw = out / "study.json"
    replay.save(raw, study)
    result = measure(study, n)
    model = revised["design_brief"][1]["prediction"]["model"]
    assert model == expected["model"] and result["control"] == expected["control"]
    summary = dict(n=n, arm=module, original=frozen["source_hash"], baseline_input_sha256=base,
                   input_sha256=actual, baseline_compiled=compiled, topology=org["intent"]["binding"],
                   staff_network_sha256=None if network is None else replay.digest(network),
                   model=model, seconds=elapsed, receipt=str(raw.relative_to(replay.ACCEPTANCE)), **result)
    replay.save(path, summary)
    print("verified", n, target, elapsed, result["status"], result["errors"],
          "plan", result["plan"], flush=True)


if __name__ == "__main__":
    for case in sys.argv[3:]:
        run(int(case), sys.argv[1], sys.argv[2])

