"""Replay the first unsupported grid using the actual study and unchanged verification."""

import json
import sqlite3
import sys
from contextlib import closing
from hashlib import sha256
from agents.layer_design import variants
from agents.scale_design import usage
from layout_engine.layer_bays import shift
from layout_engine.concept_grid import review_with_grid
from layout_engine.validation import measure
from .layer_run import BATCH, log, load, write
from .scale_run import local_env, offline


def check(f):
    path = f / "project.sqlite3"
    z = load(f / "comparison-r2.json")
    conflict = load(f / "conflict-r2.json")
    assert z["binding"] == conflict["binding"]
    assert not path.with_name(path.name + "-wal").exists()
    assert sha256(path.read_bytes()).hexdigest() == conflict["source"]
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        b = json.loads(db.execute("select value from project_state where key='design_brief'").fetchone()[0])
    d = next(variants(z["organization"], b))[0]
    ctl = z["control"]
    g, s, c = d["graph"], d["sizes"], d["concept"]
    seed = conflict["repair"]["seed"]
    pitch = c["pitch"]
    p = d["effective"]
    i = dict(
        version=g["version"], graph=g, sizes=s, concept=c, internal=d["internal"], area_policy=d["area_policy"]
    )
    pose = shift(p, g, s, conflict["review"]["plan"], pitch, seed, ctl["local"])
    out = dict(mode="offline only", binding=z["binding"], shift=pose, grids=[])
    print(pose["status"], pose.get("changed"), flush=True)
    if "position" not in pose:
        return out
    row = review_with_grid(p, g, s, pose["position"], pitch, seed)
    out["first"] = row
    print(row["errors"][:5], flush=True)
    if not row["errors"]:
        plan = row["plan"]
        ck = measure(b["problem"], i, plan)
        out["final_errors"] = ck["errors"]
        if not ck["errors"]:
            assert all(x["id"] in ck["verified"] for x in plan["doors"])
            out.update(candidate=dict(plan=plan, intent=i, check=ck), usage=usage(ck, b["problem"], b))
    return out


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    f = BATCH / "large"
    dest = f / "structure-r2-wall.json"
    if dest.exists():
        raise FileExistsError(dest)
    out = check(f)
    write(dest, out)
    log(
        f'大型 r2 保留实际共享边，解除不相接远端房间的投影顺序锁定，按原墙柱跨距复核。求解 {out["shift"]["status"]}，完整候选 {"candidate" in out}。'
    )
    print("complete", "candidate" in out, out.get("usage"), [r["errors"][:1] for r in out["grids"]])
