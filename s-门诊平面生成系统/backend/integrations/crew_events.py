"""Tool progress used by the collaboration graph."""

from contextlib import contextmanager
from uuid import uuid4


@contextmanager
def crew_tool(emit, worker, name):
    call = dict(id=uuid4().hex, name=name, worker=worker)
    result = {}
    emit(worker, "crew_tool", crew_tool=dict(call, state="running"))
    try:
        yield result
    except Exception as error:
        emit(worker, "crew_tool", crew_tool=dict(call, state="failed", summary=str(error)))
        raise
    else:
        emit(worker, "crew_tool", crew_tool=call | {"state": "done"} | result)


class CrewToolEvents:
    """Translate the existing serial requirements steps and direct coordinator actions."""

    def __init__(self, mode):
        self.mode = mode
        self.active = {}

    def observe(self, item, owner):
        stage, event, status = (item.get(key) for key in ("stage", "event", "status"))
        edge = item.get("handoff") or {}
        if stage == "coordinator" and not edge and event == "call" and not item.get("delegated"):
            return self.start(owner, "mediplan", [item.get("name") or item["action"]])
        if stage == "coordinator" and event in ("returned", "failed") or edge and event in ("returned", "failed"):
            worker = edge.get("from") or "mediplan"
            result = item.get("result") or {}
            state = "failed" if event == "failed" else "waiting" if result.get("status") == "needs_input" else "done"
            return self.finish(owner, worker, state, result.get("message") or item.get("summary") or item.get("reason"))
        if stage != "task" or self.mode not in {"coordinate", "mediplan", "requirements", "extract"}:
            return []
        if status == "running" and (names := item.get("tools")):
            return self.start(owner, "requirements", names, item.get("activity"))
        if status not in {"completed", "failed", "awaiting_confirmation"}:
            return []
        report = item.get("cases") or item.get("standards") or {}
        failed = status == "failed" or report.get("status") in {"search_failed", "connection_failed"}
        summary = item.get("activity")
        if not summary and "cases" in item and not failed:
            summary = f"{len(report.get('pages', []))} 个项目页 · {len(report.get('options', []))} 个参考案例"
        if not summary and "standards" in item and not failed:
            summary = f"返回 {len(report.get('clauses', []))} 条规范"
        return self.finish(owner, "requirements", "failed" if failed else "done", summary, item.get("tool"))

    def start(self, owner, worker, names, summary=None):
        names = tuple(dict.fromkeys(names))
        if tuple(self.active.get(owner, {})) == names:
            return []
        events = self.finish(owner, worker, "done")
        running = self.active[owner] = {name: uuid4().hex for name in names}
        return events + [self.event(owner, worker, name, call, "running", summary) for name, call in running.items()]

    def finish(self, owner, worker, state, summary=None, name=None):
        active = self.active.get(owner, {})
        names = tuple(active) if name is None else (name,)
        events = [self.event(owner, worker, key, active.pop(key), state, summary) for key in names if key in active]
        if not active:
            self.active.pop(owner, None)
        return events

    @staticmethod
    def event(owner, worker, name, call, state, summary):
        return dict(owner_id=owner, worker=worker, name=name, id=call, state=state, summary=summary)
