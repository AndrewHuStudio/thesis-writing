"""Network disabled. Verify the saved task, exact fifth request and stop after the sixth."""
import sys,json
from hashlib import sha256
from unittest.mock import patch
from .resume13 import (A,B,C,run,require,read,rows,offline,mediplan,brief_design,runtime,
                       TaskBudget,strict,status,ledger,encode,capture,pending_assignments,binding)
from agents import group_design
from core.continuity import preceding_assignment
from core.tools import ToolError

D=A/"dispatch"


def audit():
    original=read(B/"inspect.json")
    state=read(D/"inspect.json")
    result=read(D/"result.json")
    assert all(state[k]==original[k] for k in ("work_id","task_id","goal","task_start",
                                               "completion_scope","agent","task_step_limit"))
    assert state["task_id"]==result["task_id"] and state["work_id"]==result["work_id"]
    assert state["budget"]==dict(used=9,remaining=59,limit=68) and state["status"]=="failed"
    assert state["delivery"]=={"current":False} and "Need current floor_layout" in (D/"handoff.failure").read_text()
    assert state["messages"][:len(original["messages"])]==original["messages"]
    assert state["pending_nodes"]==["wait"] and state["stop_reason"]=="model_error"
    current=pending_assignments(state,["analyst"])
    old=read(A/"preflight.json")["child"]
    child=current[0]["task_id"]
    assert len(current)==1 and current[0]["status"]=="blocked" and child!=old
    assert state["continuations"][child]["resume_from"]==old
    assert preceding_assignment(state,dict(agent="analyst",resume_from=child))["status"]=="blocked"
    try:
        preceding_assignment(state,dict(agent="analyst",resume_from=old))
    except ToolError:
        pass
    else:
        raise AssertionError("used parent should not be resumable")
    seen,total=ledger()
    meter=rows(D/"meter.jsonl")
    assert [v["stage"] for v in meter]==["reserved","usage","action"]*2+["reserved","usage","stop"]
    assert meter[-1]["reason"]=="child_identity" and result["result"]=="child_identity"
    for i in range(3):
        sent,rec,action=meter[3*i:3*i+3]
        assert sent["n"]==rec["n"]==i+4 and sent["digest"] not in seen
        assert sent["prior_nano"]==total and sent["pre_nano"]==run.quote(sent["bytes"],9000)
        assert sent["model"]==run.MODEL
        run.allow(total,len(seen),sent["pre_nano"])
        seen.add(sent["digest"])
        u=rec["usage"]
        _,amt=run.account(dict(prompt_tokens=u["input"],completion_tokens=u["output"],total_tokens=u["total"],
                               completion_tokens_details=dict(reasoning_tokens=u["reasoning"])))
        assert amt==rec["estimate_nano"]
        total+=amt
        assert total==rec["total_nano"]
    assert total==30982700 and len(seen)==6
    store=offline.Reader(run.DB)
    assert TaskBudget(store).inspect(state)==state["budget"]
    assert run.revisions()=={"project":1,"design_brief":1}
    rev,b,source=binding(store)
    assert b==offline.Reader(B/"project.sqlite3").read(["design_brief"])["design_brief"][1]
    codec=offline.PackedCheckpoints(offline.JsonPlusSerializer())
    with store.connection() as db:
        snaps=[codec.loads_typed((x,y))["channel_values"] for x,y in db.execute(
            "select type,checkpoint from checkpoints where thread_id=? and checkpoint_ns like "
            "'specialist_analyst:%' order by checkpoint_id",(state["task_id"],))]
    snapshots=[s for s in snaps if s.get("task_id")==child]
    s=next(q for q in snapshots if q.get("status")=="running" and q["steps"]==0)
    assert s["work_id"]==state["work_id"] and s["handoff_context"]["resume_from"]==old
    assert snapshots[-1]["status"]=="blocked" and "320" in snapshots[-1]["result"] and "36" in snapshots[-1]["result"]
    assert s["completion_type"]=="requirements" and s["completion_scope"]["operation"]=="program"
    assert not s.get("delegation_read_only")
    m=run.Paid("deepseek-v4.1-flash-1214/bd3","offline-no-key",base_url=run.ENDPOINT,custom_config=True)
    with patch.object(brief_design,"status",status):
        rt=brief_design.runtime(m,store,mediplan.load_prompt,structure11=True,contacts11b="rank",
                                agent_step_budgets=mediplan.ROLE_STEP_BUDGETS)
    with patch.object(runtime.TaskBudget,"inspect",return_value=dict(limit=68,used=7,remaining=61)):
        raw=capture(rt,s)
    strict(m,raw)
    assert sha256(raw).hexdigest()==meter[3]["digest"]
    assert b["proposed"]["source"] not in raw.decode()
    body=json.loads(raw)
    actual=[i["function"]["name"] for i in body["tools"]]
    assert actual==["finish"]
    active=group_design.progress(store,s)
    assert active["ready"] and s["evidence"]
    tools=rt.registry(rt.agents["analyst"],False)
    assert set(rt.scoped_tools(s,tools))=={"finish"}
    # Only vary the ready predicate at the observation point. Never execute or publish.
    with patch.object(group_design,"progress",return_value={"ready":False}):
        alternate=sorted(rt.scoped_tools(s,tools))
    assert alternate==["finish","program_ground_floor"]
    assert state["messages"][-1]["role"]=="tool"
    assert len([m for m in state["messages"] if m["role"]=="assistant"])==2
    assert not any(e["kind"]=="tool_started" for e in rows(D/"events.jsonl")[-2:])
    # Compare both real checkpoint heads. No constructed model reply or live execution.
    from .resume13 import require_current_child, rejected
    for db,valid,spent_id in [(B/"project.sqlite3",old,child),(run.DB,child,old)]:
        require_current_child(db,state["task_id"],state["work_id"],valid)
        assert rejected(lambda:require_current_child(db,state["task_id"],state["work_id"],spent_id))=="child_identity"
        assert rejected(lambda:require_current_child(db,state["task_id"],"incorrect",valid))=="wrong_parent"
        assert rejected(lambda:require_current_child(db,"incorrect",state["work_id"],valid))=="missing_parent"
        assert rejected(lambda:require_current_child(db,state["task_id"],state["work_id"],None))=="child_identity"
    return dict(current_child_check="both snapshots pass",task_and_work_match=True,resumed_child=True,current_child_differs=True,
                current_child_status="blocked",old_no_longer_resumable=True,delivery=False,
                r1_unchanged=True,verified_request=5,projection_verified=True,ready=active["ready"],
                actual_tools=actual,ready_false_offline=alternate,paid=6,steps=9,total_nano=total,
                last_response_action_persisted=False,clinical_capacity_revised=False)


if __name__=="__main__":
    sys.addaudithook(offline.deny)
    result=audit()
    with (A/"current-child.json").open("x",encoding="utf8") as f:
        json.dump(result,f,indent=2)
    print(result)
