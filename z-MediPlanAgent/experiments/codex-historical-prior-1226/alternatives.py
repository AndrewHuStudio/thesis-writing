"""Counterfactual registration exercise for one frozen task, separate from the four arms."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import networkx as nx

from candidate import HERE, prepare, verify
from trial import Script, task, record, offline, check, cite, STEPS

# Three human-specified public graphs for the same two assigned services. No dispatch by room attributes.
CHOICES = {
    "direct": ([["arrival_main","arrival_side"]], "保留两处到达节点间的直接接入，核对影像往返。"),
    "intermediate": ([["arrival_main","transfer"],["transfer","arrival_side"]],
                     "保留两处到达节点，在其间设一处可共享的中转点，核对分流。"),
    "cycle": ([["arrival_main","transfer"],["transfer","arrival_side"],["arrival_main","arrival_side"]],
              "比较经中转节点和直达两种走法。保留直达边，核对回诊与初诊是否可以分流。"),
}


class Manual(Script):
    invalid = None
    rejected = None

    def flow(self, c, topo):
        for name, args in super().flow(c, topo):
            if name == "consult_history" and self.role == "layout":
                args["queries"][2] = dict(topic="space", label="consultation")
            if name == "organize_ground_floor":
                evidence = self.facts["topology"][0]
                stat = evidence["metrics"]["cycle_rank"]
                args["history_review"][0] = cite(
                    evidence, "cycle_rank", ["main","side"], "prefer",
                    f"历史厅廊图环秩原始范围{stat['raw_range']}。本案有内科往返影像和影像独立到达，"
                    "保留两条到达责任，比较有环和无环，不按出现频率选案。",
                    self.proposal)
                args["decision"] = self.proposal
            if name == "study_ground_floor":
                evidence = self.facts["layout"][0]
                stat = evidence["metrics"]["to_consult"]
                rooms = c["rooms"]
                ratio = rooms["M05:01"]["area"]/rooms["M01:01"]["area"]
                args["history_review"][0] = cite(
                    evidence, "to_consult", ["M05:01","M01:01"], "reject",
                    f"历史候诊与同图诊室中位面积之比，来源中位数为{stat['source_quantiles'][2]}。"
                    f"委托两房名义面积比为{ratio}，不能以历史中位数改写净面积和临床范围。",
                    "保留内科候诊与诊室的任务书面积，复核中转与分配段的穿行冲突。")
                args["decision"] = "核验本版组织，保留已声明的面积和医护接入；不求解。"
                subjects, quartile = self.aspect_probe
                aspect = self.facts["layout"][2]
                choice = cite(aspect, "aspect", subjects, "prefer",
                    "另测离散程度与逐房适用性，明确选择一个历史分位用于敏感性检查。",
                    "仅提供指定房号的形状参考，不据此修改诊室面积、位置和门的权限。")
                args["history_review"].append(dict(choice, aspect_reference=quartile))
            yield name, args

    def complete(self, messages, tools, publish):
        if self.invalid:
            receipt = json.loads(messages[-1]["content"])
            check(not receipt["ok"] and receipt["error"]["code"] == "history_citation", receipt)
            self.rejected = receipt
            check(self.store.read(["ground_organization"])["ground_organization"][0] == 0,
                  "Invalid evidence produced an artifact")
            response, self.invalid = self.invalid, None
            return response
        response = super().complete(messages, tools, publish)
        call = response["tool_calls"][0]["function"]
        if call["name"] == "organize_ground_floor":
            self.invalid = response
            args = json.loads(call["arguments"])
            args["history_review"][0]["id"] = "H-not-a-receipt"
            return record("negative-citation", (call["name"], args))
        return response


def examine(variant, archive, folder):
    from core.store import Store
    from mediplan import mediplan, graph_config
    from tools.access_policy import digest
    from layout_engine.validation import fingerprint

    project, contract, intent = task(16)
    proposal = deepcopy(intent)
    links, text = CHOICES[variant]
    proposal["public_links"] = links
    if variant in ("intermediate", "cycle"):
        proposal["nodes"].append(dict(id="transfer", role="patient"))
    store = Store(folder/f"{variant}.sqlite3")
    store.seed({"project": project})
    driver = Manual("D", contract, proposal)
    driver.store, driver.proposal = store, text
    ids = intent["clinical_routes"][0]["clinics"]
    driver.aspect_probe = {"direct": (["M01:01"], "q1"), "intermediate": (ids,"q1"),
                           "cycle": (ids, "q3")}[variant]
    graph = mediplan(driver, store, history=(archive,"D"))
    state = graph.invoke(dict(goal="只核验显式组织干预，不生成平面", task_type="ground_delivery",
                              task_budget=STEPS), graph_config("counterfactual-"+variant))
    data = store.read(["ground_organization","ground_study","floor_layout"])
    check(state["status"] == "blocked" and data["floor_layout"][0] == 0 and driver.feedback, "delivery")
    o, study = data["ground_organization"][1], data["ground_study"][1]
    check(study["geometry_trial"] is None and o["intent"] == study["intent"], "different revision")
    check(all(o["intent"][k] == intent[k] for k in ("clinical_routes","groups")), "obligations changed")
    check(o["intent"]["required"] == contract["required"], "hard contacts changed")
    check({k:v["node"] for k,v in o["intent"]["gates"].items()} == intent["entrances"], "gate IDs")
    compiled = study["compiled"]
    check(compiled and compiled["compile_receipt"]["graph_sha256"] == fingerprint(compiled["graph"]),
          study["report"])
    network = nx.Graph()
    patient = {r["id"] for r in proposal["nodes"] if r["role"] == "patient"}
    edges = [r for r in compiled["graph"]["relations"] if {r["a"], r["b"]} <= patient]
    network.add_edges_from((r["a"], r["b"]) for r in edges)
    check({frozenset(k) for k in links} == {frozenset(k) for k in network.edges}, "links dropped")
    check(all(r["type"] == "open" and r["level"] == "must" and r["source"] == "topology" for r in edges),
          "public interface changed")
    advice = study["shape_advice"]
    check(not advice["applied"] and set(advice["rooms"]) == set(driver.aspect_probe[0]), "aspect scope")
    summary = dict(variant=variant, organization=o["intent"]["binding"],
                   advisory=advice["consumer"], limited=advice["limited"],
                   graph=compiled["compile_receipt"]["graph_sha256"], links=len(edges),
                   cycle_rank=len(nx.cycle_basis(network)), nodes=len(compiled["graph"]["nodes"]),
                   relations=len(compiled["graph"]["relations"]), negative_test=driver.rejected["error"]["code"],
                   floor=data["floor_layout"][0], blockers=study["report"][0]["errors"])
    return dict(summary=summary, input=digest(project), controller="manual counterfactual, no LLM",
                steps=len(driver.trace)+1, budget=STEPS, gates=o["intent"]["gates"], compiled_edges=edges,
                topical_decisions=o["history_review"], layout_review=study["history_review"],
                evidence=state["evidence"], feedback=driver.feedback, advice=advice)


if __name__ == "__main__":
    sys.addaudithook(offline)
    os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false", MEDIPLAN_ACCESS_MODEL="none",
                      MEDIPLAN_ACCESS_PACKAGE="legacy-74/1", MEDIPLAN_SCALE_RUN="denied", MEDIPLAN_LAYOUT_SOLVER="")
    with TemporaryDirectory(dir=HERE) as tmp:
        folder = Path(tmp)
        diff, hashes = prepare(folder)
        check(diff == (HERE/"registration.patch").read_text(encoding="utf8"), "Candidate mismatch")
        from history_service import Archive
        archive = Archive(HERE)
        results = [examine(name, archive, folder) for name in CHOICES]
        check(len({r["input"] for r in results}) == 1 and len({r["summary"]["graph"] for r in results}) == 3,
              "Not three different graph bindings with same commission")
        verify()
        if "--test" not in sys.argv:
            with (HERE/"manual_scoped.json").open("x", encoding="utf8") as f:
                json.dump(results, f, ensure_ascii=False, indent=2)
        print(json.dumps([r["summary"] for r in results]))
