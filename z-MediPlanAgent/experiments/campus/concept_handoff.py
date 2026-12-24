"""Isolated real-role handoff on two service units. No whole-hospital run or historical plan."""

from dataclasses import replace
import json
import os
import sys
from uuid import uuid4

from core.workspace import ACCEPTANCE
from core.store import Store
from core.model import ApiyiModel, encode
from core.observability import settings
from agents.group_design import GroundRuntime, STANDARDS, progress
from core.runtime import Agent
from mediplan import graph_config, load_prompt
from tools.traffic_design import context, design_tools
from tools.traffic_sections import PARTS
from tools.concept_design import tools
from tools.organization_examples import cards
from core.tools import SHORT_TEXT, object_schema
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, ALL
from tools.group_design import ARTIFACTS, artifact
from layout_engine.validation import fingerprint, measure
from .run import frozen


def projection():
    p = frozen("M")
    rooms = {k: r for k, r in p["rooms"].items() if r["service"] in ("B", "E")}
    trips = []
    for t in p["trips"]:
        pts = [k for k in t["stops"] if k in rooms]
        if pts:
            trips.append(t | dict(stops=["@", *pts, "@"]))
    site = p["layout_site"]
    gates = [a for a in site["entrance_anchors"] if a["id"] in {"main", "staff"}]
    net = sum(r["area"] for r in rooms.values())
    brief = p["brief"] | dict(room_net=net, adjust=[], sharing="两科候诊分室，入口厅沿用整楼容量。")
    return p | dict(
        rooms=rooms,
        trips=trips,
        layout_site=site | dict(entrance_anchors=gates),
        services={k: p["services"][k] for k in "BE"},
        brief=brief,
        gross=[net + brief["lobby"], p["gross"][1]],
        parent=fingerprint(p),
        commission="M 入口厅与内科、妇科局部投影，不作整楼验收",
    )


def registered(p, store):
    analyst = next(t for t in design_tools(p, store) if t.publishes == BRIEF)
    consult, edit, publish, study = tools(store)

    def consult_both(a):
        return consult.run(a) | dict(
            organization_examples=cards(),
            limits="access 仅表示标注联系，case 为研究者选定的局部公共子图，px 为原图像素，不能换算通行权限、门位或整楼形状。",
        )

    def record(a, read):
        result = publish.run(a, read)
        choice = a["case_review"]
        refs = {x["case"]: x["source"] for x in cards()}
        result["intent"]["case_review"] = choice | dict(source=refs.get(choice["case"]))
        return result

    cases = replace(
        consult, run=consult_both, description=consult.description + " 同时查三组实测公共空间组织关系。"
    )
    params = object_schema(
        **publish.parameters["properties"],
        case_review=object_schema(case={"enum": ["02", "06", "09", "none"]}, reason=SHORT_TEXT),
    )
    issue = replace(publish, parameters=params, run=record)
    return dict(analyst=(analyst,), topology=(cases, edit, issue), layout=(study,))


def run(folder):
    folder.mkdir(exist_ok=False, parents=True)
    os.environ.update(MEDIPLAN_BUILDING_EXPERIMENT="cluster", MEDIPLAN_ACCESS_MODEL="Frequency")
    model = ApiyiModel.from_agent_config(settings())
    p = projection()
    store = Store(folder / "local.sqlite3")
    store.seed({PROJECT: p})
    selected = registered(p, store)
    for name, budget in [("analyst", 5), ("topology", 16), ("layout", 4)]:
        tasks = selected[name]
        kind, scope = {
            "analyst": ("requirements", dict(operation="program")),
            "topology": ("topology", dict(operation="organize", brief_revision=store.read([BRIEF])[BRIEF][0])),
            "layout": ("layout", dict(operation="compose", organization_revision=store.read([ORG])[ORG][0])),
        }[name]

        def view(state):
            data = store.describe(ALL)
            obs = dict(
                revisions={k: v[0] for k, v in data.items()},
                completion_check=progress(store, state),
                commission=p["commission"],
                gates=["main 西", "staff 北"],
                lobby=p["brief"]["lobby"],
                frozen=dict(sharing=p["brief"]["sharing"], lobby=p["brief"]["lobby"]),
                delegation_scope="局部实验",
                trips=p["trips"],
                rooms=p["rooms"],
            )
            if name == "analyst":
                from tools.clinical_program import context as clinical

                return clinical(obs, data, name, cluster=True)
            obs.pop("rooms")
            obs["basis"] = data[BRIEF][1]["criteria"]
            obs = context(obs, data, name, store, evidence=state.get("evidence", ()))
            if data[ORG][1]:
                obs["building"] = data[ORG][1]["intent"].get("building")
            return obs

        role = Agent(
            name, "局部协同试验", "group/intent_" + name, tuple(t.name for t in tasks), read_keys=ALL + (PARTS,)
        )
        agent = GroundRuntime(
            model,
            store,
            (role,),
            tasks,
            load_prompt=load_prompt,
            artifacts=ARTIFACTS | {PARTS: artifact(["links", "groups", "missing"])},
            completion_standards=STANDARDS,
            task_context=view,
            max_steps=budget,
            history_bytes=16000,
        )
        instruction = {
            "analyst": "按实际房间、行程和患者使用编制局部任务书，不决定门位。",
            "topology": "自行构思公共层级、组团接入和通行。先 consult_access。只设 main、staff，不设物流或污物。"
            "public 组主厅下限 200，area 为净面积，短边应与柱跨协调。两科分室候诊。"
            "比较 consult_access 中的案例公共空间联系，结合分配、回诊和后勤差异自行取舍，用 case_review 说明适配或不适用。"
            "用 organize_ground_floor 提交 concept。catchments 写实际组号数组，near 写组号对。"
            "可在 flexible 明确授权科内部分未承诺直门改经诊廊。是否使用由你判断。",
            "layout": "按已发布 concept 选择一次 study_ground_floor 的求解条件。几何受约束后可在已有授权内调整科室。"
            "按实际结果汇报使用路径或交还冲突，不要人为改关系。",
        }[name]
        goal = p["commission"] + "。仅此一次局部交接，按本次工具字段执行。" + instruction
        args = dict(goal=goal, task_type=kind, task_scope=scope, task_budget=budget)
        with (folder / f"{name}-request.json").open("x", encoding="utf8") as dst:
            json.dump(dict(model=model.name, input=args), dst, ensure_ascii=False)
        result = agent.graph(name).invoke(args, graph_config(str(uuid4())))
        fields = ("status", "result", "completion_result", "evidence", "messages", "steps", "stop_reason")
        with (folder / f"{name}.json").open("x", encoding="utf8") as dst:
            dst.write(encode(dict(model=model.name, input=args, **{k: result.get(k) for k in fields})))
        print(name, result["status"], result["steps"], flush=True)
        if result["status"] != "completed":
            return False
        if name == "analyst":
            prediction = store.read([BRIEF])[BRIEF][1]["prediction"]
            if prediction.get("model") != "Frequency" or not prediction.get("candidates"):
                print("No Frequency result", flush=True)
                return False
    study = store.read([STUDY])[STUDY][1]
    plan = study["trials"][0]["plan"]
    check = measure(p, study["intent"], plan)
    with (folder / "measured.json").open("x", encoding="utf8") as dst:
        json.dump(check, dst, ensure_ascii=False)
    return not check["errors"]


if __name__ == "__main__":
    if not run(ACCEPTANCE / sys.argv[1]):
        raise SystemExit(1)
