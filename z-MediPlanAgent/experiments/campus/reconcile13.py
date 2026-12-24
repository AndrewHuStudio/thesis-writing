"""Reconcile the local schema mismatch before dispatch; requires ZERO new reservations."""
import sys, json, sqlite3
from contextlib import closing,redirect_stdout,redirect_stderr
from hashlib import sha256
from unittest.mock import patch
from . import resume13 as r
from .resume13 import (A,B,C,run,require,read,digest,rows,offline,mediplan,brief_design,runtime,
                       TaskBudget,strict,action,status,ledger,encode)

D=A/"dispatch"


def graph_check(path,m, *, old):
    previous = read(B/"inspect.json")
    store = offline.Reader(path)
    r.binding(store)
    config = mediplan.graph_config(previous["task_id"])
    with store.connection() as db, closing(sqlite3.connect(":memory:",check_same_thread=False)) as clone:
        db.backup(clone)
        saver = mediplan.SqliteSaver(clone)
        saver.serde=mediplan.PackedCheckpoints(saver.serde)
        graph=mediplan.mediplan(m,store,checkpointer=saver)
        snap=graph.get_state(config)
        state=snap.values
        require(snap.next==("wait",) and snap.interrupts and state["status"]=="failed", "not_paused")
        for key in ["task_id","work_id","goal","task_start","evidence","continuations","completion_type",
                    "completion_scope","task_step_limit","role_step_limits","agent"]:
            require(state.get(key)==previous.get(key),"wrong_"+key)
        demand={"role":"user","content":r.CONDITIONS}
        require(state["messages"]==previous["messages"]+([] if old else [demand]),"history")
        require(TaskBudget(store).inspect(state)==dict(used=5 if old else 6,limit=68,
                                                       remaining=63 if old else 62),"steps")
        yes,cmd=mediplan.continue_graph(snap,r.CONDITIONS if old else None)
        require(yes and isinstance(cmd,mediplan.Command),"cannot_resume")
        bodies=[]
        prepare=runtime.prepare_turn

        def capture(*args,**kw):
            messages,defs,_=prepare(*args,**kw)
            run.safe_payload(messages,defs)
            require(args[1]["agent"]=="lead" and args[1]["messages"]==previous["messages"]+[demand],
                    "lost_history")
            bodies.append((encode(m.request_body(messages,defs)).encode(),args[1]))
            raise offline.Captured()

        # Capture the graph's actual tool definitions before claim or model I/O.
        with patch.object(runtime,"prepare_turn",capture):
            try:
                list(graph.stream(cmd,config,durability="sync"))
            except offline.Captured:
                pass
        require(len(bodies)==1,"uncertain_payload")
        raw,lead=bodies[0]
        strict(m,raw)
        tools=[t["function"]["name"] for t in json.loads(raw)["tools"]]
        require(set(tools)=={"delegate","finish"},"missing_lead_schema")
        if old:
            rt=brief_design.runtime(m,store,mediplan.load_prompt,structure11=True,contacts11b="rank",
                                agent_step_budgets=mediplan.ROLE_STEP_BUDGETS)
            wrong=r.capture(rt,lead)
            require(sha256(wrong).hexdigest()==read(A/"preflight.json")["next_digest"],"cannot_reproduce")
            left,right=json.loads(wrong),json.loads(raw)
            require(left.pop("tools")!=right.pop("tools") and left==right,"other_difference")
        return raw,tools


def verify():
    proof=read(A/"preflight.json")
    require(read(A/"meter.jsonl")["reason"]=="resume_projection"
            and [v["stage"] for v in rows(A/"meter.jsonl")]==["stop"]
            and read(A/"end.json")["attempts"]==3 and read(A/"end.json")["known_nano"]==16921800,
            "additional_attempt")
    require(read(A/"result.json")["result"]=="resume_projection"
            and read(A/"result.json")["work_id"]==proof["work"],"work_changed")
    for file in ("meter.jsonl","events.jsonl","end.json","inspect.json","result.json"):
        require(digest(C/file)==digest(B/file),"base_changed")
    require(run.revisions()==proof["versions"],"version_change")
    seen,spent=ledger()
    cfg=mediplan.settings()
    require(cfg.get("LANGSMITH_TRACING","false").lower()!="true","cloud_trace")
    m=run.Paid.from_agent_config(cfg)
    with patch.object(brief_design,"status",status):
        first,t1=graph_check(B/"project.sqlite3",m,old=True)
        raw,t2=graph_check(run.DB,m,old=False)
    require(t1==t2 and json.loads(first)["messages"][1:]==json.loads(raw)["messages"][1:],"message_change")
    amount=run.quote(len(raw),m.max_output_tokens)
    run.allow(spent,len(seen),amount)
    sig=sha256(raw).hexdigest()
    require(sig not in seen,"already_paid")
    return dict(task=proof["task"],work=proof["work"],budget=6,prior_attempts=len(seen),
                same_messages=True,only_previous_delta="tools",next_bytes=len(raw),next_digest=sig,
                tools=t2,first_estimate_nano=amount,db=digest(run.DB))


if __name__=="__main__":
    sys.addaudithook(run.protect)
    if sys.argv[1:]==["verify"]:
        sys.addaudithook(offline.deny)
        value=verify()
        if (A/"verified.json").exists():
            require(read(A/"verified.json")==value, "unstable")
        else:
            with (A/"verified.json").open("x",encoding="utf8") as f:
                json.dump(value,f,indent=2)
        print(value["tools"],value["next_bytes"])

def dispatch():
    proof=read(A/"verified.json")
    require(verify()==proof,"changed_projection")
    D.mkdir()
    run.R = D
    run.meter.seen,run.meter.used=ledger()
    run.log("核查第 6 步。原预检漏了 Lead 的委派定义，逐字段证明仅 tools 不同。"
            "现直接在实际图捕获提交前投影，正式可见 finish、delegate。预算已用 6，余 62。"
            "原库和全部消息保留，通过 resume 无新增消息续接。尚无任何新增网络预留。")
    def per_request(m, raw):
        strict(m,raw)
        if len(run.meter.seen)==3:
            require(sha256(raw).hexdigest()==proof["next_digest"], "resume_projection")
        budget = TaskBudget(offline.Reader(run.DB)).inspect({"work_id":proof["work"]})
        require(budget and budget["limit"]==68 and 6 <= budget["used"] <= 68
                and budget["used"] == 4 + len(run.meter.seen), "unplanned_step")

    # WAL-aware reads for the running store. Never use immutable on an active database.
    class RunningReader(offline.Reader):
        def __init__(self, db):
            self.url = db.resolve().as_uri() + "?mode=ro"

    args = ["--db",str(run.DB),"--events","resume",proof["task"]]
    with patch.object(brief_design,"status",status), patch.object(run,"validate",per_request), \
          patch.object(run,"action_check",action), patch.object(mediplan,"ApiyiModel",run.Paid), \
          patch.object(offline,"Reader",RunningReader):
        try:
            with (D/"result.json").open("x",encoding="utf8") as out,redirect_stdout(out),redirect_stderr(run.Sink()):
                code = mediplan.main(args)
        finally:
            usage=TaskBudget(RunningReader(run.DB)).inspect({"work_id":proof["work"]})
            run.record("end.json",attempts=len(run.meter.seen),known_nano=run.meter.used,
                       versions=run.revisions(),budget=usage,stopped=run.meter.stopped)
            run.log(f"同一任务续接已结束，累计 {usage['used']} 步、{len(run.meter.seen)} 次尝试，"
                    f"已有用量估算 {run.meter.used/1e9:.7f} 元，版本 {run.revisions()}。不补测。")
    print("returned",code,usage,len(run.meter.seen),run.meter.used,run.revisions())


if __name__=="__main__" and sys.argv[1:]==["resume-bd3"]:
    dispatch()
