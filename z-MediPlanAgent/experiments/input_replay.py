"""Fixed Phase 1.6 model inputs. No transport, tracing, raw dialogue export or source writes."""

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langsmith import tracing_context

from agents.decision_context import CONTRACT, DecisionModel
from checkpoint_storage import PackedCheckpoints
from core import dependencies
from core.model import decode, encode
from core.repeated_calls import page_overlap
from core.context import WORKING_LABEL
from core.runtime import Runtime
from core.store import Store
from core.workspace import ACCEPTANCE, ROOT, TEMP
from experiments.performance_run import request_sizes
from experiments.archived_app import mediplan

CASES = ("joint16/F/02-local", "restart16/B/04-revise")


def load(path):
    return json.loads(path.read_text("utf8"))


def read_metrics(events):
    pages, counts = defaultdict(list), Counter()
    for e in events:
        if e["kind"] != "tool_result" or e["receipt"]["tool"] != "read_artifact":
            continue
        r = e["receipt"]
        if not r["ok"]:
            counts["failed"] += 1
            continue
        data = r["data"]
        prior = pages[e["task_id"], e["turn_id"], e["agent"], r.get("observation_scope")]
        match = page_overlap(data, prior)
        counts[match["kind"] if match else "new"] += 1
        prior.append(data)
    return dict(counts)


def task_metrics(root):
    """One row per project and work_id. Use cumulative step ordering, never filename order."""
    tasks = defaultdict(list)
    for path in sorted(root.glob("*/*/*/events.jsonl")):
        folder = path.parent
        events = [decode(line) for line in path.read_text("utf8").splitlines() if line.startswith("{")]
        attempts = [e for e in events if e["kind"] in ("model_finished", "model_failed")]
        if not attempts:
            continue
        identities = {a["work_id"] for a in attempts}
        if len(identities) != 1:
            raise ValueError("Stage mixes independent work IDs")
        result_file = folder / "result.json"
        result = load(result_file) if result_file.exists() and result_file.stat().st_size else {}
        used = result.get("budget", {}).get("used", max(a.get("budget", {}).get("used", 0) for a in attempts))
        tasks[folder.parent, identities.pop()].append((used, folder, attempts, result, events))
    rows = []
    for stages in tasks.values():
        stages.sort(key=lambda item: item[0])
        final = stages[-1][3]
        attempts = [a for stage in stages for a in stage[2]]
        delivery = final.get("delivery", {})
        evidence = [e["receipt"] for stage in stages for e in stage[4]
                    if e["kind"] == "tool_result" and e["receipt"]["ok"]]
        proofs = Counter(r["tool"] for r in evidence if r["tool"] in
                         ("select_ground_floor", "measure_floor_layout", "review_floor_layout"))
        completed = final.get("status") == "completed"
        rows.append(dict(stages=[stage[1].relative_to(root).as_posix() for stage in stages],
                         status=final.get("status", "interrupted"), attempts=len(attempts),
                         failed=sum(a["kind"] == "model_failed" for a in attempts),
                         retries=sum(bool(a.get("retrying")) for a in attempts),
                         unknown_usage=sum("input_tokens" not in a.get("usage", {}) for a in attempts),
                         input_tokens=sum(a.get("usage", {}).get("input_tokens", 0) for a in attempts),
                         recovered=completed if len(stages) > 1 else None, proofs=dict(proofs),
                         completion_evidence=bool(final.get("completion")),
                         **{k: delivery.get(k) for k in ("floor_current", "report_current", "delivery_current")}))
    resumed = [r for r in rows if r["recovered"] is not None]
    verified = [r for r in rows if r["status"] == "completed" and r["delivery_current"] is not None]
    totals = {k: sum(r[k] for r in rows) for k in ("attempts", "failed", "retries", "unknown_usage", "input_tokens")}
    return dict(tasks=rows, totals=totals | dict(
        completed=sum(r["status"] == "completed" for r in rows), tasks=len(rows),
        recovered=sum(r["recovered"] for r in resumed), resumed=len(resumed),
        current_deliveries=sum(r["delivery_current"] for r in verified), checked_deliveries=len(verified)))


def query_log(db, attempts, events):
    """Correlate the original submitted limits with returned rows, using only synthetic schema names."""
    turns = {e["turn_id"] for e in attempts}
    replies = {(e["task_id"], e["receipt"]["call_id"]): e["receipt"] for e in events
               if e["kind"] == "tool_result" and e["receipt"]["tool"] == "read_artifact"}
    unique, seen, names, rows = set(), defaultdict(list), {}, {}
    serde = PackedCheckpoints(JsonPlusSerializer())
    for kind, blob in db.execute("SELECT type, checkpoint FROM checkpoints ORDER BY checkpoint_id"):
        state = serde.loads_typed((kind, blob))["channel_values"]
        if state.get("turn_id") not in turns or "branch:to:execute" not in state:
            continue
        for call in state["messages"][-1].get("tool_calls", []):
            if call["function"]["name"] != "read_artifact":
                continue
            task = state["task_id"]
            args = decode(call["function"]["arguments"])
            receipt = replies.pop((task, call["id"]))
            identity = task, json.dumps(args, sort_keys=True)
            submitted = {k: v for k, v in args.items() if k in ("key", "revision", "limit", "offset", "historical", "path")}
            if "item_ids" in args:
                submitted["item_ids"] = [names.setdefault(k, len(names) + 1) for k in args["item_ids"]]
            log = dict(query=submitted, identical_query=identity in unique)
            unique.add(identity)
            if receipt["ok"]:
                page = receipt["data"]
                match = page_overlap(page, seen[task])
                log.update(next_offset=page.get("next_offset"), total=page.get("total"),
                           indices=[item["index"] for item in page.get("items", ())],
                           coverage=match or {"kind": "new"})
                seen[task].append(page)
            else:
                log["failure"] = receipt["error"]["code"]
            rows[task, state["steps"] - 1] = log
    assert not replies, "Unmatched historical read"
    return rows


def snapshots(db, attempts):
    turns = {e["turn_id"] for e in attempts}
    serde = PackedCheckpoints(JsonPlusSerializer())
    for kind, blob in db.execute("SELECT type, checkpoint FROM checkpoints ORDER BY checkpoint_id"):
        state = serde.loads_typed((kind, blob))["channel_values"]
        if "branch:to:choose" not in state or state.get("turn_id") not in turns:
            continue
        if state["steps"] < state["role_step_limits"][state["agent"]]:
            yield state


def restore(db, store, key, revision):
    """Rebuild only versions already published at this instant, including dependency invalidation."""
    args = key, revision
    raw, = db.execute("SELECT value FROM artifact_revisions WHERE key=? AND revision=?", args).fetchone()
    refs = dependencies.references(db, *args)
    writes = db.execute("""SELECT * FROM state_writes WHERE json_extract(request,'$[1]')=? AND revision=?""", args)
    with store.connection(write=True) as out:
        out.execute("INSERT INTO artifact_revisions(key, revision, value) VALUES (?,?,?)", (*args, raw))
        out.execute("INSERT OR REPLACE INTO project_state VALUES (?,?,?)", (*args, raw))
        out.executemany("INSERT INTO state_writes VALUES (?,?,?)", writes)
        dependencies.record(out, key, revision, [(r["key"], r["revision"]) for r in refs])
        dependencies.invalidate(out, key, revision - 1)


class Capture:
    def __init__(self):
        self.rows = []
        self.seen = set()

    def complete(self, messages, tools, publish):
        parts = request_sizes(messages, tools)
        users = [m for m in self.state["messages"] if m["role"] == "user"]
        assert [m for m in messages if m["role"] == "user"] == users
        _, separator, payload = messages[0]["content"].partition(CONTRACT)
        assert separator
        contract = decode(payload)
        assert contract["scope"] == self.state["completion_scope"]
        assert contract["task_type"] == self.state["completion_type"]
        assert contract["budget"]["role"]["used"] == self.state["steps"]
        if self.state.get("handoff_context"):
            assert contract["handoff"] == self.state["handoff_context"]
        if any(self.state.get("working_context", {}).values()):
            assert any(m.get("content") == WORKING_LABEL + encode(self.state["working_context"]) for m in messages)
        assert {t["function"]["name"] for t in tools} <= self.granted
        calls = [c["id"] for m in messages for c in m.get("tool_calls", [])]
        replies = [m["tool_call_id"] for m in messages if m["role"] == "tool"]
        assert calls == replies
        last = self.state["messages"][-1]
        if last["role"] == "tool":
            actual = decode(messages[-1]["content"])
            assert all(actual[k] == v for k, v in decode(last["content"]).items())
        repeated = 0
        for m in messages:
            if m["role"] == "tool":
                identity = self.state["task_id"], m["tool_call_id"]
                if identity in self.seen:
                    repeated += len(encode(m).encode())
                self.seen.add(identity)
        self.rows.append(dict(role=self.state["agent"], step=self.state["steps"], parts=parts,
                              repeated_receipt_bytes=repeated))
        return {"role": "assistant", "content": ""}


def replay(case):
    folder = ACCEPTANCE / "performance" / case
    source = folder.parent / "project.sqlite3"
    wal = Path(str(source) + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("Replay requires a closed archive")
    profile = [p for p in load(folder / "profile.json") if p["kind"] == "ApiyiModel.complete"]
    events = [decode(line) for line in (folder / "events.jsonl").read_text("utf8").splitlines()]
    attempts = [e for e in events if e["kind"] in ("model_finished", "model_failed")]
    with ZipFile(ROOT / "../docs/phase1.6/evidence.zip") as archive:
        frozen = [decode(line) for line in archive.read(f"cases/{case}/events.jsonl").decode().splitlines()]
        def signature(rows):
            return [(e["turn_id"], e["kind"], e.get("usage")) for e in rows
                    if e["kind"] in ("model_finished", "model_failed")]
        assert signature(frozen) == signature(attempts)
    capture = Capture()
    TEMP.mkdir(parents=True, exist_ok=True)
    uri = source.resolve().as_uri() + "?mode=ro&immutable=1"
    with (closing(sqlite3.connect(uri, uri=True)) as db, TemporaryDirectory(dir=TEMP) as tmp,
          tracing_context(enabled=False), patch("core.runtime.emit")):
        store = Store(Path(tmp) / "scratch.sqlite3")
        with patch.object(Runtime, "graph", lambda runtime, *a, **kw: runtime):
            runtime = mediplan(DecisionModel(capture), store)
        publications = {}
        by_call = {}
        for e in events:
            if e["kind"] != "tool_result":
                continue
            r = e["receipt"]
            tool = runtime.tools.get(r["tool"])
            if r["ok"] and tool and tool.publishes:
                ref = r["data"]
                publications[ref["key"], ref["revision"]] = r["call_id"]
                by_call[r["call_id"]] = ref
        for key, revision in db.execute("SELECT key, revision FROM artifact_revisions ORDER BY rowid"):
            if (key, revision) not in publications:
                restore(db, store, key, revision)
        role_turns = {}
        queries = query_log(db, attempts, events)
        for state, p, event in zip(snapshots(db, attempts), profile, attempts, strict=True):
            assert state["turn_id"] == event["turn_id"] and state["task_id"] == p["task"]
            last = state["messages"][-1]
            if ref := by_call.pop(last.get("tool_call_id"), None):
                restore(db, store, **ref)
            role = runtime.agents[state["agent"]]
            tools = runtime.registry(role, not state.get("parent_task_id"),
                                     read_only=bool(state.get("delegation_read_only")))
            capture.state = state
            count = len(capture.rows)
            granted = runtime.scoped_tools(state, tools)
            capture.granted = set(granted)
            runtime.choose(state, role, granted)
            assert len(capture.rows) == count + 1, "A skipped attempt is not a saving"
            if query := queries.pop((state["task_id"], state["steps"]), None):
                capture.rows[-1]["read"] = query
            with store.connection() as active:
                versions = active.execute("""SELECT p.key, p.revision, r.stale FROM project_state p
                    JOIN artifact_revisions r USING(key, revision)""")
                capture.rows[-1]["versions"] = {key: [n, bool(stale)] for key, n, stale in versions}
            assignment = role_turns.setdefault(state["task_id"], len(role_turns) + 1)
            capture.rows[-1].update(assignment=assignment, original=p["parts"], actions=p.get("actions", []),
                                    input_tokens=event.get("usage", {}).get("input_tokens"))
        assert not by_call and not queries
    rows = capture.rows
    before = sum(r["original"]["request"] for r in rows)
    after = sum(r["parts"]["request"] for r in rows)
    timing = load(folder / "timing.json")
    result = load(folder / "result.json")
    summary = dict(case=case, status=timing["status"], model=load(folder / "run.json")["model"],
                   source_commit=load(folder / "run.json")["commit"], reads=read_metrics(events),
                   **{k: result["delivery"][k] for k in ("floor_current", "report_current", "delivery_current")},
                   identical_queries=sum(r.get("read", {}).get("identical_query", False) for r in rows),
                   attempts=len(rows), unknown_usage=sum(r["input_tokens"] is None for r in rows),
                   input_tokens=sum(r["input_tokens"] or 0 for r in rows), original=before, replay=after,
                   reduction_pct=round(100 * (1 - after / before), 2),
                   repeated_receipt_bytes=sum(r["repeated_receipt_bytes"] for r in rows),
                   exact_sizes=sum(r["parts"] == r["original"] for r in rows))
    return dict(summary=summary, turns=rows)


def curves(replays):
    """Standalone, offline chart. Only aggregate sizes, public action names and role labels."""
    from html import escape

    html = ["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MediPlan · 逐次请求复算</title>
<style>
body{font:16px/1.6 system-ui,sans-serif;color:#18323f;background:#f6f7f5;margin:3vw auto;padding:0 4%;max-width:1024px}
h1{font-size:clamp(24px,4vw,36px);margin:0}h2{font-size:21px}p{margin:6px 0}
section{margin:24px 0;padding:12px 24px 24px;background:white;border:1px solid #d9e3e2}
svg{width:100%;height:auto;font-size:13px;fill:#516470}
rect{fill:transparent}rect:hover{fill:#20567620}summary{cursor:pointer;color:#135f58}
b{color:#006b61}strong{color:#985227}details{overflow:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;white-space:nowrap}
th,td{text-align:right;padding:5px 9px;border-bottom:1px solid #dae4e4}th:first-child,td:first-child{text-align:left}
</style><main><h1>同一批模型请求的输入变化</h1>
<p>保留每次尝试，包括失败请求。横轴按父子任务实际调用顺序排列，纵轴为消息和工具定义合计的 KB（1 KB = 1,000 字节）。</p>
<p><strong>橙线为历史实测</strong>　<b>绿线为离线投影</b>　虚线标出角色或委派切换。悬停可核对具体数值。</p>"""]
    for case in replays:
        summary, rows = case["summary"], case["turns"]
        html.append(f'<section><h2>{escape(summary["case"])} · {len(rows)} 次请求</h2>'
                    f'<p>{summary["original"]:,} → {summary["replay"]:,} 字节　'
                    f'<b>减少 {summary["reduction_pct"]:.2f}%</b></p>')
        html.append('<svg viewBox="0 0 960 280" role="img" aria-label="历史与回放请求大小">')
        scale = max(120, max(row[k]["request"] for row in rows for k in ("original", "parts")) / 1000)
        width = 884 / (len(rows) - 1)
        for tick in range(5):
            y = 238 - 54 * tick
            html.append(f'<path d="M50 {y}H944" stroke="#e5e9ea"/><text x="6" y="{y+4}">{scale*tick/4:g}</text>')
        for key, color in (("original", "#b66633"), ("parts", "#00786b")):
            points = " ".join(f'{56+i*width:.1f},{238-216*r[key]["request"]/1000/scale:.1f}'
                              for i, r in enumerate(rows))
            html.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.5"/>')
        records = []
        for i, row in enumerate(rows):
            x = 56+i*width
            if i and row["assignment"] != rows[i-1]["assignment"]:
                html.append(f'<path d="M{x-width/2:.1f} 22v216" stroke="#9ba7aa" stroke-dasharray="3 4"/>')
            if not i or (i+1) % 10 == 0 or i+1 == len(rows) and len(rows) % 10 >= 4:
                html.append(f'<text x="{x:.1f}" y="263" text-anchor="middle">{i+1}</text>')
            action = escape(", ".join(row["actions"]) or "模型失败")
            label = f'{i+1} · {escape(row["role"])} / {row["step"]+1}'
            before, after = row["original"]["request"], row["parts"]["request"]
            html.append(f'<rect x="{x-width/2:.1f}" y="20" width="{width:.2f}" height="220">'
                        f'<title>{label} · {action} · {before:,} → {after:,} 字节</title></rect>')
            records.append(f'<tr><td>{label}</td><td>{action}</td><td>{before:,}</td><td>{after:,}</td>'
                           f'<td>{row["repeated_receipt_bytes"]:,}</td></tr>')
        html.append('</svg><details><summary>展开每次请求的字节明细</summary><table>'
                    '<tr><th>次序 · 角色 / 步</th><th>历史动作</th><th>历史</th><th>回放</th><th>回放重复回执</th></tr>')
        html.extend(records)
        html.append('</table></details></section>')
    html.append('<p>同一任务内已发送过的工具调用 ID 再次出现时，按本轮回执字节计入重复量。'
                '离线回放不预测实际 Token、后续行动或交付成功率。</p></main></html>')
    return "".join(html)


if __name__ == "__main__":
    from datetime import datetime
    target = ACCEPTANCE / "performance" / "input-replay" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target.mkdir(parents=True)
    print(target, flush=True)
    work = task_metrics(ACCEPTANCE / "performance")
    (target / "tasks.json").write_text(encode(work), "utf8")
    print(work["totals"], flush=True)
    results = []
    for name in CASES:
        data = replay(name)
        results.append(data)
        (target / (name.split("/")[1] + ".json")).write_text(encode(data), "utf8")
        print(data["summary"], flush=True)
    (target / "requests.html").write_text(curves(results), "utf8")
