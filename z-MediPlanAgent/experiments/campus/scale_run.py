"""Isolated 05 experiments on the regular CLI. 'prepare' and 'check' never start a model."""

import json
import sys
import os
import subprocess
from datetime import datetime

from core.workspace import ACCEPTANCE, ROOT
from core.store import Store
from core.model import encode, ApiyiModel
from core.observability import settings
from layout_engine.validation import fingerprint
from mediplan import (
    main as cli,
    mediplan,
    SqliteSaver,
    PackedCheckpoints,
    graph_config,
    load_prompt,
    ROLE_STEP_BUDGETS,
)
from agents.scale_design import KEYS, MODEL, MODE, runtime, target, safe_payload, access_basis, typology
from tools.group_brief import PROJECT, BRIEF
from tools.traffic_draft import blank, needs
from tools.clinical import conditions
from tools.clinical_program import predict
from .scale_tasks import LABELS, programme, validate_task, brief_text

BATCH = ACCEPTANCE / "05-1223"
STEPS = 68


def local_env():
    os.environ.update(
        MEDIPLAN_BUILDING_EXPERIMENT=MODE,
        MEDIPLAN_ACCESS_MODEL="Frequency",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        LANGCHAIN_TRACING="false",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONHASHSEED="0",
    )
    os.environ.pop("MEDIPLAN_SCALE_RUN", None)


def offline(event, args):
    if event == "socket.connect":
        raise PermissionError("05 offline preflight")


def write(path, value):
    with path.open("x", encoding="utf8", newline="\n") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)


def load(path):
    return json.loads(path.read_bytes())


def log(message):
    with (BATCH / "progress.md").open("a", encoding="utf8") as fp:
        fp.write(f"{datetime.now()} {message}\n")


def plan(label):
    goal = (
        f"{LABELS[label]}。从当前冻结的功能与场地空白起案。由专业角色自主决定公共组织、组团和科内接入，"
        "结合本版两类先验及真实试排反馈，交付有版本回执的完整首层。列出检查回诊、医护和洁污流线的实际代价。"
        "预算共68步，失败如实交还，勿重复不变的提交。"
    )
    return ["--db", str(BATCH / label / "project.sqlite3"), "--events", "start", goal, "--task-steps", str(STEPS)]


def seed(label):
    p = programme(label)
    digest = validate_task(label, p)
    folder = BATCH / label
    folder.mkdir(exist_ok=False, parents=True)
    with (folder / "任务书.md").open("x", encoding="utf8") as f:
        f.write(brief_text(label, p))
    write(folder / "input.json", {PROJECT: p})
    write(
        folder / "request.json",
        dict(
            project=digest,
            label=label,
            arguments=plan(label),
            model=MODEL,
            host="tokease.cn",
            mode=MODE,
            trace=False,
        ),
    )
    assert cli(["--db", str(folder / "project.sqlite3"), "seed", str(folder / "input.json")]) == 0
    log(f"{label} 冻结委托 {len(p['rooms'])} 间，{len(p['trips'])} 行程，{digest}。")


def pristine(label):
    folder = BATCH / label
    db = folder / "project.sqlite3"
    if not db.is_file():
        raise FileNotFoundError(db)
    store = Store(db)
    state = store.read(KEYS)
    n, p = state[PROJECT]
    check = load(folder / "request.json")
    if n != 1 or p != programme(label) or p != load(folder / "input.json")[PROJECT]:
        raise ValueError("changed commission")
    if check["project"] != fingerprint(p) or check["arguments"] != plan(label):
        raise ValueError("changed command")
    if any(v[0] for k, v in state.items() if k != PROJECT):
        raise ValueError("nonempty project")
    with SqliteSaver.from_conn_string(str(db)) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        saver.setup()
        if next(saver.list(None, limit=1), None):
            raise ValueError("existing task")
    return store, p


def preflight(label):
    folder = BATCH / label
    store, p = pristine(label)
    roles = runtime(None, store, load_prompt, agent_step_budgets=ROLE_STEP_BUDGETS)
    with SqliteSaver.from_conn_string(str(store.path)) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        graph = mediplan(None, store, checkpointer=saver)
        assert not graph.get_state(graph_config("empty-" + label)).values
        nodes = list(graph.nodes)
        assert {"specialist_" + k for k in ("analyst", "topology", "layout")} <= set(nodes)
        assert not any("reviewer" in v for v in nodes)
    tools = {k: list(a.tools) for k, a in roles.agents.items()}
    assert set(tools) == {"lead", "analyst", "topology", "layout"}
    assert tools["topology"] == ["consult_access", "edit_traffic", "organize_ground_floor"]
    assert "concept" in roles.tools["organize_ground_floor"].parameters["properties"]
    assert "typology_review" in roles.tools["organize_ground_floor"].parameters["properties"]
    views = {}
    for who, kind, scope in [
        ("lead", "ground_delivery", dict(operation="design")),
        ("analyst", "requirements", dict(operation="program")),
    ]:
        state = dict(agent=who, completion_type=kind, completion_scope=scope, evidence=[])
        obs = roles.task_context(state)
        a = roles.agents[who]
        active = roles.scoped_tools(state, roles.registry(a, who == "lead"))
        assert not set(active) & {"read_state", "read_artifact"}
        details = [x.definition() for x in active.values()]
        safe_payload([load_prompt(a.prompt), obs], details)
        views[who] = dict(tools=list(active), size=len(encode(obs).encode()))
    profile = conditions(p, [], "capacity")
    mapped = {k: r | dict(kind=profile["rooms"][k]["kind"]) for k, r in p["rooms"].items()}
    pred = predict(mapped)
    # No Analyst proposal and no publication. Only inspect type mapping and the actual local prediction.
    check = dict(
        problem=p,
        prediction=pred,
        clinical=profile | dict(requirements=[]),
        sources={PROJECT: 1},
        engine="independent",
    )

    def read(keys):
        values = {PROJECT: (1, p), BRIEF: (1, check)}
        return {k: values[k] for k in keys}

    auth = access_basis(dict(brief_revision=1), read, typology())
    safe_payload([auth], [x.definition() for x in roles.tools.values()])
    assert len(encode(auth).encode()) < 48000
    empty = blank(check, 1)
    assert not any(empty[k] for k in ("links", "hubs", "gates", "uses"))
    assert len(needs(check)) == len(p["rooms"])
    assert pred["model"] == "Frequency" and pred["checkpoint_sha256"]
    host = target(ApiyiModel.from_agent_config(settings()))
    pristine(label)
    return dict(
        status="offline_only",
        project=validate_task(label, p),
        source="project r1 only",
        nodes=nodes,
        authorizations=tools,
        view_check=views,
        room_count=len(p["rooms"]),
        trips=len(p["trips"]),
        external_calls=0,
        store=str(store.path.relative_to(BATCH)),
        empty_checkpoints=True,
        host=host,
        initial_contacts=len(empty["links"]),
        prediction=auth,
        checkpoint=pred["checkpoint_sha256"],
        frequency_input=pred["input_sha256"],
        clinical_taxonomy=profile["taxonomy"],
        disclaimer="无模型、无草稿提交、无几何。按无纠错分类验证预测输入。实际任务以正式版本为准。",
    )


def check(label):
    folder = BATCH / label
    result = preflight(label)
    write(folder / "preflight.json", result)
    n = len(result["prediction"]["candidates"])
    print(label, "offline", result["room_count"], result["trips"], n, flush=True)
    log(
        f"{label} 正常入口空库、独立检查点及四角色权限通过。离线 Frequency {n} 条，三类脱敏组织联系。无模型调用。"
    )


def live(label):
    folder = BATCH / label
    store, p = pristine(label)
    prior = load(folder / "preflight.json")
    if prior["project"] != fingerprint(p) or prior["status"] != "offline_only":
        raise ValueError("preflight missing")
    model = ApiyiModel.from_agent_config(settings())
    target(model)
    run = folder / "cold"
    run.mkdir(exist_ok=False)
    args = [sys.executable, "-B", "-X", "utf8", "mediplan.py", *plan(label)]
    write(
        run / "start.json",
        dict(
            time=str(datetime.now()),
            args=args[4:],
            project=prior["project"],
            model=model.name,
            trace=False,
            max_steps=STEPS,
        ),
    )
    log(f"{label} 开始唯一正式冷启动，独立新库，已禁用外部追踪。")
    with (run / "events.jsonl").open("xb") as err, (run / "result.json").open("xb") as out:
        proc = subprocess.run(
            args,
            cwd=ROOT,
            env=os.environ | dict(MEDIPLAN_SCALE_RUN="authorized"),
            stdout=out,
            stderr=err,
            check=False,
        )
    output = load(run / "result.json") if (run / "result.json").stat().st_size else {}
    summary = dict(
        time=str(datetime.now()),
        exit=proc.returncode,
        status=output.get("status"),
        stop=output.get("stop_reason"),
        steps=output.get("budget"),
        versions={k: r[0] for k, r in store.read(KEYS).items()},
    )
    if output.get("delivery", {}).get("current"):
        with (run / "handoff.json").open("xb") as out, (run / "handoff-errors.log").open("xb") as err:
            result = subprocess.run(
                [sys.executable, "-B", "mediplan.py", "--db", str(store.path), "handoff"],
                stdout=out,
                stderr=err,
                check=False,
                cwd=ROOT,
            )
        summary["handoff"] = result.returncode == 0
    write(run / "end.json", summary)
    print(label, summary, flush=True)
    log(f"{label} {summary}")


def main():
    mode, *names = sys.argv[1:]
    local_env()
    if mode not in ("prepare", "check", "live") or any(k not in LABELS for k in names):
        raise ValueError("prepare/check/live small|medium|large")
    if mode == "live":
        if len(names) != 1:
            raise ValueError("one independently authorized cold start at a time")
        return live(names[0])
    sys.addaudithook(offline)
    for label in names or LABELS:
        if mode == "prepare":
            seed(label)
        else:
            check(label)


if __name__ == "__main__":
    main()
