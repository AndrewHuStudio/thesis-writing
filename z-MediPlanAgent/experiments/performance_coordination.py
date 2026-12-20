"""Audit isolated five-role runs. Only --interrupt launches and terminates a private test CLI."""

from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import os
import sqlite3
import subprocess
import sys
from time import perf_counter

from experiments.performance_run import ROOT, OUT, MODEL, dump, fixture, save, load, worker


def artifacts(db):
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True)) as c:
        assert c.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        return {f"{key}@{rev}": sha256(value.encode()).hexdigest()
                for key, rev, value in c.execute("SELECT key, revision, value FROM artifact_revisions")}


def interrupt(group, case="B"):
    """Interrupt just after publication and before the specialist can return control to Lead."""
    if not group.isascii() or not group.isalnum() or case not in ("B", "F"):
        raise ValueError("Supply a fresh alphanumeric group and a B or F fixture")
    root = OUT/group/case
    db = root/"project.sqlite3"
    folder = root/"design"
    raw, seed, budgets = fixture(case)
    base = [sys.executable, "-B", "mediplan.py", "--db", str(db)]
    args = ["--env-file", os.environ["MP_CONFIG_FILE"], "--events", "start", "--task-type",
            "ground_delivery", "--task-scope", dump(raw["scope"]), "--task-steps", str(budgets[0]), raw["goal"]]
    root.mkdir(parents=True, exist_ok=False)
    folder.mkdir()
    if seed:
        save(root/"seed.json", seed)
        subprocess.run(base+["seed", str(root/"seed.json")], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    save(folder/"run.json", dict(commit=commit, model=MODEL, action=args[3:],
                                 input_sha256=sha256(dump([seed, raw]).encode()).hexdigest()))
    task = work = None
    started = perf_counter()
    terminated = False
    env = os.environ | {"PYTHONUTF8": "1", "LANGSMITH_TRACING": "false"}
    with (folder/"events.jsonl").open("xb") as log, (folder/"result.json").open("xb") as out, subprocess.Popen(
            base+args, cwd=ROOT, env=env, stdout=out, stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child:
        for line in child.stderr:
            log.write(line)
            if not line.startswith(b"{"):
                continue
            event = json.loads(line)
            if event["kind"] == "task_started":
                task = event["task_id"]
            work = event.get("work_id") or work
            rec = event.get("receipt", {})
            if rec.get("tool") == "program_ground_floor" and rec["ok"] and task:
                child.terminate()
                terminated = True
                break
    if not terminated:
        raise RuntimeError("Did not reach the intended publication")
    first = artifacts(db)
    assert "design_brief@1" in first
    from core.store import Store
    from core.budget import usage
    before = usage(Store(db).execution_record(work))
    info = dict(interrupted_after="program_ground_floor", first_s=round(perf_counter()-started, 3),
                task=task, work=work, spent=before, before=first, budget=budgets[0], commit=commit)
    save(root/"interrupt.json", info)
    target = root/"resume"
    target.mkdir()
    save(target/"run.json", dict(commit=commit, model=MODEL, action=["resume", task]))
    answer = worker(ROOT, db, target, ["resume", task])
    info["same_work"] = any(e.get("work_id") == work for e in events(target))
    info["budget_kept"] = (answer["budget"]["limit"] == before["limit"] and
                           answer["budget"]["used"] >= before["used"])
    final = artifacts(db)
    counts = Counter(k.split("@")[0] for k in final)
    info.update(same_task=task == answer["task_id"], same_model=answer["model"] == MODEL,
                status=answer["status"], final_budget=answer["budget"], integrity=True, versions=dict(counts),
                retained=all(final.get(k) == v for k, v in first.items()), unique_brief=counts["design_brief"] == 1)
    save(root/"recovery.json", info)
    print(dump(info), flush=True)


def extend_interrupted(group):
    root = OUT/group/"B"
    first = load(root/"resume"/"result.json")
    before = load(root/"recovery.json")
    budgets = fixture("B")[2]
    if first.get("stop_reason") != "task_budget" or first["budget"]["limit"] != budgets[0]:
        raise ValueError("Only the original B extension after budget exhaustion is applicable")
    db = root/"project.sqlite3"
    folder = root/"extend"
    folder.mkdir()
    command = ["resume", first["task_id"], "--extend-steps", str(budgets[1]-budgets[0])]
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    save(folder/"run.json", dict(commit=rev, action=command, model=MODEL))
    answer = worker(ROOT, db, folder, command)
    final = artifacts(db)
    save(root/"extension.json", dict(status=answer["status"], budget=answer["budget"], integrity=True,
         same_task=first["task_id"] == answer["task_id"],
         versions=dict(Counter(k.split("@")[0] for k in final)),
         retained=all(final.get(k) == v for k, v in before["before"].items())))


def recommission():
    # A blocked task is terminal. A new commission on the same thread can use only the unspent allowance.
    root = OUT/"crash"/"B"
    last = load(root/"extend"/"result.json")
    goal, _, budgets = fixture("B")
    assert last["status"] == "blocked" and last["budget"]["limit"] == budgets[1]
    folder = root/"recommission"
    folder.mkdir()
    command = ["resume", last["task_id"], "--message", goal["goal"], "--task-type", "ground_delivery",
               "--task-scope", dump(goal["scope"]), "--task-steps", str(last["budget"]["remaining"])]
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    save(folder/"run.json", dict(commit=rev, action=command, model=MODEL))
    answer = worker(ROOT, root/"project.sqlite3", folder, command)
    assert answer["task_id"] == last["task_id"]


def events(folder):
    with (folder/"events.jsonl").open(encoding="utf8") as f:
        return [json.loads(line) for line in f if line.startswith("{")]


def assignments(db, children):
    from checkpoint_storage import PackedCheckpoints
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

    codec = PackedCheckpoints(JsonPlusSerializer())
    result = {}
    if not children:
        return result
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True)) as c:
        for kind, blob in c.execute("SELECT type,checkpoint FROM checkpoints ORDER BY rowid"):
            row = codec.loads_typed((kind, blob))["channel_values"]
            task = row.get("task_id")
            if task in children and task not in result and row.get("agent") == children[task]:
                goal = row["goal"]
                result[task] = dict(scope=row["completion_scope"], readonly=row.get("delegation_read_only", False),
                                    goal_sha256=sha256(goal.encode()).hexdigest())
                if len(result) == len(children):
                    break
    return result


def audit(folders):
    logs = [e for folder in folders for e in events(folder)]
    db = folders[0].parent/"project.sqlite3"
    dispatched = [e for e in logs if e["kind"] == "delegated"]
    children = {e["child_id"]: e["specialist"] for e in dispatched}
    details = assignments(db, children)
    verified = {e["task_id"] for e in logs if e["kind"] == "completion_checked" and e["verified"]}
    tools, errors, receipts, measured, versions = Counter(), Counter(), {}, [], {}
    revisions = {}
    retrievals, signatures, modes, indices = Counter(), set(), Counter(), set()
    review_received = False
    lead_checked = any(e.get("agent") == "lead" and e["kind"] == "completion_checked" and e["verified"]
                       for e in logs)
    for e in logs:
        if e["kind"] == "delegated":
            versions.setdefault(e["child_id"], (dict(revisions), review_received))
        if e["kind"] != "tool_result":
            continue
        r = e["receipt"]
        name = r["tool"]
        tools[name] += 1
        if not r["ok"]:
            errors[name+"/"+r["error"]["code"]] += 1
            continue
        data = r["data"]
        if name in ("search_professional_knowledge", "read_knowledge_evidence"):
            sig = (e["agent"], name, sha256(dump(data).encode()).digest())
            retrievals[name] += 1
            retrievals["same_role_same_response"] += sig in signatures
            signatures.add(sig)
            if "retrieval_mode" in data:
                modes[data["retrieval_mode"]] += 1
            if data.get("index_generation"):
                indices.add(data["index_generation"])
        if name == "measure_floor_layout" and e["agent"] == "lead":
            measured.append({k: data.get(k) for k in ("revision", "geometry_sha256", "eligible")})
        if name in ("delegate", "delegate_parallel"):
            for d in data.get("assignments", [data]):
                receipt = {k: d.get(k) for k in ("status", "agent", "stop_reason", "artifacts")}
                receipt.update(feedback=len(d.get("feedback", [])), parallel=name == "delegate_parallel")
                receipts[d["task_id"]] = receipt
                for a in d["artifacts"]:
                    revisions[a["key"]] = a["revision"]
                    if a["key"] == "floor_review_report":
                        review_received = True
    chain, seen, roles = [], set(), set()
    continued = {e["child_id"]: e.get("resume_from") for e in dispatched}
    for task, role in children.items():
        detail = details.get(task)
        prior, after_review = versions[task]
        sig = (role, dump(detail), dump(prior))
        row = dict(role=role, prior_returns=prior, after_review=after_review, checked=task in verified,
                   repeated_role=role in roles, exact_repeat=(sig in seen if detail else None),
                   assignment=detail, receipt=receipts.get(task), resumed=bool(continued[task]))
        chain.append(row)
        roles.add(role)
        seen.add(sig)
    return dict(chain=chain, dispatch_events=len(dispatched), unique_children=len(children),
                receipts_matched=sum(r["receipt"] is not None for r in chain), tools=dict(tools),
                errors=dict(errors), lead_checked=lead_checked, lead_measurements=measured,
                knowledge=dict(counts=dict(retrievals), modes=dict(modes), index_versions=sorted(indices)),
                repeated_geometry=len(measured)-len({m["geometry_sha256"] for m in measured}),
                calls_before_stop=sum(e["kind"] == "model_finished" for e in logs),
                model_failures=[dict(agent=e["agent"], retrying=e["retrying"]) for e in logs
                                if e["kind"] == "model_failed"])


def coordination(primary, follow):
    results = {}
    for key, group in primary.items():
        folders = [OUT/group/key/"design"]
        if (folders[0].parent/"extend/timing.json").exists():
            folders.append(folders[0].parent/"extend")
        results[key] = audit(folders)
    history = {phase: audit([OUT/"pass2"/"B"/phase]) for phase in ("design", *follow)}
    return dict(designs=results, multiround=history)


def supplemental(checked):
    from experiments.performance_metrics import aggregate
    queries = {}
    for group, names in (("release", ["B"]), ("settled", ["B", "I"]), ("integration", ["B", "I"])):
        for key in names:
            root = OUT/group/key
            for folder in sorted(root.glob("read*")):
                if not (folder/"timing.json").exists():
                    continue
                result = load(folder/"result.json")
                queries[folder.relative_to(OUT).as_posix()] = aggregate([folder]) | dict(
                    answer=result["result"], audit=audit([folder]), commit=load(folder/"run.json")["commit"],
                    same_task=result["task_id"] == load(root/"design/result.json")["task_id"])
    root = OUT/"baseline/I"
    before, after = [load(root/name/"result.json") for name in ("design", "retry")]
    retry = aggregate([root/"retry"]) | dict(commit=load(root/"retry/run.json")["commit"],
            quality=checked(root/"retry"), audit=audit([root/"retry"]),
            same_task=before["task_id"] == after["task_id"], same_model=before["model"] == after["model"],
            initial=before["budget"], final=after["budget"], http403=any(
                "HTTP 403" in e.get("message", "") for e in events(root/"design") if e["kind"] == "model_failed"))
    process = interrupted_data(OUT/"crash/B", checked)
    again = interrupted_data(OUT/"retest/B", checked) if (OUT/"retest/B/recovery.json").exists() else {}
    return dict(queries=queries, model_recovery=retry, process_recovery=process, process_retest=again)


def interrupted_data(root, checked):
    from experiments.performance_metrics import aggregate
    stages = [root/"design", root/"resume"]
    crash = load(root/"recovery.json")
    if (root/"extension.json").exists():
        stages.append(root/"extend")
        crash["extension"] = load(root/"extension.json")
    crash.update(audit=audit(stages), resumed=aggregate(stages[1:]), quality=checked(stages[-1]),
                 before_stop_calls=sum(e["kind"] == "model_finished" for e in events(stages[0])))
    extra = root/"recommission"
    if (extra/"timing.json").exists():
        crash["new_work"] = aggregate([extra]) | dict(quality=checked(extra), audit=audit([extra]),
             commit=load(extra/"run.json")["commit"], budget=load(extra/"result.json")["budget"],
             same_thread=load(extra/"result.json")["task_id"] == load(stages[-1]/"result.json")["task_id"])
    return crash


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", default="crash")
    parser.add_argument("--case", choices=("B", "F"), default="B")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--interrupt", action="store_true")
    action.add_argument("--extend", action="store_true")
    action.add_argument("--recommission", action="store_true")
    args = parser.parse_args()
    if not args.group.isascii() or not args.group.isalnum():
        parser.error("Use an alphanumeric group")
    if args.interrupt:
        interrupt(args.group, args.case)
    elif args.case != "B":
        parser.error("Only interruption is available for F")
    elif args.extend:
        extend_interrupted(args.group)
    elif args.group == "crash":
        recommission()
    else:
        parser.error("Recommission is specific to the first blocked run")
