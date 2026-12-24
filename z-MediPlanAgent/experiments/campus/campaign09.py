"""Opt-in, fresh projects and normal mediplan CLI, two guarded attempts per commission."""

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
from tools.brief09 import facts, program, vocabulary
import re
from agents.brief_design import MODE, runtime
from agents.scale_design import MODEL, target, access_basis, safe_payload
from tools.campus_patterns import patterns as typology, site_brief
from .scale_run import STEPS, local_env, offline, load, write

BATCH = ACCEPTANCE / "09-1224"
LABELS = {"small": "社区全科诊所", "medium": "中型综合医院门诊", "large": "大型综合医院门诊"}


def programme(label):
    name = LABELS[label]
    n = list(LABELS).index(label) + 1
    key = f"0{n}-{name}.md"
    path = ROOT.parent / "docs" / "任务书" / key
    assert (
        load(BATCH / "before.json")[str(__import__("pathlib").Path("../docs/任务书") / key)]
        == sha256(path.read_bytes()).hexdigest()
    )
    _, f, b, a = path.read_text(encoding="utf-8-sig").split("## ")
    functions = f.splitlines()[1].strip()
    beds = int(re.search(r"\d+", b)[0])
    total, *gross = map(int, re.findall(r"\d+", a.replace(",", "")))
    specialties = [k for k in ["全科", "内科", "外科", "骨科", "眼科", "耳鼻喉科"] if k in functions]
    site = "M" if beds else "S"
    boundary = load(ROOT / "experiments" / "campus" / "inputs" / (site + ".json"))[PROJECT]["layout_site"]
    c = dict(
        title=name,
        beds=beds,
        functions=functions,
        total_m2=total,
        floor_m2=gross or [total],
        specialties=specialties,
        assumption="仅模拟委托采用匿名场地与四类来向，非任务书限定位置。"
        + ("本层面积区间为策划目标" if beds else "约500平方米，模拟按400至600考察"),
    )
    assert (beds, total) == [(0, 500), (300, 40000), (800, 100000)][n - 1]
    return dict(
        campus=True,
        whole_design=True,
        spatial=True,
        commission=name,
        gross=gross or [400, 600],
        layout_site=boundary,
        demand=functions,
        commission09=c,
    )


def fixture(p):
    entries, req = vocabulary(p)
    req = req + [k + "候诊" for k in p["commission09"]["specialties"]]
    a = dict(
        rows=[k + " 1 14 22 1" for k in dict.fromkeys(req)],
        peak_hour=25,
        lobby_minutes=5,
        visit_minutes=55,
        escorts=0.4,
        lobby=42,
        project_revision=1,
        journeys=["挂号收费 " + p["commission09"]["specialties"][0] + "诊室"],
        **dict.fromkeys(
            ["decision", "assumptions", "workflows", "distribution", "arrival", "boundary"], "仅离线接口"
        ),
    )
    return program(a, lambda ks: {PROJECT: (1, p)})


def log(text):
    with (BATCH / "progress.md").open("a", encoding="utf8") as fp:
        fp.write(f"{datetime.now()} {text}\n")


def blank(label):
    folder = BATCH / label
    p = load(folder / "input.json")[PROJECT]
    db = folder / "project.sqlite3"
    assert db.is_file() and p == programme(label.split("/")[0])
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
    p = programme(label.split("/")[0])
    assert "rooms" not in p and "brief" not in p
    folder = BATCH / label
    folder.mkdir(parents=True)
    write(folder / "input.json", {PROJECT: p})
    assert cli(["--db", str(folder / "project.sqlite3"), "seed", str(folder / "input.json")]) == 0
    log(label + " 独立空库与无房表委托 " + fingerprint(p))


def check(label):
    store, p = blank(label)
    r = runtime(None, store, load_prompt)
    grants = {k: list(a.tools) for k, a in r.agents.items()}
    assert grants["topology"] == ["consult_access", "organize_ground_floor"]
    for name in ("lead", "analyst", "topology", "layout"):
        agent = r.agents[name]
        safe_payload([load_prompt(agent.prompt)], [r.tools[t].definition() for t in agent.tools])
    safe_payload([facts(p)], [])
    b = fixture(p)

    def read(keys):
        return {k: {PROJECT: (1, p), BRIEF: (1, b)}[k] for k in keys}

    prior = access_basis(dict(brief_revision=1), read, typology())
    safe_payload([prior], [])
    from .probe09 import probe

    evidence = probe(label.split("/")[0], b, prior)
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
        payload=[
            "场地、来向",
            "匿名功能、规模、自主拟议房表、面积、容量、行程",
            "六类脱敏关系统计",
            "Frequency 候选",
            "必要决策与工具摘要",
        ],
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

    if pre.get("area_mode") != os.environ.get("MEDIPLAN_ROOM_TARGETS"):
        raise ValueError("preflight target profile differs")
    run = f / "cold"
    run.mkdir()
    goal = (
        LABELS[label.split("/")[0]]
        + "。由 Analyst 自主提出房表、人数与容量假设，模拟策划采用。解析边界、来向及医疗工作关系，Topology 比较 Typology、取舍 Frequency 并独立提出整楼和科内图谱，Layout 解释模块并试排。首次失败退回具体冲突改组织，再交 Layout 同版复核一次。候选可用时由 Lead 评估选案。不可越过医疗与几何检查。"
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
    log(label + " 独立冷启动，Tokease，68 步上限。")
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


def setup():
    local_env()
    os.environ["MEDIPLAN_BUILDING_EXPERIMENT"] = MODE
    os.environ["MEDIPLAN_ROOM_TARGETS"] = "programme-area/1"


if __name__ == "__main__":
    mode, case, n = sys.argv[1:]
    if not __debug__ or case not in LABELS or n not in {"1", "2"} or STEPS != 68:
        raise ValueError("scope")
    if n == "2" and not (BATCH / case / "1/cold/end.json").exists():
        raise RuntimeError("finish first")
    setup()
    if mode != "live":
        sys.addaudithook(offline)
    key = case + "/" + n
    if mode == "preflight":
        if not (BATCH / key).exists():
            prepare(key)
        check(key)
    elif mode == "live":
        live(key)
    else:
        raise ValueError(mode)
