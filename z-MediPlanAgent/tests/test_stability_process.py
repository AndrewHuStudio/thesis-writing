"""Crash only private test workers, including the gap between a Store commit and a graph receipt."""

import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver

from checkpoint_storage import PackedCheckpoints
from core.budget import TaskBudget
from core.store import Store
from core.workspace import ACCEPTANCE, ROOT
from experiments.performance_coordination import artifacts
from mediplan import continue_graph, graph_config
from experiments.archived_app import mediplan
from test_ground_design import action, assign, request
from test_runtime import finish
from tools.ground_handoff import handoff_snapshot


def replies(version):
    if version == 1:
        yield assign("analyst", dict(operation="program"))
        yield action("program_ground_floor", project_revision=1, expected_revision=0, decision="按两科需求配置")
        yield finish()
        yield assign("topology", dict(operation="organize", brief_revision=1))
        yield action("organize_ground_floor", expected_revision=0, brief_revision=1, decision="按入口分区服务",
                     weights={"proximity": 1.2}, mode="reflect")
        yield finish()
    yield assign("layout", dict(operation="compose", organization_revision=1))
    if version == 3:
        yield action("reconsider_ground_floor", expected_revision=2, floor_revision=1, decision="恢复第一版")
    else:
        yield action("study_ground_floor", expected_revision=version-1, organization_revision=1,
                     decision="紧凑布置，核对外门", seed=70+version, count=1)
    yield action("inspect_ground_study", study_revision=version)
    yield action("select_ground_floor", study_revision=version, candidate=1, expected_revision=version-1,
                 decision="采用实测候选")
    yield action("measure_floor_layout", revision=version)
    yield finish()
    yield action("measure_floor_layout", revision=version)
    yield assign("reviewer", dict(floor_revision=version))
    yield action("review_floor_layout", floor_revision=version, expected_revision=version-1)
    yield finish()
    yield finish()


def checkpoint(graph, config, db):
    snapshot = graph.get_state(config)
    state = snapshot.values
    return dict(task=state["task_id"], work=state["work_id"], budget=TaskBudget(db).inspect(state),
                next=list(snapshot.next), status=state["status"], committed=artifacts(db.path))


def worker(path, thread, version, offset, fault):
    # The offset controls only the scripted model replies, never the saved graph or project data.
    assert multiprocessing.parent_process() is not None
    db = Store(path)
    config = graph_config(thread)
    script = list(replies(version))
    cursor = path.parent / "cursor.txt"

    class Decisions:
        def complete(self, messages, tools, publish):
            nonlocal offset
            if fault == "lead" and offset == len(script)-1:
                os._exit(86)
            response = script[offset]
            assert response["tool_calls"][0]["function"]["name"] in {t["function"]["name"] for t in tools}
            offset += 1
            cursor.write_text(str(offset))
            return response

    publish = db.publish

    def commit(*args, **kwargs):
        ref = publish(*args, **kwargs)
        if fault == ref["key"] or (fault in ("revise", "restore") and ref["key"] == "ground_study"):
            os._exit(86)
        return ref

    def running(*args, **kwargs):
        os._exit(86)

    from tools.layout18 import design
    with SqliteSaver.from_conn_string(str(path)) as saver, patch.object(db, "publish", commit), patch.object(
            design, "assemble", running if fault == "candidate" else design.assemble):
        saver.serde = PackedCheckpoints(saver.serde)
        graph = mediplan(Decisions(), db, checkpointer=saver)
        if offset:
            ready, payload = continue_graph(graph.get_state(config), None)
            assert ready
        else:
            scope = dict(operation="design" if version == 1 else "revise", review=True)
            if version == 3:
                scope["restore_revision"] = 1
            payload = dict(goal=["首层组团设计", "重排并复核", "重新采用初版"][version-1],
                           task_type="ground_delivery", task_scope=scope, task_budget=85)
        for _, event in graph.stream(payload, config, stream_mode="custom", subgraphs=True, durability="sync"):
            receipt = event.get("receipt", {})
            if receipt and not receipt["ok"]:
                raise AssertionError(receipt["error"])
        assert graph.get_state(config).values["status"] == "completed"


def test_multiple_process_losses_preserve_delivery(tmp_path):
    path = tmp_path / "process.sqlite3"
    assert not path.exists()
    db = Store(path)
    db.seed({"project": request()})
    thread = uuid4().hex
    ctx = multiprocessing.get_context("spawn")
    freezes = (("design_brief", "ground_organization", "candidate", "floor_layout", "floor_review_report", "lead"),
               ("revise",), ("restore",))
    rows = []
    drawings = []
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    for version, stops in enumerate(freezes, 1):
        offset = 0
        start = len(rows)
        for fault in (*stops, None):
            before = perf_counter()
            process = ctx.Process(target=worker, args=(path, thread, version, offset, fault))
            process.start()
            process.join(240)
            if process.is_alive():
                process.terminate()
                process.join()
                raise TimeoutError(fault)
            assert process.exitcode == (86 if fault else 0), (version, fault, process.exitcode)
            offset = int((tmp_path / "cursor.txt").read_text())
            with SqliteSaver.from_conn_string(str(path)) as saver:
                saver.serde = PackedCheckpoints(saver.serde)
                graph = mediplan(None, db, checkpointer=saver)
                row = checkpoint(graph, graph_config(thread), db)
                row.update(point=fault, seconds=round(perf_counter()-before, 3), version=version, commit=commit)
                assert row["task"] == thread and row["budget"]["limit"] == 85
                assert bool(row["next"]) == bool(fault)
                if rows:
                    assert rows[-1]["committed"].items() <= row["committed"].items()
                if len(rows) > start:
                    assert row["work"] == rows[-1]["work"]
                    assert row["budget"]["used"] >= rows[-1]["budget"]["used"]
                if fault is None:
                    assert row["budget"]["used"] == len(list(replies(version)))
                    saved = graph.get_state(graph_config(thread)).values
                    assert all(c["status"] == "completed" and not c["read_only"]
                               for c in saved["continuations"].values())
                    assert saved["completion_result"]["review"]["sources"]["floor_layout"] == version
                rows.append(row)
                (tmp_path / "process.json").write_text(json.dumps(rows))
        snapshot = handoff_snapshot(db)
        assert snapshot["versions"]["floor_layout"] == snapshot["versions"]["floor_review_report"] == version
        assert snapshot["versions"]["ground_study"] == version
        assert len(rows[-1]["committed"]) == 3 + version * 3
        drawings.append(snapshot["scene"]["planId"])
    assert drawings[0] == drawings[2]
    assert len({r["work"] for r in rows}) == 3


if __name__ == "__main__":
    directory = ACCEPTANCE / "stability" / ("matrix-" + uuid4().hex[:8])
    directory.mkdir(parents=True)
    print(directory, flush=True)
    test_multiple_process_losses_preserve_delivery(directory)
    print("verified", flush=True)
