"""Real mediplan graph with offline tool decisions, never a model endpoint."""
import os
from contextlib import nullcontext
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.update(LANGSMITH_TRACING="false",LANGCHAIN_TRACING_V2="false",MEDIPLAN_ACCESS_MODEL="none")
from core.model import encode
from core.store import Store
from mediplan import mediplan, graph_config
from commission import HERE, task, save


class Offline:
    def __init__(self, c, topo, decision):
        def delegate(role,op,**kw):
            return "delegate",dict(agent=role,assignment="局部委托复核",task_scope=dict(operation=op,**kw))
        done="finish",dict(status="completed",message="已发布本版专业输入")
        stop="finish",dict(status="blocked",message="保留局部试排，未通过完整临床交付认证")
        f=dict(expected_revision=0,decision="按冻结局部委托")
        self.calls=[delegate("analyst","program"),
                    ("program_ground_floor",dict(**f,project_revision=1,contract_sha256=c["source_contract_sha256"])),
                    done,delegate("topology","organize",brief_revision=1),
                    ("consult_access",dict(brief_revision=1)),
                    ("organize_ground_floor",dict(**f,brief_revision=1,**topo)),
                    done,delegate("layout","compose",organization_revision=1),
                    ("study_ground_floor",dict(expected_revision=0,decision=decision,organization_revision=1)),
                    stop,stop]

    def complete(self,messages,tools,publish):
        name,args=self.calls.pop(0)
        available={t["function"]["name"] for t in tools}
        if name not in available:
            raise ValueError((name,available,str(messages[-1])[:800]))
        return dict(role="assistant",content="",tool_calls=[
            dict(id="call"+str(len(self.calls)),type="function",function=dict(name=name,arguments=encode(args)))])


def registered(label, mode="occupied-cells/1", replacement=None, decision="局部试排，无额外偏好"):
    project,c,topo=task()
    with TemporaryDirectory(dir=HERE) as tmp, patch.dict(os.environ,MEDIPLAN_LAYOUT_SOLVER=mode):
        store=Store(HERE/tmp/"study.sqlite3")
        store.seed({"project":project})
        script=Offline(c,topo,decision)
        graph=mediplan(script,store)
        def call(p,d,ctl):
            intent=store.read(["ground_organization"])["ground_organization"][1]["intent"]
            return replacement(p,d,ctl,intent)
        seam=patch("layout_engine.layer_search.solve",call) if replacement else nullcontext()
        with seam:
            result=graph.invoke(dict(goal="内科与影像局部离线验证，不发布",task_type="ground_delivery"),
                                graph_config("free-"+label))
        evidence=[dict(agent=e["agent"],tool=e["tool"],ok=e["receipt"]["ok"],
                       artifact=e.get("artifact"),error=None if e["receipt"]["ok"] else e["receipt"])
                  for e in result["evidence"]]
        state=store.read(["design_brief","ground_organization","ground_study","floor_layout"])
        study=state["ground_study"][1]
        if not study:
            raise AssertionError((result["status"],evidence,script.calls))
        receipt=dict(status=result["status"],production_solver=not bool(replacement),
                     mode=mode,offline=True,decision=decision,evidence=evidence,
                     revisions={k:v[0] for k,v in state.items()},report=study["report"],
                     binding=study["intent"]["binding"])
        save(label+"/registration.json",receipt)
        assert not state["floor_layout"][0] and result["status"]=="blocked"
        assert all(r["ok"] for r in evidence),evidence
        return study


if __name__=="__main__":
    import sys
    default=len(sys.argv)>1 and sys.argv[1]=="preflight"
    label="preflight" if default else "baseline"
    project,c,topo=task()
    save("frozen.json",dict(project=project,contract=c,organization=topo))
    s=registered(label,mode="" if default else "occupied-cells/1")
    save(label+"/study.json",s)
    print(label,s["report"])
