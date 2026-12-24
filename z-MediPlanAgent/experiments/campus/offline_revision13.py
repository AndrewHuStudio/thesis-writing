"""Offline native CLI replay. Replies are new fixtures, never a reconstruction of paid reply 6."""
from pathlib import Path
import os
import sys
import json
import shutil
from contextlib import redirect_stdout, redirect_stderr
from hashlib import sha256
from unittest.mock import patch

W = Path("workspace/acceptance/13-1224").resolve()
ROOT = W / "offline-revision"
SOURCE = ROOT / "snapshot.sqlite3"
PROGRAM = "program_ground_floor"
BRIEF = "design_brief"
NETWORK = []


def local_only(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "http.client.connect", "urllib.Request"):
        NETWORK.append(event)
        raise PermissionError("offline")
    if event == "sqlite3.connect" and str(args[0]) != ":memory:":
        if "offline-revision" not in str(args[0]) or "snapshot.sqlite3" in str(args[0]):
            raise PermissionError("Isolated clones only")
    if event == "open" and isinstance(args[0], str):
        p = Path(args[0])
        if p.name in (".env", "local.env"):
            raise PermissionError("No secrets needed")


if __name__ == "__main__":
    sys.addaudithook(local_only)
    os.environ.update(
        MEDIPLAN_BUILDING_EXPERIMENT="brief09", MEDIPLAN_HANDOFF_EXPERIMENT="contacts11b",
        MEDIPLAN_ROOM_TARGETS="programme-area/1", MEDIPLAN_ACCESS_MODEL="Frequency",
        LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false", MEDIPLAN_SCALE_RUN="denied"
    )

import mediplan
from core.store import Store
from core.continuity import pending_assignments
from core.model import encode
from agents.scale_design import safe_payload


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def save(file, data):
    with file.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def fork(group, label):
    case = group / label
    case.mkdir()
    db = case / "project.sqlite3"
    shutil.copyfile(SOURCE, db)
    assert sha(db) == read(ROOT / "inputs.json")["db"]
    return case


def cli(case, tag, args, script=None):
    assert case.is_relative_to(ROOT) and args[0] in {"resume", "inspect"}
    cmd = ["--db", str(case / "project.sqlite3"), "--env-file", str(ROOT / "offline.env"),
           "--events", *args]
    with (case / (tag + ".json")).open("x", encoding="utf8") as out, \
         (case / (tag + ".log")).open("x", encoding="utf8") as err, \
         redirect_stdout(out), redirect_stderr(err), \
         patch.object(mediplan.ApiyiModel, "from_agent_config", return_value=script) as factory:
        code = mediplan.main(cmd)
        assert factory.call_count == int(script is not None)
    if args[0]=="inspect":
        assert code==0
    return read(case / (tag + ".json"))


def finish(status):
    return "finish", dict(status=status,message="隔离测试。只验证修订接口，不作容量或平面结论。")


class Offline:
    name = "offline-simulated-13-revision"

    def __init__(self, case, state, scenario):
        self.case = case
        self.scenario = scenario
        self.state = state
        self.actions = []
        self.request = next(x["arguments"] for x in state["evidence"] if x.get("artifact") ==
                            dict(key=BRIEF, revision=1))
        self.current = pending_assignments(state, ["analyst"])[0]["task_id"]
        self.old = state["continuations"][self.current]["resume_from"]
        self.request = self.request | dict(
            expected_revision=1,
            assumptions=self.request["assumptions"]+" 离线测试标注。320 及分科容量待复核，口径未确定。",
            decision=self.request["decision"]+" 本次仅附加容量疑点，未改客流、服务率或房间数。"
        )

    def delegation(self):
        args = dict(agent="analyst", task_scope={"operation":"program"},
                    resume_from=self.current, assignment="离线模拟。复核旧版策划并注明容量待核，不替用户设定新业务量。")
        if self.scenario not in ("baseline","no_intent","fresh"):
            args["revise_brief"] = dict(brief_revision=1, project_revision=1, reason="容量口径需复核")
        if self.scenario == "fresh":
            del args["resume_from"]
        if self.scenario == "old_child":
            args["resume_from"] = self.old
        if self.scenario == "bad_base":
            args["revise_brief"]["brief_revision"] = 2
        if self.scenario == "bad_project":
            args["revise_brief"]["project_revision"] = 2
        if self.scenario == "no_child":
            del args["resume_from"]
        if self.scenario == "wrong_role":
            args.update(agent="topology",task_scope={"operation":"organize","brief_revision":1})
            del args["resume_from"]
        return "delegate", args

    def complete(self, messages, definitions, publish):
        assert len(self.actions)<8, "Stop runaway fixture"
        safe_payload(messages,definitions)
        task = json.loads(messages[0]["content"].split("Current task completion standard: ")[-1])
        who = task["task_type"]
        view = task["project_work"]
        tools = {v["function"]["name"]:v["function"] for v in definitions}
        if who=="ground_delivery":
            name,args = self.delegation() if not self.actions else finish("blocked")
        else:
            assert who=="requirements"
            index = sum(a["task"]==who for a in self.actions)
            if self.scenario=="baseline":
                name,args = finish("blocked")
            elif index==0 and self.scenario=="early_finish":
                name,args=finish("completed")
            elif index==0:
                name,args=PROGRAM,self.request.copy()
                if self.scenario=="bad_write":
                    args["expected_revision"]=0
                if self.scenario=="success":
                    assert PROGRAM in tools
                    schema=tools[PROGRAM]["parameters"]["properties"]
                    assert schema["expected_revision"]["const"]==schema["project_revision"]["const"]==1
                    assert not view["completion_check"]["ready"]
            elif self.scenario=="success":
                assert PROGRAM not in tools and view["completion_check"]["ready"]
                name,args=finish("completed")
            else:
                name,args=finish("blocked")
        token=f"offline-{self.scenario}-{len(self.actions)}"
        self.actions.append(dict(task=who,visible=sorted(tools),action=name,call=token,
                                 ready=view["completion_check"]["ready"]))
        return dict(role="assistant",content="",tool_calls=[dict(
            id=token,type="function",function=dict(name=name,arguments=encode(args)))])


def simulate(group, scenario):
    case=fork(group,scenario)
    ident=read(W/"continuation/preflight.json")["task"]
    state=cli(case,"before",["inspect",ident])
    assert state["budget"]["used"]==9 and state["agent"]=="lead" and state["result"]=="child_identity"
    agent=Offline(case,state,scenario)
    result=cli(case,"response",["resume",ident,"--message","隔离回归。本轮回复均由测试脚本生成。"],agent)
    save(case/"simulated.json",agent.actions)
    after=cli(case,"after",["inspect",ident])
    assert after["work_id"]==state["work_id"]==result["work_id"]
    assert after["task_id"]==state["task_id"] and after["budget"]["used"]==9+len(agent.actions)
    assert after["delivery"]=={"current":False} and not NETWORK
    rows=[json.loads(l) for l in (case/"response.log").read_text("utf8").splitlines() if l.startswith("{")]
    receipts=[e["receipt"] for e in rows if e["kind"]=="tool_result"]
    errors=[r["error"]["code"] for r in receipts if not r["ok"]]
    store=Store(case/"project.sqlite3")
    old=store.read_revision(BRIEF,1)[0]
    rev,new=store.read([BRIEF])[BRIEF]
    assert rev==(2 if scenario=="success" else 1)
    if scenario=="success":
        assert old["problem"]["rooms"]==new["problem"]["rooms"] and old["proposed"]==new["proposed"]
        assert new["sources"]==old["sources"] and new["analysis"]!=old["analysis"]
        assert old["problem"]["brief"]["peak_hour"]==new["problem"]["brief"]["peak_hour"]==320
        assert new["prediction"]["model"]=="Frequency"
        assert not errors and any(e.get("artifact")==dict(key=BRIEF,revision=2) for e in after["evidence"])
        assert any(r.get("data",{}).get("agent")=="analyst" and r["data"]["status"]=="completed"
                   for r in receipts)
    result=dict(case=scenario,errors=errors,tools=[v["visible"] for v in agent.actions if v["task"]=="requirements"],
                revision=rev,steps=len(agent.actions),r1=sha256(encode(old).encode()).hexdigest())
    save(case/"summary.json",result)
    print(scenario,errors,result["tools"],rev,flush=True)
    return result


if __name__=="__main__" and sys.argv[1:]==["baseline"]:
    group=ROOT/"before"
    group.mkdir()
    result=simulate(group,"baseline")
    assert result["tools"]==[["finish"]] and not result["errors"]


def check_matrix(folder):
    group=ROOT/folder
    group.mkdir()
    errors={"success":[],"no_intent":["permission_denied"],"fresh":["permission_denied"],
            "bad_base":["stale_source"],"bad_project":["stale_source"],
            "wrong_role":["invalid_revision"],"old_child":["invalid_continuation"],
            "no_child":["invalid_revision"],"early_finish":["completion_unverified"],
            "bad_write":["invalid_input"]}
    records=[]
    for scenario, expected in errors.items():
        record=simulate(group,scenario)
        assert record["errors"]==expected,(scenario,record["errors"],expected)
        assert record["r1"]==read(ROOT/"before/baseline/summary.json")["r1"]
        records.append(record)
    save(group/"results.json",dict(mode="offline-scripted",cases=records,network=NETWORK))
    print("verified",len(records),"network",len(NETWORK))


if __name__=="__main__" and sys.argv[1:2]==["matrix"]:
    check_matrix(sys.argv[2])


def race(db, params, publish):
    # Two independent SQLite connections race the exact validated r1 request.
    # No outcome from this additional clone is presented to the CLI as its own.
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from core.store import StaleState
    wait = Barrier(2)
    writers = [Store(db), Store(db)]

    def attempt(index):
        wait.wait(timeout=10)
        try:
            result = publish(writers[index], "race-"+str(index), **params)
            return result["revision"]
        except StaleState:
            return "stale"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (0, 1)))
    assert set(results)=={2, "stale"}
    assert writers[0].read_revision(BRIEF,3) is None
    save(db.parent/"race.json", dict(mode="offline-store-race", result=results, third_version=False))


def fault(folder, scenario):
    case=fork(folder,scenario)
    task=read(W/"continuation/preflight.json")["task"]
    snap=cli(case,"base",["inspect",task])
    fixture=Offline(case,snap,"success")
    publish=Store.publish
    writes=[]
    from core.store import StaleState

    def observed(store,operation_id,**opts):
        assert opts["key"]==BRIEF and opts["expected_revision"]==1
        receipt=publish(store,operation_id,**opts)
        writes.append(operation_id)
        if scenario=="crash" and len(writes)==1:
            raise KeyboardInterrupt()
        if scenario=="atomic":
            race(fork(folder,"race")/"project.sqlite3",opts,publish)
            assert receipt==publish(store,operation_id,**opts)
            try:
                publish(store,operation_id,**(opts|{"request":["changed"]}))
            except ValueError:
                pass
            else:
                raise AssertionError("changed request reused an operation ID")
            try:
                publish(store,"different-operation",**opts)
            except StaleState:
                pass
            else:
                raise AssertionError("lost update")
        return receipt

    with patch.object(Store,"publish",observed):
        try:
            result=cli(case,"first",["resume",task,"--message","断网事务恢复验证。"],fixture)
        except (KeyboardInterrupt,json.JSONDecodeError):
            if scenario!="crash":
                raise
        if scenario=="crash":
            saved=cli(case,"paused",["inspect",task])
            assert Store(case/"project.sqlite3").read([BRIEF])[BRIEF][0]==2
            assert saved["pending_nodes"]==["specialist_analyst"]
            result=cli(case,"continue",["resume",task],fixture)
    save(case/"calls.json",fixture.actions)
    current=cli(case,"final",["inspect",task])
    store=Store(case/"project.sqlite3")
    assert result["work_id"]==snap["work_id"]
    assert store.read([BRIEF])[BRIEF][0]==2 and store.read_revision(BRIEF,3) is None
    assert any(e.get("artifact")==dict(key=BRIEF,revision=2) for e in current["evidence"])
    assert len(set(writes))==1 and len(writes)==(2 if scenario=="crash" else 1)
    assert sum(row["action"]==PROGRAM for row in fixture.actions)==1
    assert current["budget"]["used"]==9+len(fixture.actions)
    save(case/"assertions.json",dict(mode="offline-scripted",scenario=scenario,revision=2,
         publication_invocations=len(writes),operation_ids=len(set(writes)),analyst_program_decisions=1,
         network=len(NETWORK),status=current["status"]))
    print("PASS",scenario,len(writes),len(set(writes)),flush=True)


if __name__=="__main__" and sys.argv[1:2]==["faults"]:
    group=ROOT/sys.argv[2]
    group.mkdir()
    for case in ("atomic","crash"):
        fault(group,case)


def protected_offline(group):
    # Reuse the local transport's projection and scanner only. No settings, endpoint
    # access, completion or paid transport instance is used to run the graph.
    from . import resume13 as checks
    from agents import brief_design
    from core.model import ApiyiModel
    from core.continuity import preceding_assignment
    from core.budget import TaskBudget
    os.environ.update(MEDIPLAN_SCALE_RUN="denied",LANGSMITH_TRACING="false")
    fixture=ApiyiModel(checks.run.MODEL,"offline-dummy",base_url=checks.run.ENDPOINT,custom_config=True)
    prior=read(W/"continuation/preflight.json")
    db5=group/"prior.sqlite3"
    shutil.copyfile(W/"continuation/before/project.sqlite3",db5)
    control=fork(group,"control")
    db9=control/"project.sqlite3"
    ids=(prior["task"],prior["work"])
    before=checks.active_analyst(db5,*ids)
    now=checks.active_analyst(db9,*ids)
    assert before==prior["child"] and now!=before
    for db,valid,invalid in [(db5,before,now),(db9,now,before)]:
        checks.require_current_child(db,*ids,valid)
        for bad in (None,invalid,"not-a-real-id"):
            assert checks.rejected(lambda:checks.require_current_child(db,*ids,bad))=="child_identity"
        assert checks.rejected(lambda:checks.require_current_child(db,ids[0],"wrong",valid))=="wrong_parent"
        assert checks.rejected(lambda:checks.require_current_child(db,"wrong",ids[1],valid))=="missing_parent"

    store=Store(db9)
    n,b,source=checks.binding(store)
    state=cli(control,"inspect",["inspect",ids[0]])
    assert state["result"]=="child_identity" and state["pending_nodes"]==["wait"]
    assert preceding_assignment(state,dict(agent="analyst",resume_from=now))["status"]=="blocked"
    prev=read(W/"continuation/dispatch/end.json")
    bills=checks.rows(W/"continuation/dispatch/meter.jsonl")
    assert prev["attempts"]==6 and prev["known_nano"]==30982700
    assert [v["stage"] for v in bills if v["n"]==6]==["reserved","usage","stop"]
    assert state["messages"][-1]["role"]=="tool" and state["stop_reason"]=="model_error"
    assert TaskBudget(store).inspect(state)==dict(limit=68,used=9,remaining=59)
    child=state["continuations"][now]
    assert child["publications"][0]["artifact"]==dict(key=BRIEF,revision=1)
    assert source==checks.canonical(read(W/"commission.json")["project"])
    obs=dict(proposal=b["proposed"],revisions={"project":1,BRIEF:1})
    assert source not in encode(checks.project(obs,n,b,source))
    assert b["proposed"]["source"]==source
    for change in ({"proposal":b["proposed"]|{"source":"a"*64}},
                   {"revisions":{"project":2,BRIEF:1}},{"revisions":{"project":1,BRIEF:2}}):
        assert checks.rejected(lambda:checks.project(obs|change,n,b,source)) in {
            "different_proposal","observation_version"}
    simulated=Offline.complete
    trace=[]

    def inspect_turn(self,messages,definitions,publish):
        raw=encode(fixture.request_body(messages, definitions)).encode()
        checks.strict(fixture,raw)
        assert source.encode() not in raw
        for bad in ["1"+"30"+"0"*8,"13"+"0 0000 0000","example@example.invalid","家庭住址",
                    "annotation.json","用户姓名","def example(",source,"https://example.invalid"]:
            body=json.loads(raw)
            body["messages"][0]["content"]+=" "+bad
            assert checks.rejected(lambda:checks.strict(fixture,encode(body).encode())) in {
                "private_data","scope","source_leak"}
        trace.append(dict(bytes=len(raw),removed=True,negative_controls=9))
        return simulated(self,messages,definitions,publish)

    # Verify the regenerated, version-bound messages at the real application boundary.
    with patch.object(brief_design,"status",checks.status),patch.object(Offline,"complete",inspect_turn):
        test=simulate(group,"success")
    assert len(trace)==4 and not NETWORK
    revised=Store(group/"success/project.sqlite3")
    assert checks.binding(revised)[0]==2
    assert revised.read_revision(BRIEF,1)[0]==b
    assert revised.read([BRIEF])[BRIEF][1]["revision_link"]["brief_revision"]==1
    assert all(e["action"]!=PROGRAM for e in read(group/"success/simulated.json")[2:])
    assert sha(SOURCE)==read(ROOT/"inputs.json")["db"]
    save(group/"projection.json",dict(mode="offline-scripted",dynamic=trace,version_rejections=3,
         child_checks=12,prior_paid_recoverable=False,paid_reply_6_saved=False,prior_steps=9,
         paid_attempts=6,prior_nano=30982700,network=NETWORK))
    print("PASS",len(trace),"offline projections","both revisions bound",flush=True)


if __name__=="__main__" and sys.argv[1:2]==["privacy"]:
    group=ROOT/sys.argv[2]
    group.mkdir()
    protected_offline(group)
