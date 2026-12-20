"""Offline reconstruction, specialist handoffs and independent recheck using V2's registered tools."""

import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from functools import partial
from hashlib import sha256

from jsonschema import validate

from core.completion import CompletionContext
from core.store import Store
from core.workspace import ACCEPTANCE, ROOT
from tools.layout17.topology import intent
from tools.layout18.agents import bundle, package
from tools.layout18.design import assess_one, choose_units, preferences
from tools.layout18.geometry import issue, turn_outward, variants
from tools.layout18.units import assemble, coordinate, refine_transfer
from tools.layout_geometry.audit import fingerprint
from tools.reviewer import compare_scenes

from .replay import read, save, source

CASES = {"Medium": "中型", "Base": "基准", "Elbow": "折形", "Large": "大型", "Slender": "狭长", "Diagonal": "斜向"}
EXAMPLE = ROOT / "contracts/examples/review-process.json"


def reconstruct(raw, run):
    # Replay the recorded placement, including the frozen local relation scores. No live inference.
    approved = run["approved"]
    step = run["trials"][raw["index"] - 1]
    item = step["item"]
    work = preferences(approved, run["mode"])
    g = intent(approved, raw["organization"]["weights"])
    pods, _ = assemble(work, g, item["pitch"])
    coordinate(pods, approved, g)
    refine_transfer(pods, approved)
    options = variants(pods, work, g, run["prediction"]["local"])
    choice = choose_units(options, work, step["stage"] == "local")
    result = issue(approved, g, pods, item, turn_outward(pods, item, choice))
    if not result["ok"] or fingerprint(result["plan"]) != fingerprint(raw["plan"]):
        raise ValueError("Reconstruction differs from the selected geometry")
    return g, assess_one(result, run["prediction"])


def assembly(plan):
    steps = []
    for pose in plan["growth"]["poses"]:
        ids = [r["id"] for r in plan["rooms"] if r["part"] == pose["key"]]
        steps.append(dict(part=pose["key"], host=pose["host"], rooms=ids))
    if sum(len(s["rooms"]) for s in steps) != len(plan["rooms"]):
        raise ValueError("Incomplete assembly")
    return steps


def execute(key, folder):
    raw, run, path, digest = source("study-" + key)
    g, result = reconstruct(raw, run)
    store = Store(folder / (key + ".sqlite3"))
    runtime = bundle(None, store)
    store.seed({"project": raw["request"]})
    receipts = []

    def publish(agent, name, decision, **args):
        if name not in runtime.agents[agent].tools:
            raise ValueError("invalid_role")
        t = runtime.tools[name]
        k = t.publishes
        n = store.read([k])[k][0]
        request = dict(expected_revision=n, decision=decision, **args)
        validate(request, t.parameters)
        call_id = f"{name}/{n}"
        receipt = store.publish(call_id, key=k, expected_revision=n, request=[name, request],
                                produce=partial(t.run, request), validate=runtime.artifact_validator(k),
                                dependencies=runtime.artifacts[k].dependencies)
        receipts.append(dict(agent=agent, tool=name, **receipt))
        value = store.read([k])[k][1]
        if agent == "reviewer":
            evidence = dict(agent=agent, tool=name, arguments=request, call_id=call_id,
                            receipt=dict(ok=True, data=receipt), artifact=receipt)
            standard = runtime.completion_standards[runtime.agents[agent].delegated_task_type]
            check = standard.check(CompletionContext({}, (evidence,), store.read))
            if check.reason:
                raise ValueError(check.reason)
            actual = {q["issue_id"] for q in check.result.get("feedback", [])}
            if not actual.issuperset(q["issue_id"] for q in value["metrics"]["requests"]):
                raise ValueError("Lost route-specific handoff")
        return value

    def assess(study):
        publish("layout", "select_plan", "选取通过实体检查的候选，提交独立复测。", candidate=1)
        m = study["comparison"][0]
        warnings = [f"{k} {m[k]}" for k in ("staff_wait", "clean_pairs") if m[k]]
        review = publish("reviewer", "assess_plan", "复算全部任务，两类路径冲突有一项未消除即退回。仅验收本轮两项。",
                         verdict="revise" if warnings else "accept", concerns=warnings,
                         return_to=("topology" if m["clean_pairs"] else "layout") if warnings else "none")
        metrics = review["metrics"]
        if any(metrics["scene"]["metrics"][k] != m[k] for k in metrics["scene"]["metrics"]):
            raise ValueError("Independent measurement disagrees with proposal")
        return metrics

    sources = {"project": 1, "program": 1, "organization": 1}
    initial = package(sources, "从已核验的拼接位姿重建原案。", ["1"], [result],
                      result["plan"]["growth"]["seed"], {"trials": [dict(index=raw["index"], ok=True)]})
    for k, value in (
        ("program", dict(sources={"project": 1}, decision="沿用归档委托。", case=run["approved"], central=False)),
        ("organization", dict(sources={"project": 1, "program": 1}, decision="沿用已选组织与冻结的关系候选。",
                              forms=["1"], options={"1": g, "evidence": run["prediction"]})),
        ("study", initial),
    ):
        store.commit("baseline/" + k, key=k, expected_revision=0, value=value,
                     validate=runtime.artifact_validator(k), dependencies=runtime.artifacts[k].dependencies)
    before = assess(initial)
    publish("topology", "organize_care", "保留原委托，绑定候诊穿行和洁污接触的目标房间及真实外运门。",
            forms=["1"], weights=g["weights"], repair_review=1)
    edited = publish("layout", "explore_building", "试排独立接入廊，按外运方向重排后勤房间。", stitched=True)
    after = assess(edited)
    if any(stale for _, _, stale in store.describe([*sources, "study", "selection", "review"]).values()):
        raise ValueError("Stale publication")
    method = edited["method"]
    pair = compare_scenes(before["scene"], after["scene"])
    data = dict(key=key, name=CASES[key], pair=pair, steps=assembly(result["plan"]),
                requests=before["requests"], pending=after["requests"], recheck=after["recheck"],
                edits=method["edits"], trials=method["trials"], receipts=receipts,
                flows=[before["indoor"], after["indoor"]], seed=method["seed"])
    save(folder / (key + ".json"), data)
    model = run["prediction"]["global"]
    return dict(path=path, sha256=digest, config=run["config"], index=raw["index"], seed=method["seed"],
                model=model["version"] if model else None, prediction=fingerprint(run["prediction"]),
                review=after["recheck"], receipts=receipts)


def main():
    folder = ACCEPTANCE / "reviewer-process" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    print(folder, flush=True)
    keys = [sys.argv[1]] if len(sys.argv) == 2 else list(CASES)
    records = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = {pool.submit(execute, k, folder): k for k in keys}
        for job in as_completed(jobs):
            k = jobs[job]
            records[k] = job.result()
            print(k, records[k]["review"]["status"], flush=True)
            save(folder / "manifest.json", records)
    if keys == list(CASES):
        save(EXAMPLE, dict(schema="mediplan.review-process/1", cases=[read(folder / (k + ".json")) for k in keys]))
        save(folder / "package.json", dict(sha256=sha256(EXAMPLE.read_bytes()).hexdigest(), cases=keys))


if __name__ == "__main__":
    main()
