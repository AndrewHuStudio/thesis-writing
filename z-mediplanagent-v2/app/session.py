"""One local folder per thread. SQLite owns checkpoints and the independent DS1 receipt ledger."""
from filelock import FileLock, Timeout
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from graph.workflow import build
from graph.state import record
from infrastructure.data import encode, require, Denied
from infrastructure.deepseek import DeepSeek


def save(folder, state):
    data = {key: value for key, value in state.items() if key not in ("messages", "history", "recent", "call", "research_batch")}
    (folder / "result.tmp").write_bytes(encode(data))
    (folder / "result.tmp").replace(folder / "result.json")
    if state["status"] == "completed" and state["mode"] == "design":
        from services.drawing import draw
        from services.geometry.review import inspect_project
        report = inspect_project(state)
        require(report["ok"] and report == state["review"], "review_mismatch")
        (folder / "plan.svg").write_bytes(draw(state["brief"], state["candidate"]))


def execute(folder, args, start):
    model = DeepSeek(folder / "requests.sqlite")
    thread = folder.name
    cfg = {"configurable": {"thread_id": thread}, "recursion_limit": 360}
    mode = (folder / "mode").read_text(encoding="ascii")
    lock = FileLock(folder / "active.lock", timeout=0)
    write = args.command != "status"
    try:
        if write:
            lock.acquire()
        with SqliteSaver.from_conn_string(str(folder / "graph.sqlite")) as db:
            graph = build(model, db, mode)
            snap = graph.get_state(cfg)
            if args.command in ("run", "resume"):
                require(not (folder / "stop").exists(), "thread_stopped")
                if args.command == "resume":
                    require(snap.next, "thread_closed")
                    if args.reply and not snap.interrupts:
                        require(snap.next == (snap.values["role"],), "finish_pending_tool_first")
                        start = Command(update={
                            "task": snap.values["task"] + "\n复核意见：" + args.reply,
                            "events": record(snap.values, "operator", "feedback", args.reply),
                        })
                    (folder / "pause").unlink(missing_ok=True)
                    if snap.interrupts:
                        start = Command(resume=args.reply or snap.values["task"])
                stops = [args.pause_after] if args.pause_after else None
                try:
                    for update in graph.stream(start, cfg, stream_mode="updates", durability="sync",
                                               interrupt_after=stops):
                        for node, data in update.items():
                            if isinstance(data, dict) and data.get("events"):
                                e = data["events"][-1]
                                print(e["turn"], node, e["action"], e.get("target", ""), flush=True)
                        if (folder / "stop").exists() or (folder / "pause").exists():
                            break
                except Denied as error:
                    # The failed model node has no action. Export only the prior committed graph state.
                    safe = graph.get_state(cfg)
                    if safe.values and safe.next:
                        save(folder, safe.values | dict(status="paused", paused=str(error)))
                    raise
                snap = graph.get_state(cfg)
            state = snap.values
            require(state, "missing_checkpoint")
            if args.command == "draw":
                require(state["status"] == "completed" and state["mode"] == "design", "no_selected_plan")
            status = state["status"]
            if snap.next:
                status = "stopped" if (folder / "stop").exists() else "paused"
                if args.command == "status" and not (folder / "stop").exists():
                    try:
                        with lock.acquire(timeout=0):
                            pass
                    except Timeout:
                        status = "running"
            if write:
                save(folder, state | {"status": status})
            return dict(thread=thread, status=status, next=snap.next, mode=mode, turn=state["turn"],
                        reason=state.get("paused", ""), versions=state["versions"], issues=len(state["issues"]),
                        awaiting=len(state.get("awaiting", [])),
                        usage=model.usage(thread), plan=(folder / "plan.svg").is_file())
    except Timeout:
        raise Denied("thread_busy") from None
    finally:
        if lock.is_locked:
            lock.release()
