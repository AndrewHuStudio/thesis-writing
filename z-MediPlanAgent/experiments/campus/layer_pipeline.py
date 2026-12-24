"""Exercise the actual Layout tool on immutable agent input. Never approve or publish a replay."""

import json
import sqlite3
import sys
from contextlib import closing
from hashlib import sha256
from agents.layer_design import study
from layout_engine.programme_area import policy
from layout_engine.validation import measure, fingerprint
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR
from .layer_run import BATCH, log, load, write
from .scale_run import local_env, offline


def replay(label):
    f = BATCH / label
    medium = label == "medium"
    dbfile = f / ("repair/project.sqlite3" if medium else "project.sqlite3")
    digest = sha256(dbfile.read_bytes()).hexdigest()
    failure = load(f / ("repair-failure.json" if medium else "cold-failure.json"))
    assert digest == failure["database"] and not dbfile.with_name(dbfile.name + "-wal").exists()
    with closing(sqlite3.connect(dbfile.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        history = {
            (k, n): json.loads(v) for k, n, v in db.execute("select key,revision,value from artifact_revisions")
        }
    n = failure["versions"][STUDY]
    s = history[STUDY, n]
    org = history[ORG, s["sources"][ORG]]
    assert org["intent"] == failure["intent"]
    source = org["intent"]["binding"]
    p = history[PROJECT, 1]
    if medium:
        # Add only the recorded local area profile, preserving the original model decisions.
        i = {k: v for k, v in org["intent"].items() if k != "binding"}
        i["area_policy"] = policy(p)
        org = org | dict(intent=i | dict(binding=fingerprint(i)))
    data = {
        PROJECT: (1, p),
        BRIEF: (org["sources"][BRIEF], history[BRIEF, org["sources"][BRIEF]]),
        ORG: (s["sources"][ORG], org),
        STUDY: (n - 1, history.get((STUDY, n - 1))),
        FLOOR: (0, None),
    }

    def read(keys):
        return {k: data[k] for k in keys}

    args = dict(
        organization_revision=s["sources"][ORG], seed=s["trials"][0]["control"]["seed"], decision=s["decision"]
    )
    result = study(args, read)
    trial = result["trials"][0]
    record = dict(
        phase="offline Layout replay only",
        database=digest,
        source_binding=source,
        local_policy_added=medium,
        study=result,
    )
    if not trial["errors"]:
        check = measure(p, result["intent"], trial["plan"])
        assert not check["errors"] and fingerprint(check) == fingerprint(trial["check"])
        prior = load(f / ("area-replay.json" if medium else "structure-r2-wall.json"))
        expected = (prior["attempts"][-1] if medium else prior)["candidate"]["check"]
        record.update(geometry=check["plan_id"], same=check["plan_id"] == expected["plan_id"])
    assert digest == sha256(dbfile.read_bytes()).hexdigest()
    return record


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    for label in ("medium", "large"):
        out = BATCH / label / "layout-replay.json"
        if out.exists():
            raise FileExistsError(out)
        r = replay(label)
        write(out, r)
        msg = f'{label} 原库只读，实际 Layout.study 离线复算，几何与分步结果相同 {r.get("same")}。 {r["study"]["report"][0]["seconds"]} 秒，无外部请求或选案。'
        print(msg, flush=True)
        log(msg)
