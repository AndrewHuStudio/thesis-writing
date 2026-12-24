"""Read-only retest of issued Topology transactions, after the 88-room guard correction."""

from contextlib import closing
from hashlib import sha256
import json, os, sys, sqlite3
from core.tools import ToolError
from mediplan import SqliteSaver, PackedCheckpoints
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY
from tools.campus_patterns import patterns
from agents.coop_design import publish
from layout_engine.validation import fingerprint
from .coop_audit import history
from .coop_run import BATCH, load, write, log, local_env, offline


def replay(label):
    folder = BATCH / label
    root = folder / "repair" if label == "large" else folder
    r = load(folder / "ledger.json")
    past = history(root)
    path = root / "project.sqlite3"
    calls = {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        saver = SqliteSaver(db)
        saver.serde = PackedCheckpoints(saver.serde)
        saver.is_setup = True
        for (ns,) in db.execute(
            "select distinct checkpoint_ns from checkpoints where checkpoint_ns like 'specialist_topology%'"
        ):
            state = saver.get_tuple(dict(configurable=dict(thread_id=r["task_id"], checkpoint_ns=ns)))
            v = state.checkpoint["channel_values"]
            if v.get("work_id") != r["work_id"]:
                continue
            for msg in v.get("messages", []):
                for c in msg.get("tool_calls", []):
                    if c["function"]["name"] == "organize_ground_floor":
                        calls[c["id"]] = json.loads(c["function"]["arguments"])
    replays = []
    for row in r["timeline"]:
        if row["tool"] != "organize_ground_floor" or not row["ok"]:
            continue
        n = row["revision"]
        org = past[ORG, n]
        a = calls[row["call"]]
        revisions = {PROJECT: 1, BRIEF: a["brief_revision"], STUDY: org["intent"]["response_to"], ORG: n - 1}

        def read(keys):
            return {k: (revisions.get(k, 0), past.get((k, revisions.get(k, 0)))) for k in keys}

        record = dict(revision=n, call=row["call"], input=fingerprint(a), access=[], preview=False)
        try:
            result = publish(a, read, prior=patterns())
        except ToolError as err:
            assert label == "large" and all(k in str(err) for k in ("B01", "G01", "H01"))
            record["rejected"] = str(err)
        else:
            assert label != "large" and org["intent"] == result["intent"]
            assert result["graph_preview"] == org["graph_preview"]
            record["preview"] = True
        if r["accepted"]:
            plan = load(folder / "cold/handoff.json")["floor"]["plan"]
            for pref in org["intent"]["review"]:
                pair = {org["intent"]["gates"]["main"] if k == "FOY" else k for k in (pref["a"], pref["b"])}
                touches = [d for d in plan["doors"] if pair == {d["a"], d["b"]}]
                record["access"].append(
                    dict(
                        id=pref["id"],
                        decision=pref["action"],
                        actual=touches,
                        independent=[
                            e["id"]
                            for e in org["graph_preview"]["graph"]["relations"]
                            if {e["a"], e["b"]} == pair and e.get("source") != "Frequency"
                        ],
                    )
                )
        replays.append(record)
    assert sha256(path.read_bytes()).hexdigest() == r["database"] and len(replays) == len(r["designs"])
    return replays


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    os.environ["MEDIPLAN_ROOM_TARGETS"] = "programme-area/1"
    for label in ("large", "medium", "small"):
        probe = replay(label)
        dst = BATCH / label / "guard.json"
        if dst.exists():
            assert probe == load(dst)
        else:
            write(dst, probe)
        print(label, [(z["revision"], z["preview"], z.get("rejected", "")[:120]) for z in probe])
    log("离线取回四次成功发布的 Topology 原调用。修正后 88 两次均提前定位三对服务，46、18 原图谱与绑定一致。")
