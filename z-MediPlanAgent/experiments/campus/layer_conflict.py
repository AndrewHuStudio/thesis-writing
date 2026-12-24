"""Re-evaluate a retained failed pose without re-running the agent or the macro solve."""

import json
import sqlite3
import sys
from contextlib import closing
from hashlib import sha256
from agents.layer_design import variants
from agents.scale_design import usage
from layout_engine.layer_search import assess, review_with_grid
from layout_engine.layer_patch import retile
from layout_engine.validation import measure
from .layer_run import BATCH, log, load, write
from .scale_run import local_env, offline


def compare(z, folder):
    path = folder / "project.sqlite3"
    digest = sha256(path.read_bytes()).hexdigest()
    assert digest == load(folder / "cold-failure.json")["database"]
    assert not path.with_name(path.name + "-wal").exists()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        b = json.loads(db.execute("select value from project_state where key='design_brief'").fetchone()[0])
        o = json.loads(
            db.execute(
                "select value from artifact_revisions where key='ground_organization' and revision=?",
                (z["revision"],),
            ).fetchone()[0]
        )
    assert o["intent"] == z["organization"]
    d = next(variants(o["intent"], b))[0]
    q = z["trial"]["search"]["events"][-1]
    ctl = z["control"]
    g, s, c = d["graph"], d["sizes"], d["concept"]
    seed = ctl["seed"] + q["turn"]
    p = d["effective"]
    row, trace = assess(p, g, s, c, q["position"], ctl, seed)
    assert q["gaps"] == json.loads(json.dumps(row["gaps"]))
    assert row["errors"] == ["enclosure"]
    trial = retile(g, s, row, c["pitch"], seed, ctl["local"])
    result = dict(mode="offline, no publish", source=digest, binding=z["binding"], before=row, repair=trial)
    print(trial["status"], trial.get("changed"), flush=True)
    if "position" in trial:
        new = review_with_grid(p, g, s, trial["position"], c["pitch"], seed)
        result["review"] = new
        print("review", new["errors"], flush=True)
        if not new["errors"]:
            i = dict(
                version=g["version"],
                graph=g,
                sizes=s,
                concept=c,
                internal=d["internal"],
                area_policy=d["area_policy"],
            )
            check = measure(b["problem"], i, new["plan"])
            result["final_errors"] = check["errors"]
            assert all(door["id"] in check["verified"] for door in new["plan"]["doors"]) or check["errors"]
            if not check["errors"]:
                result["candidate"] = dict(plan=new["plan"], check=check, intent=i)
                result["usage"] = usage(check, b["problem"], b)
                print(result["usage"], check["footprint"], flush=True)
    assert digest == sha256(path.read_bytes()).hexdigest()
    return result


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    f = BATCH / "large"
    out = f / "conflict-r2.json"
    if out.exists():
        raise FileExistsError(out)
    result = compare(load(f / "comparison-r2.json"), f)
    write(out, result)
    log(
        "88 间 r2，仅对残余冲突邻域做独立墙线复算。"
        + str((result["repair"]["status"], result.get("review", {}).get("errors"), "candidate" in result))
    )
