"""Local CLI acceptance. Supply model replies only. No direct store publications or solves."""

from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime
from pathlib import Path
import json, os, sys
from unittest.mock import patch


def offline(name, args):
    if name in ("socket.connect", "socket.getaddrinfo"):
        raise PermissionError("12 offline")
    if (
        name == "open"
        and isinstance(args[0], str)
        and set(Path(args[0]).parts) & {"09-1224", "10-1224", "10B-1224", "11-1224", "11B-1224"}
    ):
        raise PermissionError("No earlier runs")
    if name == "sqlite3.connect" and "12-1224" not in str(args[0]) and str(args[0]) != ":memory:":
        raise PermissionError("Expected a new offline database")


def configure():
    os.environ.update(
        MEDIPLAN_BUILDING_EXPERIMENT="brief09",
        MEDIPLAN_HANDOFF_EXPERIMENT="contacts11b",
        MEDIPLAN_ROOM_TARGETS="programme-area/1",
        MEDIPLAN_ACCESS_MODEL="Frequency",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TRACING="false",
    )


if __name__ == "__main__":
    configure()
    sys.addaudithook(offline)

import mediplan
from core.workspace import ACCEPTANCE
from core.store import Store
from agents.scale_design import safe_payload
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR, ALL
from layout_engine.validation import fingerprint
from .bridge11 import read, save, proposal

W = ACCEPTANCE / "12-1224"
GOAL = "中型综合医院门诊，按匿名委托进行模拟策划。分析场地与使用关系，比较结构和接入先验，试排后按具体冲突修订一次。只选择通过必要复核的候选，说明未核实事项。"


def log(s):
    print(s, file=sys.__stdout__, flush=True)
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(str(datetime.now()) + " " + s + "\n")


def append(file, value):
    with file.open("a", encoding="utf8") as f:
        f.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n")


def delegate(role, scope):
    return "delegate", dict(
        agent=role,
        task_scope=scope,
        assignment=dict(
            analyst="核对委托、场地及容量假设，发布模拟采用的本层任务书。",
            topology="核对本版功能与先验，发布公共结构。若收到了冲突，按回执修订。",
            layout="按当前组织试排，交回可选候选或具体冲突。",
        )[role],
    )


def finish(status="completed"):
    return "finish", dict(
        status=status,
        message=(
            "离线工具已完成本角色交接。"
            if status == "completed"
            else "本版无法完成，保留已发布内容和冲突证据。"
        ),
    )


class Replies:
    name = "offline-scripted-12"

    def __init__(self, folder, case, phase):
        self.folder = folder
        self.case = case
        self.phase = phase
        self.seq = 0

    def action(self, task, ctx, messages, allowed):
        v = ctx["revisions"]
        if task == "ground_delivery":
            if not v[BRIEF]:
                return delegate("analyst", dict(operation="program"))
            if self.case == "fixture":
                return ("interrupt", {}) if self.phase == "start" else finish("blocked")
            if v[FLOOR]:
                if self.phase == "start" and self.case == "tree":
                    return "interrupt", {}
                assert ctx["completion_check"]["ready"]
                return "finish", dict(
                    status="completed",
                    message="离线完成工程交付。护士站与观察、标本路径和药事容量待专业复核。",
                )
            if not v[ORG] or (
                v[STUDY] and not ctx["feedback"]["obsolete"] and not ctx["feedback"]["candidate"]
            ):
                assert v[ORG] < 2 and "select_ground_floor" not in allowed
                name, args = delegate("topology", dict(operation="organize", brief_revision=v[BRIEF]))
                if v[STUDY]:
                    response = ctx["layout_response"]
                    item = response["attempts"][0]["feedback"]["structure"]["conflicts"][0]
                    args["assignment"] = (
                        f"根据试排 r{response['study']} 的回执 {response['receipt'][:16]} 复核 "
                        f"{item['unit']} 与 {item['node']} 的进深矛盾，"
                        f"可用 {item['available_m']} 米，必要下界 {item['lower_bound_m']} 米。"
                        "请保留医疗与场地硬条件，发布更正后的组织并签收反馈。"
                    )
                return name, args
            if not v[STUDY] or ctx["feedback"]["obsolete"]:
                assert "select_ground_floor" not in allowed
                name, args = delegate("layout", dict(operation="compose", organization_revision=v[ORG]))
                if v[STUDY]:
                    args["assignment"] = f"对已修订的组织 r{v[ORG]} 从空坐标重算，复核原进深矛盾和所有行程。"
                return name, args
            item = ctx["feedback"]
            assert item["revision"] == v[STUDY] and not item["obsolete"] and item["candidate"] == 1
            return "select_ground_floor", dict(
                expected_revision=v[FLOOR],
                study_revision=item["revision"],
                candidate=item["candidate"],
                decision="采用本版已复核的整层试排，保留动线与门窗，护理观察和药事作业条件待人工复核。",
            )
        if ctx["completion_check"]["ready"]:
            return finish()
        if task == "requirements":
            return "program_ground_floor", read(W / "analyst.json")
        if task == "topology":
            if "consult_access" in allowed:
                return "consult_access", dict(brief_revision=v[BRIEF])
            prior = json.loads(messages[-1]["content"])["data"]
            ack = ctx.get("layout_response")
            source = read(W / "proposal.json")
            args = proposal(source, prior, self.case == "court", True, ack, self.case == "tree" and not ack)
            args["review"] = [
                {k: r[k] for k in ("id", "a", "b", "action", "reason")}
                for r in source["allocation"]["review"]
            ]
            return "organize_ground_floor", args
        if task == "layout":
            if "study_ground_floor" not in allowed:
                assert ctx["feedback"]["candidate"] is None
                return finish("blocked")
            return "study_ground_floor", dict(
                organization_revision=v[ORG],
                expected_revision=v[STUDY],
                seed=1,
                decision="离线按当前组织与功能关系试排，保留明确室外用途。",
            )
        raise AssertionError(task)

    def complete(self, messages, definitions, publish):
        self.seq += 1
        contract = json.loads(messages[0]["content"].split("Current task completion standard: ")[-1])
        task = contract["task_type"]
        ctx = contract["project_work"]
        allowed = sorted(x["function"]["name"] for x in definitions)
        safe_payload(messages, definitions)
        if messages[-1]["role"] == "tool":
            rec = json.loads(messages[-1]["content"])
            if not rec["ok"]:
                append(self.folder / "failure.jsonl", rec)
                raise RuntimeError(str(rec["error"])[:320])
        name, args = self.action(task, ctx, messages, allowed)
        token = f"{self.phase}_{self.seq}"
        row = dict(
            at=str(datetime.now()),
            task=task,
            phase=self.phase,
            call=token,
            revisions=ctx["revisions"],
            allowed=allowed,
            action=name,
            arguments=args,
            scope=contract["scope"],
            bytes=len(json.dumps([messages, definitions], ensure_ascii=False).encode()),
            schema=fingerprint(definitions),
            feedback=ctx.get("layout_response", {}).get("receipt"),
        )
        append(self.folder / "calls.jsonl", row)
        if name == "interrupt":
            raise KeyboardInterrupt()
        assert name in allowed, (name, allowed)
        if name not in ("finish", "consult_access"):
            log(f"{self.folder.name} {task} 调用 {name}，版本 {list(ctx['revisions'].values())}")
        return dict(
            role="assistant",
            content="",
            tool_calls=[
                dict(
                    id=token,
                    type="function",
                    function=dict(name=name, arguments=json.dumps(args, ensure_ascii=False)),
                )
            ],
        )


def cli(folder, key, args, model=None):
    cmd = ["--db", str(folder / "project.sqlite3"), "--env-file", str(W / "local.env"), "--events", *args]
    res = folder / (key + ".json")
    events = folder / (key + ".log")
    with res.open("x", encoding="utf8") as out, events.open("x", encoding="utf8") as err, redirect_stdout(
        out
    ), redirect_stderr(err):
        # Only substitute the model factory. CLI parsing, role registry, dispatch,
        # graph, checkpoints, budget, validators and official exporters are production code.
        with patch.object(mediplan.ApiyiModel, "from_agent_config", return_value=model) as factory:
            n = mediplan.main(cmd)
            if args[0] in ("start", "resume"):
                assert model and factory.call_count == 1
            else:
                factory.assert_not_called()
    append(folder / "commands.jsonl", dict(key=key, args=args, code=n))
    if n not in (0, 130):
        raise RuntimeError((key, n, events.read_text(encoding="utf8")[-380:]))
    if n == 130:
        first = next(
            json.loads(s) for s in events.read_text(encoding="utf8").splitlines() if '"task_started"' in s
        )
        return dict(interrupted=True, task_id=first["task_id"])
    return read(res)


def run(label, case):
    assert case in ("tree", "court", "fixture") and label.isalnum() and __debug__
    folder = W / label
    folder.mkdir()
    db = folder / "project.sqlite3"
    cli(folder, "seed", ["seed", str(W / "commission.json")])
    store = Store(db)
    assert [store.read([k])[k][0] for k in ALL] == [1, 0, 0, 0, 0, 0]
    ret = cli(folder, "start", ["start", GOAL, "--task-steps", "68"], Replies(folder, case, "start"))
    task = ret["task_id"]
    if ret.get("interrupted"):
        saved = cli(folder, "pending", ["inspect", task])
        assert saved["pending_nodes"]
        old = Store(db).describe(ALL)
        assert old[BRIEF][0] == 1 and old[FLOOR][0] == int(case == "tree")
        log(f"{label} 模拟回复中断，检查点 {saved['pending_nodes']}，任务书 r1，平面 r{old[FLOOR][0]}。")
        ret = cli(folder, "resume", ["resume", task], Replies(folder, case, "resume"))
        assert old == Store(db).describe(ALL)
    else:
        assert case == "court"
    snapshot = cli(folder, "inspect", ["inspect", task])
    assert ret["task_id"] == task and ret["status"] == snapshot["status"]
    latest = Store(db).describe(ALL)
    b = latest[BRIEF][1]
    expected = read(W / "expected.json")
    version = read(W / "version.json")
    assert expected["brief"] == version["r09"] and fingerprint(b) == version["current"]
    assert b["problem"]["trips"][9:] == version["extra_trips"]
    assert fingerprint(b["problem"]["trips"][:9]) == version["original9"]
    assert b["clinical"]["project"] == fingerprint(b["problem"])
    for k, x in dict(
        project=latest[PROJECT][1], rooms=b["problem"]["rooms"], prior=b["prediction"]
    ).items():
        assert fingerprint(x) == expected[k], k
    if case == "fixture":
        assert ret["status"] == "blocked" and not latest[ORG][0] and not latest[FLOOR][0]
        log(f"{label} 正式 CLI 恢复后保留原任务书，按预检范围停止，无选案，状态 {ret['status']}。")
        return
    assert ret["status"] == "completed" and ret["delivery"] == snapshot["delivery"] == dict(
        current=True, revision=1
    )
    hand = cli(folder, "handoff", ["handoff"])
    assert latest[FLOOR] == (1, hand["floor"], False)
    check = hand["check"]
    assert (
        not check["errors"]
        and ret["completion"]["geometry_sha256"] == ret["handoff_details"]["plan_id"] == check["plan_id"]
    )
    log(
        f"{label} CLI 完成，选案 r1，86 间，{check['footprint']} ㎡，{check['plan_id'][:20]}，{ret['budget']}。"
    )


if __name__ == "__main__":
    for x in sys.argv[1:]:
        run(*x.split(":"))
