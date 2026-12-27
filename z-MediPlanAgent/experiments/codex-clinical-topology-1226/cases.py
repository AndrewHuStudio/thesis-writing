"""Design inputs and real registered tool calls, using only frozen pre-layout data."""
import sys
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "codex-layout-independent-1226"))
sys.path.insert(0, str(HERE.parent / "codex-cleanup-1226"))
import replay
from agents.layer_design import variants
from tools.commission_floor import compile_floor

OUT = replay.ACCEPTANCE / HERE.name


def choose(b):
    """Explicit test decisions, never selected from the saved geometry."""
    rooms = b["problem"]["rooms"]
    kinds = b.get("clinical", {}).get("rooms", rooms)
    rows = []
    for service in dict.fromkeys(r["service"] for r in rooms.values()):
        ids = [k for k in rooms if rooms[k]["service"] == service]
        clinics = [k for k in ids if kinds[k]["kind"] == "consultation"]
        if not clinics:
            continue
        office = [k for k in ids if kinds[k]["kind"] == "office"]
        if not office:
            office = [k for k in ids if kinds[k]["kind"] == "staff_support"]
        wait = [k for k in ids if kinds[k]["kind"] == "hall"]
        assert len(office) == len(wait) == 1, (service, office, wait)
        # One separately staffed singleton in this brief. No department-wide dual-door rule.
        separate = len(clinics) == 1
        rows.append(dict(waiting=wait[0], office=office[0], clinics=clinics, level="must",
                         mode="independent" if separate else "shared",
                         basis=("本科仅一间诊室，试验办公与诊室间独立工作门，患者仍由本科候诊接入。" if separate
                                else "本科多间诊室共用候诊之后的诊疗分配段，工作侧设门禁，患者不得进入办公区。")))
    return rows


def runtime(n, store):
    from agents import layer_design, brief_design, commission_design
    from mediplan import load_prompt
    os.environ["MEDIPLAN_BUILDING_EXPERIMENT"] = {46:"layers06",80:"brief09",193:"commission09"}[n]
    for key in ("MEDIPLAN_ROOM_TARGETS","MEDIPLAN_HANDOFF_EXPERIMENT"):
        os.environ.pop(key, None)
    if n == 80:
        os.environ.update(MEDIPLAN_HANDOFF_EXPERIMENT="decisions13", MEDIPLAN_ROOM_TARGETS="programme-area/1")
    entry = {46:layer_design,80:brief_design,193:commission_design}[n]
    options = dict(structure11=True, contacts11b="rank", decisions13=True) if n == 80 else {}
    return entry.runtime(None, store, load_prompt, **options)


def proposal(n):
    db = replay.ROOTS[n] / "project.sqlite3"
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro&immutable=1", uri=True)) as con:
        calls = dict(json.loads(q)[3] for q, in con.execute("select request from state_writes order by rowid"))
    return calls["organize_ground_floor"]


def data(n, variant, f):
    b = f["design_brief"][1]
    i = f["ground_organization"][1]["intent"]
    if n == 193:
        d = compile_floor(b["problem"], i)
    else:
        options = list(variants(i, b))
        d = next((d for d, r in options if d and (r['variant'] == variant or n == 80)), None)
        if not d:
            raise ValueError([r for _, r in options])
    return d.get("effective", d.get("problem", b["problem"])), d


def inputs(n, variant=0, *, revised=True):
    f, _ = replay.source(n)
    if revised:
        path = HERE / "inputs" / f"{n}-new.json"
        f["ground_organization"] = (1, json.loads(path.read_bytes())["organization"])
    return data(n, variant, f)
