"""Read the Rhino panel and the observed execution of the same turn, or sync it to LangSmith."""

import argparse
import asyncio
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import sys
from uuid import UUID, uuid4, uuid5

from integrations.resources import ROOT, local_settings


def home():
    return Path(os.environ.get("MEDIPLAN_REVIEW_HOME") or
                Path(os.environ.get("LOCALAPPDATA", Path.home())) / "OutpatientRhino/review")


def read(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def save(file, value):
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = file.with_name(f"{file.name}.{uuid4().hex}.tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(file)


def requests(folder):
    records = []
    for path in folder.glob("*.json"):
        try:
            UUID(path.stem)
        except ValueError:
            continue
        entry = read(path)
        log = path.with_suffix(".jsonl")
        lines = log.read_bytes().splitlines(keepends=True) if log.exists() else []
        entry["events"] = [json.loads(line) for line in lines if line.endswith(b"\n")]
        end = folder / (path.stem + "-end.json")
        entry.update(read(end) if end.exists() else {"status": "unconfirmed"})
        records.append(dict(id=path.stem, **entry))
    return sorted(records, key=lambda r: r["started"])


def latest():
    starts = list((home() / "turns").glob("*/turn.json"))
    if not starts:
        raise ValueError("这台机器尚未记录 Rhino 交互。")
    return max(starts, key=lambda path: read(path)["started"]).parent


def summary(folder):
    turn = read(folder / "turn.json")
    panel = read(folder / "panel.json") if (folder / "panel.json").exists() else {}
    calls = []
    for request in requests(folder):
        steps = []
        nodes = {}
        for row in request["events"]:
            e = row.get("event", {})
            if row["kind"] == "node_start":
                nodes[row["id"]] = {"node": row["node"], "at": row["at"], "status": "unconfirmed"}
                steps.append(nodes[row["id"]])
            elif row["kind"] == "node_end" and row["id"] in nodes:
                node = nodes[row["id"]]
                delta = datetime.fromisoformat(row["at"]) - datetime.fromisoformat(node["at"])
                node.update(status=row.get("status") or ("failed" if row.get("error") else "returned"),
                            elapsed_ms=round(delta.total_seconds() * 1000))
                if row.get("error"):
                    node["error"] = row["error"]
            elif e.get("event") in ("call", "returned", "failed", "retry"):
                steps.append({k: e[k] for k in ("event", "action", "reason", "summary") if k in e})
        calls.append(dict(operation=request["operation"], status=request["status"], steps=steps,
                          error=request.get("error")))
    return dict(turn=turn, title=panel.get("title"), panel_recorded=bool(panel),
                panel_status=panel.get("status"), rows=panel.get("rows", []), written=panel.get("written"),
                snapshot_transcript=panel.get("transcript") if turn.get("kind") == "panel_snapshot" else None,
                calls=calls, cloud=read(folder / "cloud.json") if (folder / "cloud.json").exists() else None)


def panel_error(panel, calls):
    if panel.get("disposed"):
        return "面板已关闭，本轮面板结果未采集。"
    for row in reversed(panel.get("rows") or []):
        value = row.get("value")
        if isinstance(value, dict) and value.get("state") in ("未完成", "部分完成", "已取消"):
            return value.get("failedStep") or value["state"]
    for call in reversed(calls):
        if call["status"] in ("failed", "partial", "cancelled", "unconfirmed", "no_layout_found"):
            return call.get("error") or call["status"]
    return None


def add_request(root, call):
    child = root.create_child(call["operation"], run_id=UUID(call["id"]), inputs=call["request"],
                              start_time=datetime.fromisoformat(call["started"]))
    nodes, actions = {}, {}
    for index, row in enumerate(call["events"]):
        at = datetime.fromisoformat(row["at"])
        event = row.get("event", {})
        if row["kind"] == "node_start":
            parent = nodes.get(row.get("parent"), child)
            nodes[row["id"]] = parent.create_child(row["node"], run_id=UUID(row["id"]), start_time=at,
                                                   tags=["langgraph_node"])
        elif row["kind"] == "node_end" and row["id"] in nodes:
            nodes[row["id"]].end(end_time=at, outputs={"status": row.get("status"), "output_keys": row.get("output_keys", [])},
                                 error=row.get("error"))
        elif event.get("stage") == "coordinator" and event.get("event") == "call":
            action = event["action"]
            parent = next((node for node in reversed(list(nodes.values()))
                           if node.name == "coordinate" and node.end_time is None), child)
            actions[action] = parent.create_child(action, "tool", run_id=uuid5(child.id, str(index)),
                                                  start_time=at, inputs=event)
        elif event.get("event") in ("returned", "failed") and event.get("action") in actions:
            actions.pop(event["action"]).end(end_time=at, outputs=event, error=event.get("reason"))
    end = datetime.fromisoformat(call["ended"]) if call.get("ended") else root.end_time
    for span in [*nodes.values(), *actions.values()]:
        if span.end_time is None:
            span.end(end_time=end, error="执行结束回执缺失")
    child.end(end_time=end, outputs={"status": call["status"], "events": call["events"]},
              error=call.get("error") or (call["status"] if call["status"] in ("failed", "partial", "unconfirmed") else None))


def connection():
    from langsmith import Client
    key, project, endpoint = local_settings(ROOT, "LANGSMITH_API_KEY", "LANGSMITH_PROJECT", "LANGSMITH_ENDPOINT")
    if not key or not project:
        raise ValueError("缺少 LangSmith 项目或连接配置。")
    return Client(api_key=key, api_url=endpoint or None, auto_batch_tracing=False, timeout_ms=10000), project


async def read_remote(client, project, turn_id, expected):
    project_id = str(client.read_project(project_name=project).id)
    fields = ["ID", "NAME", "STATUS", "PARENT_RUN_IDS", "ERROR", "TAGS", "START_TIME", "END_TIME"]
    for attempt in range(5):
        runs = [r async for r in client.runs.query(project_ids=[project_id], trace_id=turn_id, selects=fields)]
        missing = expected - {str(r.id) for r in runs}
        if not missing:
            break
        if attempt == 4:
            raise RuntimeError(f"LangSmith 尚缺 {len(missing)} 个执行记录，可按同一编号重试。")
        await asyncio.sleep(1 + attempt)
    root = await client.runs.retrieve(turn_id, project_id=project_id, selects=["ID", "TRACE_ID", "OUTPUTS"])
    if str(root.trace_id) != turn_id:
        raise ValueError("LangSmith 返回的链路编号与面板轮次不符。")
    link = await client.runs.get_url(turn_id, project_id=project_id, trace_id=turn_id)
    spans = [dict(id=str(r.id), name=r.name, status=r.status, parents=r.parent_run_ids, error=r.error,
                  started=str(r.start_time), ended=str(r.end_time)) for r in sorted(runs, key=lambda row: row.start_time)]
    return root.outputs or {}, {"id": turn_id, "url": link.url, "spans": spans}


def sync(folder):
    from langsmith.run_trees import RunTree

    settings = read(home() / "settings.json")
    if not settings.get("cloud") or Path(settings["repository"]) != ROOT:
        raise ValueError("本项目尚未启用云端同步。")
    turn, panel = read(folder / "turn.json"), read(folder / "panel.json")
    calls = requests(folder)
    client, project = connection()
    with closing(client):
        root = RunTree(id=UUID(turn["id"]), name="MediPlan · Rhino", run_type="chain", ls_client=client,
                       project_name=project, start_time=datetime.fromisoformat(turn["started"]),
                       inputs=turn, tags=["rhino"], extra={"metadata": {"turn_id": turn["id"], "chat_id": panel.get("chat_id")}})
        root.end(end_time=datetime.fromisoformat(panel["ended"]), outputs=panel, error=panel_error(panel, calls))
        for call in calls:
            add_request(root, call)
        root.post(exclude_child_runs=False)
        expected = set()
        def collect(run):
            expected.add(str(run.id))
            for child in run.child_runs:
                collect(child)
        collect(root)
        remote, trace = asyncio.run(read_remote(client, project, turn["id"], expected))
        if remote.get("transcript") != panel.get("transcript"):
            raise RuntimeError("LangSmith 根记录中的面板对话与本机不一致。")
        return dict(status="synced", id=turn["id"], spans=len(expected), url=trace["url"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "latest", "read", "sync"))
    parser.add_argument("turn", nargs="?")
    parser.add_argument("--cloud", action="store_true", help="Also sync recorded project inputs and panel replies to LangSmith.")
    parser.add_argument("--remote", action="store_true", help="Read the matching execution directly from LangSmith.")
    args = parser.parse_args()
    if args.action == "enable":
        save(home() / "settings.json", dict(repository=str(ROOT), cloud=args.cloud))
        result = {"directory": str(home()), "cloud": args.cloud}
    else:
        folder = (home() / "turns" / str(UUID(Path(args.turn).name))) if args.turn else latest()
        if args.action == "sync":
            try:
                result = sync(folder)
            except Exception as error:
                save(folder / "cloud.json", dict(status="failed", error=str(error)))
                raise
            save(folder / "cloud.json", result)
        else:
            result = summary(folder) if (folder / "turn.json").is_file() or not args.remote else {}
            if args.remote:
                try:
                    client, project = connection()
                    with closing(client):
                        panel, trace = asyncio.run(read_remote(client, project, folder.name, {folder.name}))
                except Exception as error:
                    if not result:
                        raise
                    result["langsmith"] = {"status": "unavailable", "error": str(error)}
                else:
                    if result:
                        local = read(folder / "panel.json") if (folder / "panel.json").exists() else {}
                        trace["panel_matches"] = bool(local) and panel.get("transcript") == local.get("transcript")
                    else:
                        result["panel"] = panel
                    result["langsmith"] = trace
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))
