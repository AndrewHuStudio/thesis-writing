"""One guarded continuation of the interrupted 13 task. No start path or replay."""
import sys, os, json, re, sqlite3
from contextlib import closing, redirect_stdout, redirect_stderr
from hashlib import sha256
from unittest.mock import patch
from . import live13 as run
from . import diagnostic13 as offline

if __name__ == "__main__":
    sys.addaudithook(run.protect)
    if sys.argv[1:] != ["resume-bd3"]:
        sys.addaudithook(offline.deny)

from core import runtime
from core.budget import TaskBudget
from core.continuity import pending_assignments, prepare_handoff
from agents import brief_design
from core.model import ModelError
from .live13 import mediplan, require, encode

C = run.W / "cold"
A = run.W / "continuation"
B = A / "before"
CONDITIONS = (
    "续接本委托。先让 Analyst 通过 resume_from 续接原未完成委派，复核 r1 的容量矛盾再交接。"
    "本层高峰 320 人次/时是原模拟假设，按内科40%、外科30%、耳鼻喉30%分配，"
    "10 间每室每小时4次、利用率0.9仅能接诊36次。请在同一高峰小时明确本层独立就诊患者数、"
    "各科初复诊合计次数和问诊能力，区别陪同、门厅停留与全层在场人数。"
    "保留原假设和差异解释。若需修正模型自己的模拟假设，须公开原值、新值及依据，"
    "用原工具发布经复核的新版本。不得偷换320的单位、以其他楼层解释原值或按房数倒推客流。"
    "若需用户决定真实业务数据则暂停。委托与其它条件不变。继续原任务，按有效版本组织和试排。"
    "本次至多一次实质反馈修订，若已修订房表不再追加改案。只选当前合法候选。"
)
original_status = brief_design.status
original_action = run.action_check
original_validate = run.validate


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def rows(p):
    return [json.loads(line) for line in p.read_text("utf8").splitlines()]


def canonical(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode()).hexdigest()


def binding(store):
    values = store.describe(["project", "design_brief"])
    project, brief = values["project"], values["design_brief"]
    n, p, stale = project
    rev, b, old = brief
    require(n == 1 and not stale and rev in (1, 2) and not old, "stale")
    require(b["sources"] == {"project": n}, "source_version")
    require(digest(run.W/"commission.json") == read(run.W/"check1/gate.json")["commission_sha256"],
            "commission_changed")
    require(p == read(run.W/"commission.json")["project"], "project_changed")
    actual = canonical(p)
    require(actual == b["proposed"]["source"], "unverified_source")
    return rev, b, actual


def project(obs, rev, b, source):
    # Only drop this verified internal field in a fresh agent-facing object.
    require(obs["revisions"]["project"] == 1 and obs["revisions"]["design_brief"] == rev,
            "observation_version")
    proposed = obs["proposal"]
    require(proposed == b["proposed"] and proposed["source"] == source, "different_proposal")
    return obs | {"proposal": {k: v for k, v in proposed.items() if k != "source"}}


def status(store, state):
    obs = original_status(store, state)
    rev, b, source = binding(store)
    if state["agent"] == "analyst":
        obs = project(obs, rev, b, source)
    require(source not in encode(obs), "source_leak")
    return obs


def strict(m, raw):
    original_validate(m, raw)
    limit = m.max_input_tokens
    require(not limit or len(raw) + 1024 <= limit, "input_limit")
    data = json.loads(raw)
    require(data.get("model") == run.MODEL and data.get("max_tokens") == 9000
            and data.get("thinking") == {"type":"disabled"}, "body_limit")
    require(canonical(read(run.W/"commission.json")["project"]) not in raw.decode(), "source_leak")
    for msg in data["messages"]:
        require(type(msg.get("content", "")) in (str, type(None)), "nontext")
        require(not ({"reasoning_content","reasoning","images","audio"} & msg.keys()), "private_field")
    require(not re.search(r"(?i)(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)|"
                          r"(?<!\d)\d{17}[0-9x](?!\d)|BEGIN [A-Z ]*PRIVATE KEY|家庭住址|联系人电话",
                          raw.decode()), "private_data")


def active_analyst(db, task, work):
    """Require the current resumable child of this exact lead from a WAL-aware read."""
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as con:
        row=con.execute("select type, checkpoint from checkpoints where thread_id=? "
                        "and checkpoint_ns='' order by checkpoint_id desc limit 1",(task,)).fetchone()
    require(bool(row),"missing_parent")
    codec=offline.PackedCheckpoints(offline.JsonPlusSerializer())
    state=codec.loads_typed(row)["channel_values"]
    require(state["task_id"]==task and state["work_id"]==work
            and state["agent"]=="lead" and state["goal"]==run.GOAL
            and state.get("completion_type")=="ground_delivery","wrong_parent")
    pending=pending_assignments(state,["analyst"])
    require(len(pending)==1,"ambiguous_child")
    child=pending[0]["task_id"]
    saved=state["continuations"][child]
    require(not saved.get("read_only") and saved["scope"]=={"operation":"program"}
            and any(x.get("key")=="design_brief" and x.get("revision")==1
                    for x in saved["references"]),"child_scope")
    return child


def require_current_child(db, task, work, candidate):
    require(candidate == active_analyst(db,task,work),"child_identity")


def action(reply, versions):
    calls = reply.get("tool_calls", [])
    if len(calls) == 1:
        func = calls[0]["function"]
        name = func["name"]
        if name == "program_ground_floor":
            args = json.loads(func["arguments"])
            require(versions == {"project":1, "design_brief":1} and args.get("expected_revision")==1
                    and args.get("project_revision")==1, "programme_version")
            return name
        if name == "organize_ground_floor":
            require(versions.get("design_brief")==2 and not versions.get("ground_organization"),
                    "needs_capacity_or_revision_limit")
        if name == "delegate":
            args = json.loads(func["arguments"])
            if args.get("agent") == "analyst" and versions.get("design_brief")==1:
                identity=read(A/"preflight.json")
                require_current_child(run.DB,identity["task"],identity["work"],args.get("resume_from"))
    return original_action(reply, versions)


def ledger():
    lines = rows(C / "meter.jsonl")
    seen, spent = set(), 0
    require(len(lines) == 11 and [x.get("reason") for x in lines[-2:]] == ["scope","previous_stop"],
            "previous_stop_unknown")
    for i in range(3):
        reserve, use, done = lines[3*i:3*i+3]
        require([v["stage"] for v in (reserve,use,done)] == ["reserved","usage","action"]
                and all(v["n"] == i+1 for v in (reserve,use,done)), "missing_receipt")
        require(reserve["model"] == run.MODEL and reserve["prior_nano"] == spent
                and reserve["digest"] not in seen, "previous_reservation")
        usage = use["usage"]
        _, cost = run.account(dict(prompt_tokens=usage["input"],completion_tokens=usage["output"],
                                   total_tokens=usage["total"], completion_tokens_details={
                                       "reasoning_tokens":usage["reasoning"]}))
        spent += cost
        require(use["estimate_nano"] == cost and spent == use["total_nano"], "previous_cost")
        seen.add(reserve["digest"])
    require(spent == 16921800 and len(seen)==3, "meter")
    return seen, spent


def actual_data():
    manifest = read(B/"live-manifest.json")
    for name in ("project.sqlite3","events.jsonl","meter.jsonl","result.json","inspect.json","end.json"):
        require(digest(C/name) == digest(B/name) == manifest[str((C/name).relative_to(run.W.parents[2]))],
                "changed_checkpoint")
    for p in ("experiments/campus/live13.py","experiments/campus/diagnostic13.py"):
        require(digest(run.Path(p)) == manifest[str(run.Path(p))], "changed_experiment")
    require(not run.Path(str(run.DB)+"-wal").exists() or run.Path(str(run.DB)+"-wal").stat().st_size==0,
            "pending_writes")
    receipt = read(C/"inspect.json")
    require(receipt["goal"]==run.GOAL and receipt["completion_type"]=="ground_delivery" and
            receipt["status"]=="failed" and receipt["stop_reason"]=="model_error"
            and receipt["agent"]=="lead" and receipt["pending_nodes"]==["wait"]
            and receipt["delivery"]=={"current":False}, "wrong_checkpoint")
    require(run.revisions() == {"project":1,"design_brief":1}, "unexpected_versions")
    return receipt


def capture(rt, state):
    """Stop before budget claim. No model response is supplied."""
    agent = rt.agents[state["agent"]]
    collected = []
    original = runtime.prepare_turn

    def stop(*args, **kwargs):
        messages, defs, _ = original(*args, **kwargs)
        run.safe_payload(messages, defs)
        collected.append(encode(rt.model.request_body(messages, defs)).encode())
        raise offline.Captured()

    with patch.object(runtime,"prepare_turn",stop):
        try:
            rt.choose(state, agent, rt.scoped_tools(state,rt.registry(agent,False)))
        except offline.Captured:
            pass
    require(len(collected)==1, "prepare")
    return collected[0]


def rejected(fn):
    try:
        fn()
    except ModelError as exc:
        require(not exc.retryable, "retry")
        return str(exc)
    raise AssertionError("Expected rejection")



def check():
    old = actual_data()
    seen, spent = ledger()
    store = offline.Reader(run.DB)
    r, b, source = binding(store)
    task = old["task_id"]
    config = mediplan.graph_config(task)
    expected = dict(limit=68, used=5, remaining=63)
    require(old["budget"]==expected and TaskBudget(store).inspect(old)==expected, "budget_changed")
    require(old["task_id"]==rows(C/"result.json")[-1]["task_id"], "task_identity")
    ready = mediplan.settings()
    require(ready.get("LANGSMITH_TRACING","false").lower()!="true", "trace")
    m = run.Paid.from_agent_config(ready)
    with store.connection() as db, closing(sqlite3.connect(":memory:",check_same_thread=False)) as clone:
        db.backup(clone)
        saver = mediplan.SqliteSaver(clone)
        saver.serde=mediplan.PackedCheckpoints(saver.serde)
        graph=mediplan.mediplan(m, store, checkpointer=saver)
        snap = graph.get_state(config)
        require(bool(snap.interrupts) and snap.next==("wait",) and snap.values=={
            k:v for k,v in old.items() if k not in ["pending_nodes","budget","delivery"]}, "snapshot")
        yes, cmd = mediplan.continue_graph(snap,CONDITIONS)
        require(yes and isinstance(cmd,mediplan.Command), "not_waiting")
        # Execute the real wait transition on an in-memory checkpoint, before any choose.
        list(graph.stream(cmd, config, interrupt_before=["choose"],durability="sync"))
        following = graph.get_state(config)
        resumed = following.values
        require(following.next==("choose",) and resumed["messages"][:-1]==old["messages"]
                and resumed["messages"][-1]["content"]==CONDITIONS and resumed["status"]=="running"
                and resumed["turn_id"]!=old["turn_id"] and TaskBudget(store).inspect(resumed)==expected,
                "wrong_turn")
        for key in ["work_id","task_id","goal","task_start","completion_type","agent","task_step_limit",
                    "evidence","continuations","completion_scope","role_step_limits"]:
            require(old.get(key)==resumed.get(key), "state_"+key)
        items=pending_assignments(resumed,("analyst",))
        require(len(items)==1 and items[0]["status"]=="failed", "missing_child")
        child=items[0]["task_id"]
        inherited, replay=prepare_handoff(store,resumed,dict(agent="analyst",resume_from=child),
                                       ["project","design_brief"])
        require(inherited.get("resume_from")==child and
                any(v["key"]=="design_brief" and v["revision"]==1 for v in inherited["artifacts"]),
                "lost_publication")
        codec=offline.PackedCheckpoints(offline.JsonPlusSerializer())
        states=[codec.loads_typed((x,y))["channel_values"] for x,y in db.execute(
            "select type,checkpoint from checkpoints where thread_id=? and checkpoint_ns like "
            "'specialist_analyst:%' order by checkpoint_id",(task,))]
        prior=states[-2]
        require(prior["task_id"]==child and prior["agent"]=="analyst" and prior["steps"]==2
                and prior["work_id"]==resumed["work_id"],"lost_analyst")

    def assemble():
        return brief_design.runtime(m,store,mediplan.load_prompt,structure11=True,contacts11b="rank",
                                agent_step_budgets=mediplan.ROLE_STEP_BUDGETS)
    with patch.object(runtime.TaskBudget,"inspect",return_value=dict(limit=68, used=3, remaining=65)):
        raw = capture(assemble(),prior)
        require(len(raw)==read(C/"diagnostic.json")["body_bytes"] and raw.count(source.encode())==1,
                "original_request")
        require(rejected(lambda:original_validate(m,raw))=="scope","did_not_reproduce")
        with patch.object(brief_design,"status",status):
            clean=capture(assemble(),prior)
        strict(m,clean)
        # Only remove the one serialised source property in the original embedded JSON.
        entry=encode(',"source":'+encode(source))[1:-1].encode()
        require(raw.count(entry)==1 and raw.replace(entry,b"")==clean,"changed_other_fields")
    with patch.object(brief_design,"status",status):
        next_raw=capture(assemble(),resumed)
        strict(m,next_raw)
        require(sha256(next_raw).hexdigest() not in seen and child.encode() in next_raw,"duplicate")
    obs=original_status(store,prior)
    failures=[]
    for change in [{"proposal":obs["proposal"]|{"source":"a"*64}},
                   {"revisions":obs["revisions"]|{"project":2}},
                   {"revisions":obs["revisions"]|{"design_brief":0}}]:
        failures.append(rejected(lambda:project(obs|change,r,b,source)))
    for text in ["1"+"30"+"0"*8, "13"+"0 0000 0000","example@example.invalid","家庭住址","annotation.json",
                 "用户姓名","def private_example(",source,"https://example.invalid"]:
        body=json.loads(clean)
        body["messages"][0]["content"]+=" "+text
        failures.append(rejected(lambda:strict(m,encode(body).encode())))
    for fn in [lambda:run.allow(run.CAP-1,3,1),lambda:run.allow(spent,68,1),lambda:run.account(None),
               lambda:action({"tool_calls":[{"function":{"name":"organize_ground_floor"}}]},
                             {"project":1,"design_brief":2,"ground_organization":1})]:
        failures.append(rejected(fn))
    require(digest(C/"project.sqlite3")==digest(B/"project.sqlite3"), "original_mutated")
    cost=run.quote(len(next_raw),m.max_output_tokens)
    run.allow(spent,len(seen),cost)
    return dict(task=task, work=old["work_id"], child=child, checkpoint="wait", next="choose",
                same_history=True, replay_publications=len(replay), budget=expected, attempts=len(seen),
                estimate_nano=spent, next_pre_nano=cost, next_digest=sha256(next_raw).hexdigest(),
                negatives=failures, source_verified=True, removed="project_work.proposal.source",
                before_bytes=len(raw),after_bytes=len(clean),next_bytes=len(next_raw),
                versions=run.revisions(),model=m.name,network_attempts=0)


if __name__=="__main__" and sys.argv[1:]==["check"]:
    evidence=check()
    with (A/"preflight.json").open("x",encoding="utf8") as f:
        json.dump(evidence,f,indent=2,ensure_ascii=False)
    run.log("断网预检完成。以原库只读状态和内存检查点实际执行 wait → choose，在预算申请前停止。"
            "任务、工作、委派、版本和累计预算一致。核对匿名委托摘要，外发副本只移除 proposal.source，"
            f"保护性拒绝 {len(evidence['negatives'])} 项。没有发出付费请求。")
    print("verified",evidence["before_bytes"],evidence["after_bytes"],len(evidence["negatives"]))


def resume():
    # Compare a fresh dry transition and proof against the stored, pinned task.
    proof = read(A/"preflight.json")
    require(check() == proof, "changed_preflight")
    require(not any((A/name).exists() for name in ["meter.jsonl","events.jsonl","result.json","started"]),
            "already_attempted")
    run.R = A
    run.meter.seen, run.meter.used = ledger()
    with (A/"started").open("x",encoding="utf8") as f:
        f.write(run.now())
    run.log("实际入口 resume 原 task_id，工作 ID 不变。320 是模拟高峰假设，原任务未规定。"
            "请模型核对独立患者、高峰小时科室就诊次数、在场量和房表，续用原委派，任何修订须公开。"
            "若房表修订，计入唯一次反馈修订。原累计估算 0.0169218 元，倍率按 1，缓存按常规价。")

    def per_request(m, raw):
        strict(m,raw)
        if len(run.meter.seen)==3:
            require(sha256(raw).hexdigest()==proof["next_digest"], "resume_projection")
        budget = TaskBudget(offline.Reader(run.DB)).inspect({"work_id":proof["work"]})
        require(budget and budget["limit"]==68 and 6 <= budget["used"] <= 68
                and budget["used"] == 3 + len(run.meter.seen), "unplanned_step")

    # WAL-aware reads for the running store. Never use immutable on an active database.
    class RunningReader(offline.Reader):
        def __init__(self, db):
            self.url = db.resolve().as_uri() + "?mode=ro"

    args = ["--db",str(run.DB),"--events","resume",proof["task"],"--message",CONDITIONS]
    with patch.object(brief_design,"status",status), patch.object(run,"validate",per_request), \
          patch.object(run,"action_check",action), patch.object(mediplan,"ApiyiModel",run.Paid), \
          patch.object(offline,"Reader",RunningReader):
        try:
            with (A/"result.json").open("x",encoding="utf8") as out,redirect_stdout(out),redirect_stderr(run.Sink()):
                code = mediplan.main(args)
        finally:
            usage=TaskBudget(RunningReader(run.DB)).inspect({"work_id":proof["work"]})
            run.record("end.json",attempts=len(run.meter.seen),known_nano=run.meter.used,
                       versions=run.revisions(),budget=usage,stopped=run.meter.stopped)
            run.log(f"同一任务续接已结束，累计 {usage['used']} 步、{len(run.meter.seen)} 次尝试，"
                    f"已有用量估算 {run.meter.used/1e9:.7f} 元，版本 {run.revisions()}。不补测。")
    print("returned",code,usage,len(run.meter.seen),run.meter.used,run.revisions())


if __name__=="__main__" and sys.argv[1:]==["resume-bd3"]:
    resume()
