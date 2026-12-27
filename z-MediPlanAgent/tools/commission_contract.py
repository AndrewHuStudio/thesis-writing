"""Detailed and demand-derived schedules, preserving all physical anchor IDs.
This contract is intentionally separate from any particular historic layout geometry.
"""
from collections import defaultdict
from copy import deepcopy
import math
import networkx as nx
from shapely.geometry import Point
from core.tools import ToolError
from layout_engine.site import domain,redline
from layout_engine.validation import fingerprint
from .group_brief import PROJECT,BRIEF,ORG,STUDY,FLOOR,current,make,forecast
from .access_policy import require_ready
from .traffic_design import candidates

from .commission_flows import ROLES, policy, demands, bind_passages, role_of, fail
def error(code,msg):raise ToolError(code,msg)
def normalize_context(context):
    # An ordinary pre-existing project, including brief09 demand, never changes.
    if "schedule" not in context or "project" not in context:return context
    p=deepcopy(context["project"])
    c={k:deepcopy(v) for k,v in context.items() if k!="project"}
    p["commission_contract"]={"version":"commission/1","mode":c.pop("mode","detailed"),**c}
    return {"project":p}
def compile_project(p):
    c=p.get("commission_contract",{})
    if c.get("version")!="commission/1" or c.get("mode") not in {"detailed","demand-derived"}:
        error("commission_contract","Specify detailed or demand-derived schedule with explicit source")
    if not c.get("source"):error("commission_source","Keep task or Analyst derivation source")
    try:land=domain(p);parcel=redline(p)
    except Exception as exc:raise ToolError("site",str(exc)) from exc
    from .access_policy import physical_access
    from tools.layout12.program import dimensions,PROFILES
    rooms={};groups=defaultdict(list);geometry_only={}
    for r in c.get("schedule",[]):
        key=r.get("key");group=r.get("group");name=r.get("name");kind=r.get("kind");count=r.get("count")
        if not all(isinstance(x,str) and x for x in (key,group,name,kind)) or ":" in key or type(count) is not int or not 1<=count<=1024:
            error("schedule","Invalid explicit room row")
        for j in range(1,count+1):
            k=f"{key}:{j:02}"
            if k in rooms:error("schedule","Duplicate room ID "+k)
            row=dict(id=k,name=name+(str(j)if count>1 else ""),kind=kind,service=group,source_row=key,
                     places=r.get("minimum_seats") if r.get("minimum_seats",0)>0 else r.get("places"))
            for field in ("area","min_area","max_area","mindim"):
                if field in r:
                    if not isinstance(r[field],(float,int)) or not math.isfinite(r[field]) or r[field]<=0:
                        error("schedule","Invalid area/scale "+k)
                    row[field]=r[field]
            if not physical_access(r):
                if k in geometry_only:error("schedule","Duplicate geometry-only ID "+k)
                geometry_only[k]=row|dict(physical_access="non_walkable")
                continue
            if k in geometry_only:error("schedule","Duplicate physical ID "+k)
            supplied={x:row[x] for x in ("area","min_area","max_area","mindim") if x in row}
            if kind in PROFILES:
                seat_target=1.7*row["places"] if kind=="hall" and row["places"] else None
                estimate=dimensions(kind, {}, base=max(PROFILES[kind][0],seat_target or 0))
                for field in ("area","min_area","max_area","mindim"):
                    row.setdefault(field,estimate[field])
                row["planning_basis"]=dict(source="design-time metric prototype profiles; no target geometry",
                    supplied=list(supplied),inferred=[x for x in ("area","min_area","max_area","mindim")if x not in supplied],
                    seats=row["places"],area_policy="soft target/adjustable band; technical clearances individually verified",
                    uncertainty="planning estimate, not a statutory minimum or measured real plan")
            if all(x in row for x in ("min_area","area","max_area","mindim")) and not row["min_area"]<=row["area"]<=row["max_area"]:
                error("planning_range","Inconsistent area band "+k)
            if r.get("level"):row["level"]=r["level"]
            if "patient_access" in r:
                if kind!="toilet" or type(r["patient_access"])!=bool:
                    fail("Only distinguish public and staff toilets by commissioned access",k)
                row["patient_access"]=r["patient_access"]
            rooms[k]=row;groups[group].append(k)
    if not 2<=len(rooms)<=1024:error("schedule","Need 2–1024 unique rooms")
    anchors={}
    if p["layout_site"].get("optional_anchors"):
        error("entrance","Optional anchor choices must be explicitly confirmed in the source commission; none are silently dropped")
    for a in p["layout_site"].get("entrance_anchors",[]):
        k=a.get("id");role=a.get("role");point=a.get("point");scope=a.get("groups",[])
        if not k or k in anchors or role not in ROLES or not isinstance(point,list) or len(point)!=2 or not parcel.covers(Point(point)):
            error("entrance","Invalid original anchor "+str(k))
        if not set(scope)<=groups.keys():error("entrance","Unknown assigned service groups "+str(scope))
        if a.get("primary") and role!="patient":error("entrance","Primary anchor must be patient")
        anchors[k]=deepcopy(a)
    primary=[k for k,a in anchors.items() if a.get("primary")]
    if len(primary)!=1:
        error("entrance","Need one designated primary patient anchor")
    circulation=policy(c,anchors)
    shared=circulation.get("shared_staff_gates",[])
    required=[]
    for pair in c.get("required",[]):
        if not isinstance(pair,list) or len(pair)!=2:error("relations","Invalid source relation")
        ids=[]
        for item in pair:
            found=[k for k,r in rooms.items() if k==item or r["name"]==item]
            if len(found)!=1:error("relations","Ambiguous required source endpoint "+str(item))
            ids+=found
        if ids[0]==ids[1]:error("relations","Self relationship")
        required.append(dict(endpoints=ids,type="required_shared_wall",source=pair,minimum_contact_m=1.2,
                             source_semantics="original design schedule required pair; legacy contact_audit requires 1.2m common wall",
                             physical_access="not inferred from shared wall"))
    # Design-derived destination obligations are role reachability, not invented
    # hourly counts, visit sequences, actual measured routes or direct doors.
    clinical_types={"consultation","triage","treatment","examination","hall","imaging","registration","vertical_core"}
    roles={}
    for k,r in rooms.items():
        who=["staff"]
        if r["kind"] in clinical_types or r.get("patient_access"):who.append("patient")
        if r["kind"] in {"sterile_supply","storage","pharmacy"}:who.append("logistics")
        if r["kind"]=="waste_handling":who.append("waste")
        roles[k]=dict(roles=who,source="room use and original entrance-role contract",
                      certainty="design-before conditional access obligation",
                      patient_service_window=(r["kind"]=="pharmacy_counter"),
                      anchor_ids={role:[a for a,b in anchors.items()if (b["role"]==role or role=="staff" and a in shared)
                                        and (not b.get("groups")or r["service"] in b["groups"])] for role in who})
        for role,ids in roles[k]["anchor_ids"].items():
            if not ids:fail("Missing authorized "+role+" access",k)
        # A scoped patient anchor is usable by its groups only; primary remains
        # available when the brief does not prohibit it.
    journeys=[];trip_ids=set()
    for trip in c.get("journeys",[]):
        if not isinstance(trip,dict):error("journey","Use explicit role/gate/stops for each actual or approved design journey")
        ident,gate,who=trip.get("id"),trip.get("gate"),trip.get("role")
        stops=trip.get("stops",[])
        if not ident or ident in trip_ids or gate not in anchors or (anchors[gate]["role"]!=who and not (who=="staff" and gate in shared)):
            error("journey","Invalid id, anchor or role")
        if not isinstance(stops,list) or len(stops)<2 or "@"not in stops or any(k!="@"and k not in rooms for k in stops):
            error("journey","Unknown journey destination or missing original anchor")
        scope=anchors[gate].get("groups",[])
        if scope and any(k!="@" and rooms[k]["service"]not in scope for k in stops):
            error("journey","Journey exceeds dedicated anchor scope")
        trip_ids.add(ident);journeys.append(deepcopy(trip))
    total=sum(r.get("area",0) for r in rooms.values())
    result=dict(version="commission/1",mode=c["mode"],source=deepcopy(c["source"]),source_contract_sha256=fingerprint(c),
                circulation=circulation,
                rooms=rooms,geometry_only=geometry_only,groups=dict(groups),entrances=anchors,primary=primary[0],required=required,
                beds=c.get("beds"),peak_hour=c.get("peak_hour"),target_gross=c.get("target_gross"),
                journeys=journeys,destination_obligations=roles,
                planning_budget=dict(room_net_target=round(total,2),gross_target=c.get("target_gross"),
                                     status="planning estimate, not exact task-book room sizes"),
                site=deepcopy(p["layout_site"]),buildable_area=land.area)
    demands(result,[])
    return result

def program(a,read):
    p=current(read,PROJECT,a["project_revision"])
    contract=compile_project(p)
    demands(contract,a.get("flow_requirements",[]))
    if a["contract_sha256"]!=contract["source_contract_sha256"]:error("binding","Source schedule changed")
    prediction=require_ready(forecast(contract["rooms"],public=False))
    problem=deepcopy(p)|dict(rooms=contract["rooms"],whole_design=True,source_contract=contract)
    from .commission_flows import case_evidence
    evidence=case_evidence() if "flow_requirements" in a else None
    return make({PROJECT:a["project_revision"]},problem=problem,sharing="Preserve supplied service groups",
                waiting={k:r["places"]for k,r in contract["rooms"].items() if r["places"] and r["kind"]=="hall"},
                decision=a["decision"],prediction=prediction,circulation_evidence=evidence)

def organize(a,read):
    b=current(read,BRIEF,a["brief_revision"]);c=b["problem"]["source_contract"]
    nodes={}
    for node in a["nodes"]:
        k=node["id"]
        if k in nodes or k in c["rooms"] or k in c["groups"] or k in c["entrances"]:error("topology","Nonunique public/control node "+k)
        nodes[k]=node
    assignments=a["groups"]
    if set(assignments)!=set(c["groups"]) or any(k not in nodes or nodes[k]["role"]!="patient" for k in assignments.values()):
        error("topology","Assign all groups to actual public nodes")
    entrances=a["entrances"]
    if set(entrances)!=set(c["entrances"]):error("entrance","All entrance IDs must be assigned exactly once, including secondary patient anchors")
    for k,entry in c["entrances"].items():
        n=entrances[k]
        direct=("passages" in a and n in c["rooms"] and entry["role"]!="patient"
                and role_of(c,n)==entry["role"] and k in c["destination_obligations"][n]["anchor_ids"][entry["role"]])
        if not direct and (n not in nodes or nodes[n]["role"]!=entry["role"]):error("entrance","Wrong access role for "+k)
        if "passages" not in a and entry.get("groups") and any(assignments[g]!=n for g in entry["groups"]):
            error("entrance","Dedicated anchor must serve original scoped groups "+k)
    network=nx.Graph();network.add_nodes_from(nodes)
    patient=network.subgraph([k for k,n in nodes.items() if n["role"]=="patient"]).copy()
    for pair in a["public_links"]:
        u,v=pair
        if u==v or u not in patient or v not in patient or patient.has_edge(u,v):error("topology","Invalid public links")
        patient.add_edge(u,v)
    if not nx.is_connected(patient):error("topology","Public centres must form one connected network")
    pool=candidates(b);review=[]
    for item in a["review"]:
        if item["id"] not in pool or any(r["id"]==item["id"] for r in review):error("prior","Review only current P identifiers")
        review.append(item|dict(endpoints=pool[item["id"]][:2]))
    graph=dict(version="organization/1",nodes=nodes,room_nodes=list(c["rooms"]),groups=assignments,
               public_links=a["public_links"],gates={k:dict(node=n,role=c["entrances"][k]["role"],point=c["entrances"][k]["point"],groups=c["entrances"][k].get("groups",[])) for k,n in entrances.items()},
               required=c["required"],destination_obligations=c["destination_obligations"],review=review,prior_model=b["prediction"]["model"],
               prediction_input=b["prediction"]["input_sha256"],
               inference_provenance={k:b["prediction"][k] for k in ("feature_protocol","package_manifest_sha256","checkpoint_sha256","freeze_run_sha256","budget","selection","architecture","node_features","pair_features","path_features","candidate_node_coverage","fold","seed")if k in b["prediction"]},
               contract=c["source_contract_sha256"])
    from .clinical_routes import bind_routes
    bind_routes(graph, a, b)
    bind_passages(graph,a,c)
    if "passages" in graph:
        from .commission_floor import check_connections
        check_connections(b["problem"],graph)
    graph["binding"]=fingerprint(graph)
    return make({**b["sources"],BRIEF:a["brief_revision"]},intent=graph,decision=a["decision"])

def study(a,read):
    o=current(read,ORG,a["organization_revision"]);b=current(read,BRIEF);c=b["problem"]["source_contract"]
    g=o["intent"]
    if g["binding"]!=fingerprint({k:v for k,v in g.items() if k!="binding"}) or g["contract"]!=c["source_contract_sha256"]:
        error("binding","Organization or source changed")
    # Do not invoke a four-anchor legacy solver on a five-anchor clinical contract.
    missing=[k for k,r in c["rooms"].items() if not all(x in r for x in ("area","min_area","max_area","mindim"))]
    blockers=[]
    if missing:blockers.append(dict(code="room_dimensions",count=len(missing),rooms=missing,meaning="Unknown use lacks design-time prototype; room-specific planning range unresolved"))
    if not c["journeys"]:blockers.append(dict(code="clinical_route_validation",meaning="Role reachability derived from scheduled uses; explicit clinical visit sequences remain unverified, no invented flows",derived_destinations=len(c["destination_obligations"])))
    from .commission_floor import compile_floor
    compiled=None
    try:
        compiled=compile_floor(b["problem"],g,layout=a)
    except (ToolError,ValueError) as exc:
        blockers.append(dict(code="role_id_graph_compile",meaning=str(exc),entrances=list(c["entrances"]),
                             affected_entities=list(getattr(exc,"affected_entities",()))))
    blockers.append(dict(code="role_id_geometry_compiler",meaning="Full medical geometry solver and physical audits are not certified for the arbitrary-anchor contract",entrances=list(c["entrances"])))
    # Explicit opt-in runs the real common geometry solver. Even when it returns
    # coordinates, the unverified role/clinical certification blockers remain.
    from os import getenv
    geometry=None
    if compiled and getenv("MEDIPLAN_LAYOUT_SOLVER") in ("occupied-cells/1", "partitioned-cells/1", "site-capacity/1"):
        from layout_engine.layer_search import solve
        ctl=dict(seed=17,local=.12,rounds=2,stretch=1,clearance=3.2,pitch=compiled["concept"]["pitch"],
                 macro=4,solver_mode=getenv("MEDIPLAN_LAYOUT_SOLVER"),commission_id_contract=True,diagnose_contacts=True,
                 conflict_neighborhood=True,core_minimize_budget=.6,skeleton_seed=True,skeleton_share=1.0,**{"global":4})
        try:geometry=solve(compiled["problem"],compiled,ctl)
        except (ValueError,KeyError,RuntimeError) as exc:
            geometry=dict(errors=[type(exc).__name__,str(exc)])
        geometry["control"]=ctl
        geometry["scope"]="physical geometry trial only; no certified complete clinical floor"
    geometry_summary=None
    if geometry is not None:
        search=geometry.get("search",{})
        geometry_summary=dict(errors=geometry["errors"],coarse=search.get("coarse",{}).get("status"),
             iterations=[dict(status=e["position"]["status"],errors=e["errors"],
                 core=e["position"].get("assumption_diagnostic",{}).get("core"),
                 neighborhood=e.get("conflict_neighborhood"))for e in search.get("events",[])])
    return make({**o["sources"],ORG:a["organization_revision"]},intent=g,decision=a["decision"],
                trials=[dict(errors=[x["code"]for x in blockers],control={"mode":"contract-preflight"},blockers=blockers)],
                report=[dict(errors=[x["code"]for x in blockers],blockers=blockers,compiler=compiled["compile_receipt"] if compiled else None,geometry=geometry_summary)],
                compiled=compiled,geometry_trial=geometry,base=read([FLOOR])[FLOOR][0],edit=0)
