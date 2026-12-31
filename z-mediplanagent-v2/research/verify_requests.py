"""Compare model inputs from an idle local graph with its receipts, never invoking a provider."""
import argparse
from contextlib import closing
from importlib import import_module
import os
from pathlib import Path
import re
import sqlite3
import sys

if __name__ == "__main__":
    for key in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
        os.environ[key] = "false"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langgraph.checkpoint.sqlite import SqliteSaver

from graph.workflow import TEAMS, build, role_node
from infrastructure.data import decode, encode, fingerprint
from infrastructure.deepseek import request_body, request_manifest


def read_database(path):
    if path.is_symlink() or any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-journal")):
        raise ValueError("请在本地任务静止、数据库日志已安全收尾后复核")
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True))


def brief_changes(before, after):
    old = {r["id"]: r for r in before.get("rooms", [])}
    new = {r["id"]: r for r in after["rooms"]}
    removed = sorted(old.keys() - new.keys())
    changed = sorted(i for i in old.keys() & new.keys() if old[i] != new[i])
    info = [f"室内条目 {len(old)} → {len(new)}",
            f"场地条目 {len(before.get('site_items', []))} → {len(after.get('site_items', []))}",
            f"行程 {len(before.get('journeys', []))} → {len(after.get('journeys', []))}"]
    if removed:
        info.append("移出室内表 " + "、".join(removed))
    if changed:
        info.append("属性调整 " + "、".join(changed))
    return info


def topology_changes(before, after):
    def links(value):
        return {(min(e["a"], e["b"]), max(e["a"], e["b"]), e["kind"]) for e in value.get("links", [])}
    old, new = links(before), links(after)
    info = [f"关系 {len(old)} → {len(new)}", f"入口 {len(after.get('entrances', []))}"]
    if old:
        info.extend([f"新增 {len(new - old)} 条", f"撤销 {len(old - new)} 条"])
    return info


def revisions(snapshots):
    changes, previous, seen = {}, {}, set()
    for snap in snapshots:
        state = snap.values
        for name, describe in (("brief", brief_changes), ("topology", topology_changes)):
            value = state.get(name)
            version = state.get("versions", {}).get(name)
            if value and (name, version) not in seen:
                changes.setdefault(state["turn"], []).extend(describe(previous.get(name, {}), value))
                previous[name] = value
                seen.add((name, version))
    return changes


class Captured(Exception):
    """The graph must stop as soon as it presents a request."""


class Capture:
    def invoke(self, *, role, turn, messages, tools, thread_id):
        body = request_body(messages, tools)
        view = decode(messages[1]["content"])
        self.manifest = request_manifest(body)
        self.digest = fingerprint([role, body])
        self.issues = [q["id"] for q in view["未决问题"]]
        raise Captured()


def verify(task):
    mode = (task / "mode").read_text(encoding="ascii")
    with read_database(task / "requests.sqlite") as db:
        rows = db.execute("SELECT turn,role,digest,status FROM ds1_requests WHERE thread_id=? ORDER BY turn",
                          (task.name,)).fetchall()
        saved = {}
        if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='request_parts'").fetchone():
            saved = {n: decode(m) for n, m in db.execute(
                "SELECT turn,manifest FROM request_parts WHERE thread_id=?", (task.name,))}
    probe = Capture()
    cfg = {"configurable": {"thread_id": task.name}}
    team = TEAMS[mode]
    nodes = {r: role_node(probe, r, team, import_module(f"agents.{r}.tools").TOOLS) for r in team}
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as copy:
        with read_database(task / "graph.sqlite") as db:
            db.backup(copy)
        graph = build(probe, SqliteSaver(copy), mode)
        snapshots = list(graph.get_state_history(cfg))[::-1]
    changes = revisions(snapshots)
    states = {s.values["turn"] + 1: s.values for s in snapshots
              if s.values and s.next == (s.values.get("role"),)}
    results = []
    for turn, role, digest, status in rows:
        row = dict(thread_id=task.name, turn=turn, role=role, digest=digest, status=status,
                   matches=[False], differences=["checkpoint"], changes=changes.get(turn, []))
        results.append(row)
        state = states.get(turn)
        if not state or role != state["role"]:
            continue
        try:
            nodes[role](state, cfg)
        except Captured:
            prior = saved.get(turn)
            manifest = probe.manifest
            exact = probe.digest == digest
            differences = ([k for k, v in manifest["hashes"].items() if prior["hashes"].get(k) != v]
                           if prior else [])
            if prior and manifest != prior and not differences:
                differences = ["metadata"]
            row.update({k: manifest[k] for k in ("fields", "tools", "bytes", "receipts")})
            row.update(matches=[exact, exact and not differences], issues=probe.issues,
                       differences=differences or ([] if exact else ["request"]))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / "workspace" / "langgraph"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", args.task) or (root / args.task).is_symlink():
        parser.error("无效任务编号")
    if args.output.suffix != ".json" or args.output.resolve().is_relative_to(root.resolve()):
        parser.error("请将新核验记录放在任务目录之外")
    rows = verify(root / args.task)
    with args.output.open("xb") as f:
        f.write(encode(rows))
    passed = sum(r["matches"][-1] for r in rows)
    print(f"重建一致 {passed}/{len(rows)}，有服务成功回执 {sum(r['status'] == 'ok' for r in rows)}")
    return int(not rows or passed != len(rows))


if __name__ == "__main__":
    sys.exit(main())
