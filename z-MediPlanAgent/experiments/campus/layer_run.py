"""Opt-in, fresh projects and normal mediplan CLI, one guarded cold start per commission."""

from datetime import datetime
from hashlib import sha256
import os
import sys
import subprocess

from core.workspace import ACCEPTANCE, ROOT
from core.store import Store
from core.observability import settings
from core.model import ApiyiModel
from layout_engine.validation import fingerprint
from mediplan import main as cli, mediplan, load_prompt, SqliteSaver, PackedCheckpoints, graph_config
from tools.group_brief import ALL, PROJECT, BRIEF
from tools.clinical import conditions
from tools.clinical_program import predict
from agents.layer_design import MODE, runtime
from agents.scale_design import MODEL, target, access_basis, typology, safe_payload
from .scale_run import STEPS, local_env, offline, load, write
from .scale_tasks import programme, validate_task, brief_text, LABELS

BATCH = ACCEPTANCE / "06-1223"


def log(text):
    with (BATCH / "progress.md").open("a", encoding="utf8") as fp:
        fp.write(f"{datetime.now()} {text}\n")


def blank(label):
    folder = BATCH / label
    p = load(folder / "input.json")[PROJECT]
    db = folder / "project.sqlite3"
    assert db.is_file() and p == programme(label)
    store = Store(db)
    state = store.read(ALL)
    assert state[PROJECT][0] == 1 and state[PROJECT][1] == p
    assert not any(v[0] for k, v in state.items() if k != PROJECT)
    with SqliteSaver.from_conn_string(str(db)) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        saver.setup()
        graph = mediplan(None, store, checkpointer=saver)
        assert not graph.get_state(graph_config("empty-" + label)).values
        assert next(saver.list(None, limit=1), None) is None
        assert "specialist_reviewer" not in graph.nodes and "specialist_layout" in graph.nodes
    return store, p


def prepare(label):
    p = programme(label)
    assert validate_task(label, p) == load(ACCEPTANCE / "05-1223" / label / "preflight.json")["project"]
    folder = BATCH / label
    folder.mkdir()
    write(folder / "input.json", {PROJECT: p})
    with (folder / "任务书.md").open("x", encoding="utf8") as f:
        f.write(brief_text(label, p))
    assert cli(["--db", str(folder / "project.sqlite3"), "seed", str(folder / "input.json")]) == 0
    log(label + " 独立空库与冻结委托 " + fingerprint(p))


def check(label):
    store, p = blank(label)
    r = runtime(None, store, load_prompt)
    grants = {k: list(a.tools) for k, a in r.agents.items()}
    assert grants["topology"] == ["consult_access", "organize_ground_floor"]
    for name in ("lead", "analyst", "topology", "layout"):
        agent = r.agents[name]
        safe_payload([load_prompt(agent.prompt)], [r.tools[t].definition() for t in agent.tools])
    b = dict(
        problem=p,
        clinical=conditions(p, [], "capacity") | dict(requirements=[]),
        sources={PROJECT: 1},
        engine="independent",
    )
    b["prediction"] = predict(
        {k: x | dict(kind=b["clinical"]["rooms"][k]["kind"]) for k, x in p["rooms"].items()}
    )
    b["staff_only"] = sorted(
        k
        for k, x in p["rooms"].items()
        if x["name"] in {"生化检验", "血液检验", "标本接收", "洗消", "护士站", "医护梯", "污物与污洗专用梯"}
    )
    from tools.traffic_intent import internal_rooms

    b["patient_destinations"] = sorted(p["rooms"].keys() - internal_rooms(b))

    def read(keys):
        return {k: {PROJECT: (1, p), BRIEF: (1, b)}[k] for k in keys}

    prior = access_basis(dict(brief_revision=1), read, typology())
    safe_payload([prior], [])
    from .layer_probe import probe

    evidence = probe(label, b, prior)
    blank(label)
    host = target(ApiyiModel.from_agent_config(settings()))
    info = dict(
        label=label,
        host=host,
        model=MODEL,
        project=fingerprint(p),
        grants=grants,
        trace=False,
        checkpoint=b["prediction"]["checkpoint_sha256"],
        prior=prior,
        external_calls=0,
        area_mode=os.getenv("MEDIPLAN_ROOM_TARGETS"),
        offline=evidence,
    )
    name = BATCH / label / "preflight.json"
    if not evidence["ready"]:
        name = BATCH / label / ("incomplete-" + datetime.now().strftime("%H%M%S") + ".json")
    write(name, info)
    log(f"{label} 离线预检 {name.name} ready={evidence['ready']}。接口与算法测试，不计真实任务。")
    print(name, evidence["ready"], evidence["errors"], flush=True)


def live(label):
    f = BATCH / label
    store, p = blank(label)
    pre = load(f / "preflight.json")
    model = ApiyiModel.from_agent_config(settings())
    host = target(model)
    if not (
        pre["offline"]["ready"]
        and pre["project"] == fingerprint(p)
        and host == pre["host"]
        and pre["model"] == model.name
    ):
        raise ValueError("offline checks do not match")
    if label != "small":
        previous = "small"
        assert load(BATCH / previous / "audit.json")["accepted"]
    if pre.get("area_mode") != os.environ.get("MEDIPLAN_ROOM_TARGETS"):
        raise ValueError("preflight target profile differs")
    run = f / "cold"
    run.mkdir()
    goal = (
        LABELS[label]
        + "。用已冻结场地、房表与行程做一个自主首层方案。请由 Analyst 确认，Topology 对比两类先验并决定建筑和组团组织，Layout 批量试排。按实际使用解释，选案取得真实交付回执。不可越过医疗与几何检查，失败交还证据。"
    )
    args = ["mediplan.py", "--db", str(store.path), "--events", "start", goal, "--task-steps", str(STEPS)]
    write(
        run / "start.json",
        dict(
            time=str(datetime.now()),
            mode=MODE,
            host=host,
            model=model.name,
            project=pre["project"],
            trace=False,
            args=args,
            cap=STEPS,
            input_sha256=sha256((f / "input.json").read_bytes()).hexdigest(),
        ),
    )
    log(label + " 启动唯一冷启动，Tokease，68 步上限。")
    with (run / "events.jsonl").open("xb") as err, (run / "result.json").open("xb") as out:
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", *args],
            cwd=ROOT,
            env=os.environ | dict(MEDIPLAN_SCALE_RUN="authorized"),
            stdout=out,
            stderr=err,
        )
    result = load(run / "result.json") if (run / "result.json").stat().st_size else {}
    end = dict(
        time=str(datetime.now()),
        exit=proc.returncode,
        status=result.get("status"),
        steps=result.get("budget"),
        delivery=result.get("delivery"),
        versions={k: v[0] for k, v in store.read(ALL).items()},
    )
    with (run / "handoff.json").open("xb") as out, (run / "handoff-errors.log").open("xb") as err:
        end["handoff"] = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "mediplan.py", "--db", str(store.path), "handoff"],
            cwd=ROOT,
            stdout=out,
            stderr=err,
        ).returncode
    write(run / "end.json", end)
    log(label + " " + str(end))
    print(end)


if __name__ == "__main__":
    mode, label = sys.argv[1:]
    if label not in LABELS:
        raise ValueError(label)
    local_env()
    os.environ["MEDIPLAN_BUILDING_EXPERIMENT"] = MODE
    if label == "large":
        os.environ["MEDIPLAN_ROOM_TARGETS"] = "programme-area/1"
    else:
        os.environ.pop("MEDIPLAN_ROOM_TARGETS", None)
    if mode != "live":
        sys.addaudithook(offline)
    {"prepare": prepare, "check": check, "live": live}[mode](label)
