"""Use the same four formal roles and publication checks for a detailed commission."""
from dataclasses import replace
from functools import partial
from core.model import ApiyiModel
from core.tools import object_schema,SHORT_TEXT
from tools.group_brief import ALL,BASE,POS,NAME,seq,PROJECT,BRIEF,ORG,STUDY,PROGRAM,ORGANIZE
from tools.group_design import GENERATE,ARTIFACTS
from tools.traffic_design import topology_tools
from tools.commission_contract import compile_project,program,organize,study
from tools.commission_flows import FLOW, PASSAGE, SIZE
from .group_design import roles,STANDARDS,progress
from .layer_design import Runtime
from .scale_design import RestrictedTransport

def status(store,state):
    p=store.read([PROJECT])[PROJECT][1];c=compile_project(p)
    rev,b=store.read([BRIEF])[BRIEF];o,org=store.read([ORG])[ORG];s,st=store.read([STUDY])[STUDY]
    role=state["agent"]
    # Send a compact role-specific inventory, not repeated full source geometry,
    # planning provenance and per-room graph. Current artifacts retain all detail.
    summary=dict(contract_sha256=c["source_contract_sha256"],mode=c["mode"],rooms=len(c["rooms"]),
                 groups={k:len(v)for k,v in c["groups"].items()},entrances=c["entrances"],
                 primary=c["primary"],beds=c["beds"],peak_hour=c["peak_hour"],planning_budget=c["planning_budget"],
                 required=c["required"],journeys_supplied=len(c["journeys"]))
    if role in ("analyst","topology","layout"):
        summary["source"]=c["source"]
        summary["circulation"]=c["circulation"]
        summary["flows"]=(b["problem"]["source_contract"] if b else c).get("flow_requirements",[])
        summary["journeys"]=c["journeys"]
        summary["room_rows"]=[[k,r["name"],r["kind"],r["service"],r.get("area"),
                               c["destination_obligations"][k]["roles"]]for k,r in c["rooms"].items()]
        if b:
            summary["case_access"]=b.get("circulation_evidence")
            summary["analyst_basis"]=b["decision"]
    if b and role=="topology":
        summary["prior"]={k:b["prediction"].get(k)for k in ("model","status","checkpoint_sha256","input_sha256","budget")}
        summary["clinical_rooms"] = [[k, row["service"], row["kind"], row["name"]]
                                     for k, row in c["rooms"].items()
                                     if row["kind"] in {"office","staff_support","consultation","hall"}]
        summary["group_access"]={group:sorted({role for k in ids for role in c["destination_obligations"][k]["roles"]}) for group,ids in c["groups"].items()}
    if org and role in ("topology", "layout") and "clinical_routes" in org["intent"]:
        summary["clinical_routes"] = org["intent"]["clinical_routes"]
    if org and role=="layout":
        summary["organization"]={k:org["intent"].get(k) for k in ("binding","nodes","groups","public_links","passages","gates","prior_model")}
        summary["site"]=c["site"]
    return dict(contract=summary,brief_revision=rev,organization_revision=o,study_revision=s,
                completion_check=progress(store,state),feedback=st["report"]if st else None,
                instructions="Validate exact supplied schedule; no invented beds/peak flows. Allocate all groups and every original anchor by role and ID. A blocked geometric study is not delivered.")

def runtime(model,store,load_prompt,**limits):
    p=store.read([PROJECT])[PROJECT][1];c=compile_project(p)
    if isinstance(model,ApiyiModel):model=RestrictedTransport(model)
    analyst=replace(PROGRAM,run=program,parameters=object_schema(**BASE,project_revision=POS,
                    flow_requirements=seq(FLOW,0,4096),contract_sha256={"const":c["source_contract_sha256"]}),
                    description="Publish exact scheduled rooms and selected prior; dimensions and clinical demand absent remain unknown.")
    consult=topology_tools(store)[0]
    topology=replace(ORGANIZE,run=organize,parameters=object_schema(**BASE,brief_revision=POS,
        nodes=seq(object_schema(id=NAME,role={"enum":["patient","staff","logistics","waste"]}),1,1024),
        passages=seq(PASSAGE,0,8192),
        groups=dict(type="object",additionalProperties=NAME),entrances=dict(type="object",additionalProperties=NAME),
        public_links=seq(seq(NAME,2,2),0,100),review=seq(object_schema(id=NAME,action={"enum":["prefer","reject"]},reason=SHORT_TEXT),0,10)),
        description="Publish role-aware service organization; every entrance ID has its actual compatible node, never relabel or discard a physical anchor.")
    layout=replace(GENERATE,run=study,parameters=object_schema(**BASE,organization_revision=POS,
                   pitch=dict(type="number",minimum=6,maximum=9),traffic_sizes=seq(SIZE,0,1024)),
                   description="Compile and report explicit preflight blockers; no validated floor until every physical constraint is supported.")
    layout.parameters["properties"]["single_span"]=seq(NAME,0,1024) | dict(
        description="Optional traffic node IDs with a justified single structural bay. Explain the choice in decision.")
    from tools.clinical_routes import with_routes
    topology = with_routes(topology)
    grants=dict(lead=[],analyst=[analyst],topology=[consult,topology],layout=[layout])
    active=[replace(a,tools=tuple(t.name for t in grants[a.name]),read_keys=ALL,
                    prompt="group/"+dict(lead="commission_lead",analyst="commission_analyst",topology="commission_topology",layout="commission_layout")[a.name])for a in roles()]
    limits.setdefault("history_bytes",32000)
    return Runtime(model,store,active,(analyst,consult,topology,layout),artifacts=ARTIFACTS,
        load_prompt=load_prompt,completion_standards=STANDARDS,task_context=partial(status,store),**limits)
