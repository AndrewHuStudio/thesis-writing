"""Local observations for a single, explicitly recorded Rhino pipe request."""

from datetime import datetime, timezone
import json
import os
import sys
from threading import Lock

from langchain_core.callbacks import BaseCallbackHandler
from langgraph.errors import GraphInterrupt


_write_lock = Lock()


def observe(kind, **fields):
    filename = os.getenv("MEDIPLAN_REVIEW_LOG")
    if not filename:
        return
    row = dict(at=datetime.now(timezone.utc).isoformat(), kind=kind, **fields)
    try:
        with _write_lock, open(filename, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    except (OSError, ValueError, TypeError) as error:
        print(f"MediPlan review: {error}", file=sys.stderr, flush=True)


class NodeObserver(BaseCallbackHandler):
    def __init__(self):
        self.nodes = set()

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, metadata=None, name=None, **kwargs):
        if (metadata or {}).get("langgraph_node") != name or not name:
            return
        self.nodes.add(run_id)
        observe("node_start", node=name, id=str(run_id), parent=str(parent_run_id) if parent_run_id else None)

    def finish(self, run_id, **fields):
        if run_id in self.nodes:
            self.nodes.remove(run_id)
            observe("node_end", id=str(run_id), **fields)

    def on_chain_end(self, outputs, *, run_id, **kwargs):
        self.finish(run_id, status="returned", output_keys=list(outputs) if isinstance(outputs, dict) else [])

    def on_chain_error(self, error, *, run_id, **kwargs):
        if isinstance(error, GraphInterrupt):
            self.finish(run_id, status="awaiting_confirmation")
        else:
            self.finish(run_id, status="failed", error=str(error))


def graph_config():
    return {"callbacks": [NodeObserver()]} if os.getenv("MEDIPLAN_REVIEW_LOG") else {}
