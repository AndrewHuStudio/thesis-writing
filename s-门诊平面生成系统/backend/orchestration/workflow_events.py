"""Publish node receipts against the exact LangGraph input and returned update."""

from uuid import uuid4

from langgraph.config import get_stream_writer

from integrations.execution_events import content_version


WORKER_TASKS = {"gcn": "预测空间关系", "generation": "排布房间并检查几何", "evaluation": "审查生成方案"}


def tracked_worker(name, node):
    def run(state):
        send = get_stream_writer()
        call = uuid4().hex
        version = content_version(state)
        start = dict(id=call, invocation_id=call, input_version=version)
        edge = dict(start, **{"from": "plan_workflow", "to": name})
        send(dict(kind="stage", stage=name, status="dispatched", handoff=edge, task_name=WORKER_TASKS[name]))
        send(dict(kind="stage", stage=name, status="received", task_ref=call))
        final = None

        def progress(stage, status, **detail):
            nonlocal final
            event = dict(kind="stage", stage=stage, status=status, task_ref=call, **detail)
            if status in ("completed", "failed"):
                final = event
            else:
                send(event)

        back = dict(start, **{"from": name, "to": "plan_workflow"})
        try:
            update = node(state, emit=progress)
        except Exception as exc:
            send(dict(kind="stage", stage=name, status="failed", reason=str(exc), handoff=back))
            raise
        back["output_version"] = content_version(update)
        if final is None:
            raise RuntimeError(f"{name} 未返回工作终态。")
        send(dict(final, handoff=back, task_name=WORKER_TASKS[name]))
        return update

    return run
