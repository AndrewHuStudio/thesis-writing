"""Run the registered Layout handlers offline, on read-only published inputs."""
import json
import os
from pathlib import Path
import sqlite3
import sys
from functools import partial
from contextlib import closing
from hashlib import sha256
from time import perf_counter


def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "http.client.connect", "urllib.Request"):
        raise PermissionError("Offline replay")


sys.addaudithook(offline)
os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false",
                  MEDIPLAN_SCALE_RUN="denied", MEDIPLAN_LAYOUT_SOLVER="site-capacity/1")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from core.workspace import ACCEPTANCE

OUT = ACCEPTANCE / HERE.name
STAGE = ACCEPTANCE / "system-integration-20261226-064519"
ROOTS = {46: ACCEPTANCE / "capacity-20261226/component-v2/stage4b-46-none-site-capacity",
         80: STAGE / "stage4b-80-Frequency-occupied-cells",
         193: STAGE / "formal-193-occupied-v5-branch-Frequency"}


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8")
    tmp.replace(path)


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def source(n):
    db = ROOTS[n] / "project.sqlite3"
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro&immutable=1", uri=True)) as con:
        frozen = {k:(rev,json.loads(v)) for k,rev,v in con.execute(
            "select key,revision,value from project_state where key in ('project','design_brief','ground_organization')")}
        calls = dict(json.loads(q)[3] for q, in con.execute("select request from state_writes order by rowid"))
    return frozen, calls["study_ground_floor"]


def replay(n, label):
    frozen, args = source(n)
    fingerprint = digest([frozen,args])
    read = lambda keys: {k:frozen.get(k,(0,None)) for k in keys}
    exp = {46:"layers06",80:"brief09",193:"commission09"}
    os.environ["MEDIPLAN_BUILDING_EXPERIMENT"] = exp[n]
    for k in ("MEDIPLAN_ROOM_TARGETS","MEDIPLAN_HANDOFF_EXPERIMENT"):
        os.environ.pop(k,None)
    if n == 80:
        os.environ.update(MEDIPLAN_HANDOFF_EXPERIMENT="decisions13", MEDIPLAN_ROOM_TARGETS="programme-area/1")
        from agents.brief_design import layout, checked_capacity
        run = lambda: checked_capacity(partial(layout,contacts="rank",reserve_search=True),args,read)
    elif n == 46:
        from agents.layer_design import study
        run = lambda: study(args,read)
    else:
        from tools.commission_contract import study
        run = lambda: study(args,read)
    if label == "registered":
        from agents import layer_design, brief_design, commission_design
        from mediplan import load_prompt
        from core.store import Store
        folder = OUT / "registered"
        folder.mkdir(parents=True,exist_ok=True)
        target = folder / f"{n}.sqlite3"
        existing = target.exists()
        store = Store(target)
        if not existing:
            store.seed({k:v for k,(_,v) in frozen.items()})
        entry = {46:layer_design,80:brief_design,193:commission_design}[n]
        options = dict(structure11=True,contacts11b="rank",decisions13=True) if n==80 else {}
        runtime = entry.runtime(None,store,load_prompt,**options)
        assert store.read(frozen) == frozen
        assert "study_ground_floor" in runtime.agents["layout"].tools
        run = lambda: runtime.tools["study_ground_floor"].run(args,store.read)
    log = OUT / label / f"{n}.json"
    if log.exists():
        raise FileExistsError(log)
    start = perf_counter()
    result = run()
    assert fingerprint == digest([frozen,args])
    geometry = result["geometry_trial"] if n == 193 else result["trials"][0]
    record = dict(input_sha256=fingerprint, model=frozen["design_brief"][1]["prediction"]["model"],
                  topology=frozen["ground_organization"][1]["intent"]["binding"], seed=geometry["control"]["seed"],
                  source=str(ROOTS[n].relative_to(ACCEPTANCE)),seconds=round(perf_counter()-start,3),
                  errors=geometry["errors"], floor_errors=result["trials"][0]["errors"], plan="plan" in geometry)
    save(log, dict(metadata=record, study=result))
    print(n, label, record, flush=True)


if __name__ == "__main__":
    replay(int(sys.argv[1]),sys.argv[2])
