"""One explicitly authorized new decision in the existing task. No start, replay or retry."""
import sys, os, json, sqlite3
from contextlib import closing, redirect_stdout, redirect_stderr, ExitStack
from hashlib import sha256
from unittest.mock import patch
from dataclasses import replace
from .resume13 import (run, require, read, rows, digest, encode, offline, mediplan, runtime,
                       brief_design, TaskBudget, strict, status, active_analyst, ledger, rejected)
from core.tools import ToolError

C=run.W/"cold"
A=run.W/"continuation"
D=A/"dispatch"
Q=run.W/"reestimate"
R=Q/"session"
B=Q/"before"
L=run.W/"offline-revision"
if __name__=="__main__":
    sys.addaudithook(run.protect)
    if sys.argv[1:] != ["authorized-resume"]:
        sys.addaudithook(offline.deny)

NOTE=(
    "新授权：请在原任务中作出新决策，不重放先前未保存的动作。委托授权 Analyst 自主重估模拟客流和房表。"
    "先前分析反馈因缺少修订工具被阻断，现已修复。Lead 请用 delegate 续接当前 blocked Analyst，"
    "使用当前 resumable_assignments 中的 resume_from、task_scope={operation:program} 和新增的 "
    "revise_brief={brief_revision:1,project_revision:1,reason:具体复核理由} 授权修订。"
    "旧版每小时320是模型假设，不是客户要求。请独立推演本层高峰一小时独立到诊人数、初复诊/回诊次数、"
    "科室分配、每室服务率、利用率和诊室数；分开陪同与在场量。给出原值、新假设、依据和逐科算式。"
    "不要倒凑房数，不移用旧单位或声称有真实运营数据。模拟方案自动采用，明确局限并正式发布新版。"
    "本次任务书纠正单列，不消耗后面的一次拓扑与几何反馈修订。完成修订后继续原完整门诊层交付。"
    "按最新版交接给 Topology，使用实际 consult_access 和结构化组织工具，scoring=true。"
    "将真实反馈交回上游时，最多再修订一次组织和试排一次。没有必要不追加。"
    "根据实际证据检查整层、入口和使用，Lead 只能选当前合法方案。请勿引入外部案例、项目身份或个人资料。"
)
CAPACITY=(
    "任务书 r1 的 320 人次/小时和 36 次/小时接诊能力有矛盾。现授权重新推演模拟客流。"
    "按同一高峰小时明确独立患者、初诊与复诊/回诊接触、科室份额、每室服务率和利用率，"
    "逐科核对接触量≤可提供的问诊能力。给出模拟假设依据及与旧值的差异。"
    "陪同和门厅停留不计为问诊。依据本层分工自定功能数量，勿按原房数倒推。"
    "在本委派发布新版本。"
)


def context(store,state):
    obs=status(store,state)
    if state["agent"]=="lead" and obs["revisions"]["design_brief"]==1:
        obs["authorized_reassessment"]=CAPACITY
    if state["agent"]=="analyst" and state.get("handoff_context",{}).get("revise_brief"):
        obs["authorized_reassessment"]=CAPACITY
    if state["agent"]=="topology":
        obs["release_protocol"]=(
            "当前结构化模式要求 concept.structure.scoring=true。routes 须显式连通所有公共节点，"
            "parent 仅表达归属。仅有实际 Layout 反馈时按当前回执答复。"
            "形制来自你的方案，优先考虑公共分配、来向与功能组团相互关系。"
        )
    return obs


class Reader(offline.Reader):
    def __init__(self,db):
        self.url=db.resolve().as_uri()+"?mode=ro"


def restore():
    seen,spent=ledger()
    more=rows(D/"meter.jsonl")
    require(len(more)==9 and [e["stage"] for e in more]==["reserved","usage","action"]*2+
            ["reserved","usage","stop"] and more[-1]["reason"]=="child_identity","initial_ledger")
    for i in range(3):
        sent,receipt,action=more[3*i:3*i+3]
        require(sent["n"]==receipt["n"]==i+4 and sent["prior_nano"]==spent and
            sent["model"]==run.MODEL and sent["digest"] not in seen,"previous_request")
        u=receipt["usage"]
        _,cost=run.account(dict(prompt_tokens=u["input"],completion_tokens=u["output"],
            total_tokens=u["total"],completion_tokens_details=dict(reasoning_tokens=u["reasoning"])))
        spent+=cost
        require(cost==receipt["estimate_nano"] and spent==receipt["total_nano"],"usage")
        seen.add(sent["digest"])
    require(spent==30982700 and len(seen)==6 and len(rows(A/"meter.jsonl"))==1
            and read(A/"meter.jsonl")["stage"]=="stop","coverage")
    return seen,spent


def guard_produce(run_tool,args,read):
    # Enforce number of publications, not a sequence of model calls or a design.
    key=run_tool.publishes
    data=read(["design_brief","ground_organization","ground_study","floor_layout"])
    b,o,t,f=(data[k][0] for k in ("design_brief","ground_organization","ground_study","floor_layout"))
    if f or (key=="design_brief" and (b!=1 or o or t)):
        raise ToolError("publication_limit","已完成本轮任务书修正或选案，核对已发布版本。")
    if key!="design_brief" and b!=2:
        raise ToolError("revision_required","任务书 r1 尚未完成授权的容量复核与修订，请向 Lead 报告。")
    if key=="ground_organization":
        if o>=2 or o!=t:
            raise ToolError("feedback_required","只允许首版及一次有实际试排回执的修订。")
        if args["concept"]["structure"]["scoring"] is not True:
            raise ToolError("scoring","当前委托需使用真实 Frequency 软偏好，scoring=true。")
    if key=="ground_study" and (o!=t+1 or t>=2):
        raise ToolError("study_limit","只能对当前新发布的组织发起一次试排。")
    return run_tool.run(args,read)


normal_tools=brief_design.Night.scoped_tools


def scoped(self,state,available):
    from functools import partial
    tools=normal_tools(self,state,available)
    return {k:(replace(v,run=partial(guard_produce,v)) if v.publishes else v)
            for k,v in tools.items()}


def hooks(stack):
    stack.enter_context(patch.object(brief_design,"status",context))
    stack.enter_context(patch.object(brief_design.Night,"scoped_tools",scoped))


def checkpoint():
    manifest=read(A/"manifest.json")
    for f in (run.DB,C/"meter.jsonl",D/"meter.jsonl",D/"inspect.json",D/"result.json",
              A/"meter.jsonl",run.W/"commission.json"):
        if f.name=="commission.json":
            expected=read(run.W/"check1/gate.json")["commission_sha256"]
        else:
            expected=manifest[str(f.relative_to(run.W.parents[2]))]
        require(digest(f)==expected,"source_digest")
    require(digest(run.DB)==digest(B/"project.sqlite3"),"db_changed")
    require(not run.Path(str(run.DB)+"-wal").exists() or not run.Path(str(run.DB)+"-wal").stat().st_size,
            "unsealed")
    require(all(digest(run.Path(k))==v for k,v in read(L/"integrity.json")["files"].items()),
            "revision_integrity")
    require(read(L/"privacy01/projection.json")["network"]==[] and
            read(L/"fault03/crash/assertions.json")["operation_ids"]==1,"offline_proofs")
    orig=read(D/"inspect.json")
    require(orig["result"]=="child_identity" and orig["status"]=="failed" and
            orig["budget"]==dict(limit=68,used=9,remaining=59) and orig["goal"]==run.GOAL
            and orig["delivery"]=={"current":False} and orig["agent"]=="lead","pause")
    require(run.revisions()=={"project":1,"design_brief":1},"unexpected_artifacts")
    return orig


def check():
    state=checkpoint()
    seen,cost=restore()
    task,work=state["task_id"],state["work_id"]
    child=active_analyst(run.DB,task,work)
    require(child!=read(A/"preflight.json")["child"],"wrong_child")
    store=offline.Reader(run.DB)
    cfg=mediplan.settings()
    require(cfg.get("LANGSMITH_TRACING","false").lower()!="true","cloud_trace")
    model=run.Paid.from_agent_config(cfg)
    require(model.max_output_tokens==9000 and model.name==run.MODEL,"route")
    config=mediplan.graph_config(task)
    raw=[]
    prepare=runtime.prepare_turn

    def intercept(*args,**kwargs):
        messages,defs,_=prepare(*args,**kwargs)
        proposed=args[1]
        require(proposed["messages"]==state["messages"]+[dict(role="user",content=NOTE)]
                and proposed["work_id"]==work and proposed["agent"]=="lead"
                and proposed["task_id"]==task and proposed["continuations"]==state["continuations"],
                "new_decision")
        tools={v["function"]["name"]:v["function"] for v in defs}
        require("revise_brief" in tools["delegate"]["parameters"]["properties"]
                and child in messages[0]["content"],"missing_grant")
        run.safe_payload(messages,defs)
        raw.append(encode(model.request_body(messages,defs)).encode())
        raise offline.Captured()

    with ExitStack() as stack, store.connection() as db, closing(sqlite3.connect(":memory:",check_same_thread=False)) as copy:
        hooks(stack)
        db.backup(copy)
        saver=mediplan.SqliteSaver(copy)
        saver.serde=mediplan.PackedCheckpoints(saver.serde)
        graph=mediplan.mediplan(model,store,checkpointer=saver)
        snap=graph.get_state(config)
        require(snap.next==("wait",) and snap.interrupts and snap.values=={
            k:v for k,v in state.items() if k not in ("budget","pending_nodes","delivery")},"snapshot")
        require(TaskBudget(store).inspect(snap.values)==state["budget"],"ledger_budget")
        yes,cmd=mediplan.continue_graph(snap,NOTE)
        require(yes and isinstance(cmd,mediplan.Command),"not_waiting")
        with patch.object(runtime,"prepare_turn",intercept):
            try:
                list(graph.stream(cmd,config,durability="sync"))
            except offline.Captured:
                pass
    require(len(raw)==1,"capture")
    body=raw[0]
    strict(model,body)
    sig=sha256(body).hexdigest()
    require(sig not in seen,"prior_request")
    held=run.quote(len(body),9000)
    run.allow(cost,len(seen),held)
    for bad in ["1"+"30"+"0"*8,"example@example.invalid","annotation.json","人员家庭住址"]:
        value=json.loads(body)
        value["messages"][-1]["content"]+=" "+bad
        rejected(lambda:strict(model,encode(value).encode()))
    rejected(lambda:run.allow(run.CAP-held,6,held))
    rejected(lambda:run.allow(cost,68,held))
    rejected(lambda:run.account(None))
    require(digest(run.DB)==digest(B/"project.sqlite3"),"proof_mutation")
    return dict(task=task,work=work,child=child,steps=9,attempts=6,estimate_nano=cost,
                first_bytes=len(body),first_digest=sig,first_pre_nano=held,model=run.MODEL,
                decisions="new",history_matches=True,privacy=True,negative_checks=7,network=0)


def observed(reply,state):
    # A schema error belongs to the official dispatcher. Preserve the signed action's
    # actual parameters locally for diagnosis before any execution checks.
    calls=reply.get("tool_calls") or []
    actions=[dict(id=c["id"],name=c["function"]["name"],arguments=c["function"]["arguments"]) for c in calls]
    run.record("decisions.jsonl",n=len(run.meter.seen),actions=actions,versions=state)
    return ",".join(x["name"] for x in actions) or "text"


def dispatch():
    proof=read(Q/"preflight.json")
    require(check()==proof,"changed_preflight")
    require(not R.exists(),"already_attempted")
    R.mkdir()
    run.R=R
    run.meter.seen,run.meter.used=restore()
    def before(m,raw):
        strict(m,raw)
        n=len(run.meter.seen)+1
        if n==7:
            require(sha256(raw).hexdigest()==proof["first_digest"],"projection_changed")
        budget=TaskBudget(Reader(run.DB)).inspect({"work_id":proof["work"]})
        require(budget and budget["limit"]==68 and budget["used"]==n+3<=68,"step_ledger")
        run.record("projection.jsonl",n=n,step=budget["used"],bytes=len(raw),
                   digest=sha256(raw).hexdigest(),route=run.target(m),model=m.name,
                   privacy="strict",anonymous=True,max_output=m.max_output_tokens)
    run.log("原库 resume 续接第 10 个工作步，新增独立授权信息。此前 6 个请求摘要均已防重，"
            "使用原费用计量器，禁止重发、自动路由、并发及外部知识库。")
    args=["--db",str(run.DB),"--events","resume",proof["task"],"--message",NOTE]
    with ExitStack() as stack:
        hooks(stack)
        stack.enter_context(patch.object(run,"validate",before))
        stack.enter_context(patch.object(run,"action_check",observed))
        stack.enter_context(patch.object(mediplan,"ApiyiModel",run.Paid))
        try:
            with (R/"result.json").open("x",encoding="utf8") as f, redirect_stdout(f),redirect_stderr(run.Sink()):
                code=mediplan.main(args)
        finally:
            budget=TaskBudget(Reader(run.DB)).inspect({"work_id":proof["work"]})
            run.record("end.json",attempts=len(run.meter.seen),known_nano=run.meter.used,
                       budget=budget,versions=run.revisions(),stopped=run.meter.stopped)
            run.log(f"本次真实续接结束。累计 {budget['used']} 步，{len(run.meter.seen)} 请求，"
                    f"已知用量预估 {run.meter.used/1e9:.7f} 元。版本 {run.revisions()}。")
    print("exit",code,budget,len(run.meter.seen),run.meter.used,run.revisions())


if __name__=="__main__":
    if sys.argv[1:]==["offline-check"]:
        p=check()
        with (Q/"preflight.json").open("x",encoding="utf8") as f:
            json.dump(p,f,indent=2)
        run.log(f"正式图断网复验通过，原工作与委派、累计账本、授权工具、隐私与去重确认。"
                f"首个新增请求 {p['first_bytes']} 字节，含 9000 输出的预估预留 {p['first_pre_nano']/1e9:.6f} 元。")
        print("verified",p["steps"],p["attempts"],p["first_bytes"])
    elif sys.argv[1:]==["authorized-resume"]:
        dispatch()
    else:
        raise SystemExit("Specify action")
