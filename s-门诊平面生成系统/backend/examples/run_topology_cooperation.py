"""Replay a synthetic mixed request with the configured chat service and local topology agent."""

import argparse
import json
from pathlib import Path
import subprocess
import sys


BACKEND = Path(__file__).resolve().parents[1]
REQUEST = ("这是虚构教学门诊。请先编一份首层空间清单草稿，列分诊室、诊室、处置室、医护工作室各一间，"
           "面积暂估即可。然后直接用这份草稿做候选拓扑，患者与医护流线分开。"
           "本轮不查案例和规范，不出几何平面。")


def invoke(mode, source, *, online=False):
    cmd = [sys.executable, "-X", "utf8", str(BACKEND / "run.py"), mode, "--pipe"]
    if online:
        cmd.append("--allow-api")
    process = subprocess.run(cmd, input=json.dumps(source, ensure_ascii=False), capture_output=True,
                             encoding="utf-8", timeout=300)
    events = [json.loads(line) for line in process.stdout.splitlines() if line.strip()]
    if not events or process.returncode or events[-1].get("kind") != "result":
        raise RuntimeError(f"{mode}: {events[-1] if events else process.stderr}")
    return events[:-1], events[-1]


def replay():
    events, result = invoke("coordinate", dict(message=REQUEST, client_actions=True, topology_graphs=True), online=True)
    actions = [row["action"] for row in events if row.get("event") == "call"]
    drafts = [row["result"]["draft"] for row in events if row.get("event") == "returned"
              and row["action"] == "propose_floor" and "draft" in row["result"]]
    task = result.get("topology_task") or {}
    if len(drafts) != 1 or task.get("action") != "start_topology":
        raise RuntimeError(f"Expected a draft and topology assignment; actions={actions}, "
                           f"final={result.get('action')}, message={result.get('message')}")
    draft = drafts[0]
    _, design = invoke("topology", dict(floor_draft=draft, topology_task=task))
    graph = design["topology"]
    if "separate_flows" not in graph["input"].get("preferences", []) or not any(
            "@route/staff" in e["pair"] and e["modes"] == ["staff"] for e in graph["edges"]):
        raise RuntimeError(f"Expected a staff route; status={graph['status']}, questions={graph['questions']}")
    outcomes = {"awaiting_review": "待确认拓扑", "awaiting_input": "待补资料"}
    if graph["status"] not in outcomes or graph["handoff"]:
        raise RuntimeError(f"Expected abstract topology; status={graph['status']}, questions={graph['questions']}")
    if len({c["signature"] for c in graph["alternatives"] if c["eligible"]}) < 2:
        raise RuntimeError("Expected at least two distinct feasible networks for these four room functions")
    receipt = dict(action="start_topology", status=outcomes[graph["status"]], detail="初步图谱已返回。")
    _, reply = invoke("coordinate", dict(message=REQUEST, client_actions=True, topology_graphs=True, floor=draft,
                                         has_topology=True, topology=graph, design_result=receipt), online=True)
    if reply["action"] not in ("final", "ask"):
        raise RuntimeError(f"Unexpected action after the real topology receipt: {reply['action']}")
    return dict(synthetic_request=REQUEST, delegated=actions, draft_spaces=[
        dict(id=row["id"], name=row["name"], count=row["count"]) for row in draft["spaces"]],
        topology_task=task, status=graph["status"], questions=graph["questions"], preferences=graph["input"]["preferences"],
        roles={n["id"]: n["name"] for n in graph["nodes"] if n["kind"].endswith("corridor")},
        model=graph["model_status"], alternatives=[c["id"] for c in graph["alternatives"]],
        final_action=reply["action"], final_status=reply["status"], final_message=reply["message"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-api", action="store_true", required=True, help="Send the synthetic fixture to the configured model")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    record = replay()
    result = json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        with args.out.open("x", encoding="utf-8") as f:
            f.write(result + "\n")
    else:
        print(result)
    if record["status"] != "awaiting_review":
        raise SystemExit(f"Unresolved scope in the synthetic fixture: {record['questions']}")
