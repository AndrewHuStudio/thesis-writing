"""Offline Layout14 collaboration regression. Scripted model replies, real V2 graph and tools."""

import argparse
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.model import decode, encode
from core.store import Store
from core.workspace import ACCEPTANCE, ROOT
from experiments.layout10.live import write
from experiments.layout12.commissions import request
from mediplan import graph_config
from tools.layout14.agents import MILESTONES, bundle, reassess
from tools.layout_geometry.audit import fingerprint

OUT = ACCEPTANCE / "layout14/agents"


class RegressionModel:
    """Exercise one known feedback exchange. This test double never consumes a provider credential."""

    def __init__(self, forms):
        self.forms = forms
        self.calls = []

    def complete(self, messages, tools, publish):
        contract = decode(messages[0]["content"].rsplit("Current task completion standard: ", 1)[1])
        names = {tool["function"]["name"] for tool in tools}
        state = contract["project_work"]
        last = messages[-1]
        receipt = decode(last["content"]) if last["role"] == "tool" else None
        if receipt and (not receipt["ok"] or receipt["data"].get("status") == "blocked"):
            name, args = self.finish("专业任务受阻，保留既有成果并停止依赖它的工作。", "blocked")
        else:
            name, args = self.choose(names, state)
        if name not in names:
            raise RuntimeError(f"Required tool unavailable: {name}")
        self.calls.append({"tool": name, "args": args, "versions": state["revisions"]})
        call = {
            "type": "function",
            "id": f"v2_{len(self.calls)}",
            "function": {"name": name, "arguments": encode(args)},
        }
        return {"role": "assistant", "content": "", "tool_calls": [call]}

    @staticmethod
    def finish(message, status="completed"):
        return "finish", {"status": status, "message": message}

    @staticmethod
    def delegate(agent, assignment):
        return "delegate", {"agent": agent, "assignment": assignment, "task_scope": {}}

    def choose(self, names, state):
        rev = state["revisions"]
        review = state.get("review")
        choices = state.get("study", [])
        if "delegate" in names:
            if not rev["program"]:
                return self.delegate("analyst", "核对各科诊室数量，编制共享服务及辅助用房。")
            if not rev["organization"]:
                return self.delegate("topology", "确定用于对照的空间组织。")
            if not rev["study"]:
                return self.delegate("layout", "按任务书和组织方案试排，记录柱网与路径。")
            if not rev["selection"]:
                return self.finish("本轮没有可供审查的平面。", "blocked")
            if not review:
                return self.delegate("reviewer", "独立复算当前实体、柱网与流线。")
            if review["verdict"] == "accept":
                return self.finish("已完成研究审查，保留警告和适用范围。")
            if rev["selection"] == 1 and len(choices) > 1:
                return self.delegate("layout", "根据审查反馈改选另一种组织，保留首次审查。")
            return self.finish("没有可供继续复核的不同方案。", "blocked")

        if "develop_program" in names and not rev["program"]:
            return "develop_program", {
                "expected_revision": 0,
                "central": False,
                "decision": "按委托服务量核定任务书。",
            }
        if "organize_care" in names and not rev["organization"]:
            return "organize_care", {
                "expected_revision": 0,
                "forms": self.forms,
                "decision": "指定对照构思并保留入口。",
            }
        if "explore_building" in names:
            if not rev["study"]:
                return "explore_building", {
                    "expected_revision": 0,
                    "stitched": True,
                    "decision": "相邻辅助间共用后边界。",
                }
            if not choices:
                return self.finish("未形成可选平面，保留试排记录。", "blocked")
            if not rev["selection"] or review:
                return "select_plan", {
                    "expected_revision": rev["selection"],
                    "candidate": rev["selection"] + 1,
                    "decision": "按对照顺序提交实体复核，保留不通过的样本。",
                }
        if "assess_plan" in names and not review:
            selection = state["selection"]["summary"]
            reject = not selection["ok"] or (rev["review"] == 0 and len(choices) > 1)
            concerns = []
            if reject and selection["ok"]:
                n = selection["staff_wait"]
                concerns.append(f"当前选案有 {n} 条员工路径穿过候诊区，请改选其他组织复核，并比较患者全程。")
            return "assess_plan", {
                "expected_revision": rev["review"],
                "verdict": "revise" if reject else "accept",
                "return_to": "layout" if reject else "none",
                "concerns": concerns,
                "decision": "按本版真实几何核对柱、家具、诊室及实际行程。",
            }
        return self.finish("专业成果已发布。")


def verify(store, state):
    entries = store.describe(list(MILESTONES))
    approved = entries["program"][1]
    study = entries["study"][1]
    chosen = entries["selection"][1]
    review = entries["review"][1]
    result = {
        "revisions": {k: r for k, (r, _, _) in entries.items()},
        "stale": [k for k, (_, _, stale) in entries.items() if stale],
        "status": state["status"],
        "completion": state.get("completion_result"),
        "comparison": study["comparison"] if study else [],
        "accepted": False,
    }
    if review and chosen:
        i = chosen["candidate"] - 1
        case, plan = study["method"]["cases"][i], study["plans"][i]
        issues, report, measured = reassess(approved["case"], case, plan)
        if review["selected"] != fingerprint(plan) or chosen["digest"] != fingerprint(plan):
            raise ValueError("Selection and independently reread plan disagree")
        if review["metrics"] != {"layout": report["metrics"], "grid": measured["metrics"]}:
            raise ValueError("Reread audit disagrees with reviewer")
        result.update(
            issues=issues,
            warnings=measured["metrics"].get("warnings", []),
            verdict=review["verdict"],
            accepted=not result["stale"]
            and not issues
            and review["verdict"] == "accept"
            and not review["issues"],
        )
    if (result["status"] == "completed") != result["accepted"]:
        raise ValueError("Inconsistent lead delivery")
    return result


def hashes():
    patterns = [
        "core/*.py",
        "agents/*.py",
        "mediplan.py",
        "prompts/layout12*.md",
        "prompts/runtime.md",
        "tools/layout14/*.py",
        "tools/layout12/*.py",
        "tools/layout10/agents*.py",
        "experiments/layout14/live.py",
        "experiments/layout12/commissions.py",
    ]
    return {
        p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
        for pattern in patterns
        for p in sorted(ROOT.glob(pattern))
    }


def run(folder, client, forms):
    folder.mkdir(parents=True, exist_ok=False)
    task_id = str(uuid4())
    task = {
        "task_type": "commission",
        "goal": "验证门诊首层任务书、组团、联合柱网与复审的交接。",
        "task_scope": {},
        "task_budget": 42,
    }
    model = RegressionModel(forms)
    store = Store(folder / "project.sqlite3")
    store.seed({"project": client})
    runtime = bundle(model, store)
    config = graph_config(task_id)
    initial = hashes()
    write(folder / "input.json", client)
    write(
        folder / "run.json",
        {
            "task_id": task_id,
            "task": task,
            "model": "scripted",
            "provider": None,
            "forms": forms,
            "seed": None,
            "sources": initial,
            "started": datetime.now(UTC).isoformat(),
        },
    )
    with (
        SqliteSaver.from_conn_string(str(store.path)) as saver,
        tracing_context(enabled=False),
        (folder / "events.jsonl").open("x", encoding="utf8") as events,
    ):
        graph = runtime.graph("lead", checkpointer=saver)
        for namespace, event in graph.stream(
            task, config, stream_mode="custom", subgraphs=True, durability="sync", version="v1"
        ):
            events.write(encode(dict(event, namespace=namespace)) + "\n")
            events.flush()
        state = graph.get_state(config).values
    write(folder / "calls.json", model.calls)
    write(folder / "artifacts.json", store.describe(list(MILESTONES)))
    write(folder / "evidence.json", state["evidence"])
    result = verify(store, state)
    after = hashes()
    result.update(
        executions=Counter(x["agent"] for x in state["evidence"] if x.get("artifact")),
        changed_files=[k for k, v in initial.items() if after.get(k) != v],
    )
    if result["revisions"]["review"] >= 2:
        first, stale, dependencies = store.read_revision("review", 1)
        result["first_review"] = {
            "stale": stale,
            "sources": dependencies,
            "verdict": first["verdict"],
            "issues": first["issues"],
            "changed_geometry": (first["geometry"] != store.read(["review"])["review"][1]["geometry"]),
        }
        write(folder / "review01.json", first)
    write(folder / "result.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forms", nargs="+", default=["street", "forum"])
    parser.add_argument("--count", type=int, default=2)
    args = parser.parse_args()
    client = request("V2", count=args.count, access="staff")
    folder = OUT / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    print(folder, flush=True)
    result = run(folder, client, args.forms)
    print(encode(result), flush=True)
    if not result["accepted"] or result["changed_files"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
