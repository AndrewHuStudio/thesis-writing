"""Real specialist sub-tasks on a projection of a published Analyst programme."""

import json
import os
import sqlite3
import sys
from uuid import uuid4

from agents.group_design import GroundRuntime, STANDARDS, progress
from core.model import ApiyiModel, encode
from core.observability import settings
from core.runtime import Agent
from core.store import Store
from core.tools import Tool, ToolError, object_schema
from core.workspace import ACCEPTANCE
from layout_engine.orthogonal import embed
from layout_engine.validation import fingerprint
from mediplan import load_prompt, graph_config
from tools.group_brief import ALL, BASE, BRIEF, ORG, POS, PROJECT, STUDY, current, forecast, make
from tools.group_design import ARTIFACTS, GENERATE, artifact
from tools.traffic_claims import commitments
from tools.traffic_design import context, topology_tools, TOPOLOGY
from tools.traffic_sections import PARTS
from .run import frozen


def project(source, service):
    with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as db:
        row = db.execute("SELECT value FROM artifact_revisions WHERE key=? AND revision=1", (BRIEF,)).fetchone()
        b = json.loads(row[0])
    p = b["problem"]
    if p != frozen("M"):
        raise ValueError("Expected the frozen M programme")
    rooms = {k: r for k, r in p["rooms"].items() if r["service"] == service}
    if not rooms:
        raise ValueError(service)
    trips = [t | dict(stops=[k for k in t["stops"] if k in rooms]) for t in p["trips"]]
    local = p | dict(rooms=rooms, trips=[t for t in trips if t["stops"]])
    clinical = b["clinical"]
    kinds = {k: clinical["rooms"][k] for k in rooms}
    req = [e for e in clinical["requirements"] if {e["a"], e["b"]} <= rooms.keys()]
    mapped = {k: r | dict(kind=kinds[k]["kind"]) for k, r in rooms.items()}
    prediction = forecast(mapped, model="Frequency") | dict(status="scored")
    return local, b | dict(
        problem=local, prediction=prediction, clinical=clinical | dict(
            rooms=kinds, requirements=req, project=fingerprint(local)),
        original_brief=fingerprint(b), service=service,
        waiting={k: v for k, v in b["waiting"].items() if k in rooms},
    )


def study(a, read):
    org = current(read, ORG, a["organization_revision"])
    intent = org["intent"]
    g = intent["graph"]
    edges = [dict(e) for e in g["relations"]]
    for edge in edges:
        if edge["type"] == "interface":
            edge["face"] = a[edge["b"][1:]]
    previous = read([STUDY])[STUDY][1]
    if previous and previous["intent"]["graph"] == g:
        before = previous["report"][0]["direction"]
        gates = [e["b"][1:] for e in edges if e["type"] == "interface"]
        if all(a[k] == before[k] for k in gates):
            raise ToolError("unchanged", "本图同接口方向已经试过，须改变实际端口方位或交回拓扑")
    site = dict(size=[30, 30], envelope=True, workers=1, first=True)
    result = embed(g | dict(relations=edges), intent["sizes"], site, budget=4, seed=0, attempts=5)
    ok = result["status"] == "verified"
    brief = dict(status=result["status"], direction=a, errors=[] if ok else [result["status"]])
    if ok:
        check = result["check"]
        commitments(intent, check)
        brief.update(actual=[[d["id"], d["a"], d["b"], d["kind"]] for d in result["plan"]["doors"]],
                     relaxed=check["relaxed"], service=check["service"], dimensions=result["plan"]["boxes"])
    else:
        brief["postcheck"] = [v["check"]["errors"][:2] for v in result.get("history", [])]
    sources = org["sources"] | {ORG: a["organization_revision"]}
    return make(sources, intent=intent, decision=a["decision"], report=[brief],
                trials=[result | dict(errors=brief["errors"])])


def run_task(folder, model, store, name, cycle, feedback):
    act = name == "topology"
    tags = {"operation": "organize", "brief_revision": 1} if act else {
        "operation": "compose", "organization_revision": store.read([ORG])[ORG][0]}
    side = {"enum": list("WSEN")}
    gates = {} if act else {e["b"][1:]: side for e in store.read([ORG])[ORG][1]["intent"]["graph"]["relations"]
                            if e["type"] == "interface"}
    tool = Tool(GENERATE.name, "局部嵌入，独立决定各实际接口所在侧 W/S/E/N。",
                object_schema(**BASE, organization_revision=POS, **gates),
                study, publishes=STUDY)
    tools = topology_tools(store, local=True) if act else (tool,)
    agent = Agent(name, "局部设计", "group/intent_local" if act else "group/intent_layout",
                  TOPOLOGY if act else (tool.name,), read_keys=ALL + (PARTS,))

    def status(state):
        data = store.describe(ALL)
        obs = dict(revisions={k: v[0] for k, v in data.items()}, completion_check=progress(store, state))
        return context(obs, data, name, store, local=True, evidence=state.get("evidence", ()))

    runtime = GroundRuntime(model, store, (agent,), tools, load_prompt=load_prompt,
                            artifacts=ARTIFACTS | {PARTS: artifact(["links", "groups", "missing"])},
                            completion_standards=STANDARDS, task_context=status, max_steps=14, history_bytes=12000)
    graph = runtime.graph(name)
    goal = ("局部独立试验，限当前科室。30米见方仅为试验上界。用 gate main 连接室内空间，"
            "不设整楼公共厅，不受整楼大厅面积约束。医护可从 main 或独立 staff 接口进入。"
            "有物流或污物必要站点时设相应 logistics 或 waste 接口。"
            "独立设计并核实本科室患者、内部和服务关系。现有房间无需重建，入口可直接设在可穿行候诊。"
            "按必要性控制开口数，避免把全部房间同时接多个交通空间。核对窗口服务起点和柜台背面的实际工作通路。"
            "检查同一对房间的权限，supply 已含 staff。不要将交通节点再标作候诊房。")
    if feedback:
        goal += "前次专业反馈要求修改关系或用途，请勿原样重交。" + feedback
    args = dict(goal=goal, task_type=name, task_scope=tags, task_budget=14)
    target = folder / f"{name}-{cycle}.json"
    result = graph.invoke(args, graph_config(str(uuid4())))
    keys = ("status", "result", "completion_result", "evidence", "messages", "steps", "stop_reason")
    target.write_text(encode(dict(model=model.name, input=args, **{k: result.get(k) for k in keys})), "utf8")
    print(folder.name, name, result["status"], result["steps"], result["result"][:140], flush=True)
    return result


def run(folder, source, service, model):
    folder.mkdir()
    p, brief = project(source, service)
    store = Store(folder / "local.sqlite3")
    store.seed({PROJECT: p, BRIEF: brief})
    feedback = ""
    for turn in range(2):
        topo = run_task(folder, model, store, "topology", turn, feedback)
        if topo["status"] != "completed":
            return False
        layout = run_task(folder, model, store, "layout", turn, "")
        if layout["status"] == "completed":
            return True
        if layout["status"] != "blocked":
            break
        feedback = layout["result"]
    return False


if __name__ == "__main__":
    os.environ["MEDIPLAN_BUILDING_EXPERIMENT"] = "cluster"
    source = ACCEPTANCE / "sites-1223" / sys.argv[1] / "M.sqlite3"
    out = ACCEPTANCE / sys.argv[2]
    out.mkdir(parents=True)
    model = ApiyiModel.from_agent_config(settings())
    values = [run(out / s, source, s, model) for s in sys.argv[3:]]
    if not values or not all(values):
        raise SystemExit(1)
