"""Compare planner areas on the exact published 46-room graph. No model and no project writes."""

from contextlib import closing
from hashlib import sha256
import sqlite3
import sys
import json
from layout_engine.layer_search import solve
from layout_engine.programme_area import policy, deviations
from layout_engine.validation import measure, fingerprint
from agents.layer_design import variants
from agents.scale_design import usage
from .layer_run import BATCH, log, load, write
from .scale_run import local_env, offline


def replay(folder):
    src = folder / "repair" / "project.sqlite3"
    digest = sha256(src.read_bytes()).hexdigest()
    assert digest == load(folder / "repair-failure.json")["database"]
    assert not src.with_name(src.name + "-wal").exists()
    with closing(sqlite3.connect(src.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        state = {
            k: json.loads(v)
            for k, v in db.execute("select key,value from project_state where substr(key,1,1)!='_'")
        }
    b = state["design_brief"]
    p = b["problem"]
    org = state["ground_organization"]["intent"]
    original = state["ground_study"]
    ctl = original["trials"][0]["control"]
    evidence = dict(
        kind="offline metric comparison only",
        source=digest,
        original_binding=org["binding"],
        control=ctl,
        original=original["report"],
        policy=policy(p),
        attempts=[],
    )
    for data, rec in variants(org | dict(area_policy=evidence["policy"]), b):
        evidence["attempts"].append(rec)
        if not data:
            continue
        row = solve(p, data, ctl)
        rec.update(errors=row["errors"], seconds=row["seconds"], search=row["search"])
        print("same graph", rec["variant"], rec["errors"], rec["seconds"], flush=True)
        if not row["errors"]:
            check = measure(p, row["intent"], row["plan"])
            assert not check["errors"] and fingerprint(check) == fingerprint(row["check"])
            rec.update(
                usage=usage(check, p, b), candidate=dict(plan=row["plan"], intent=row["intent"], check=check)
            )
            break
    assert digest == sha256(src.read_bytes()).hexdigest()
    return evidence


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    f = BATCH / "medium"
    out = f / "area-replay.json"
    if out.exists():
        raise FileExistsError(out)
    result = replay(f)
    write(out, result)
    log(
        "中型沿用真实组织与原试排参数离线复算，不能视为模型选案。"
        + str([a["errors"] for a in result["attempts"]])
    )
