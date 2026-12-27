"""Compile design-before role reachability into the existing geometric graph IR.
Neither room coordinates nor any historical geometry are inputs.
"""
from collections import defaultdict
import math
from .traffic_intent import decode_graph
from .group_brief import current
from layout_engine.floor_concept import owner,compile_mass
from layout_engine.validation import fingerprint


def _waiting_scopes(members, waits, routes):
    """Resolve the patient side before grouping rooms or adding staff doors."""
    if len(waits) == 1:
        # Preserve the existing service with a single waiting room.
        wait, = waits
        return [(wait, [k for k in members if k != wait])]

    # bind_routes already validated service, room kinds and unique assignments.
    # Neither a suggestion nor schedule order can assign an ambiguous destination.
    served = defaultdict(list)
    for row in routes:
        if row["level"] == "must" and row["waiting"] in waits:
            served[row["waiting"]].extend(row["clinics"])
    assigned = set(served)
    for clinics in served.values():
        assigned.update(clinics)
    remaining = [k for k in members if k not in assigned]
    scopes = list(served.items())
    if remaining:
        scopes.append((None, remaining))
    return scopes


def _frontage_clusters(rooms, members):
    # Apply the existing frontage budget within each service scope only.
    max_frontage = 2 * 7.8
    current = []
    used = 0
    for k in members:
        demand = rooms[k]["short"] + .5
        if current and used + demand > max_frontage:
            yield current
            current = []
            used = 0
        current.append(k)
        used += demand
    if current:
        yield current


def _legacy_connections(c,g0,rooms,primary):
    """Replay the pre-passages organization/1 payload only."""
    doctor_count=sum(r["kind"]=="consultation"for r in rooms.values())
    # Same design-time planning basis as the previous prototype, not patient-flow measurements.
    lobby=max(18,min(260,18+3.4*doctor_count))
    hubs=[];links=[];pods=[];internal=[]
    carrying=defaultdict(int)
    for group,centre in g0["groups"].items():carrying[centre]+=len(c["groups"][group])
    def hub(key,group,lo,hi,short):
        hubs.append(dict(id=key,group=group,name=key,minimum=lo,maximum=hi,short=short))
    def link(a,b,mode,basis):
        links.append(dict(id=f"L{len(links)+1}",a=a,targets=b,mode=mode,basis=basis))
    back={}
    for key,n in g0["nodes"].items():
        role=n["role"]
        if role=="patient":
            lo=lobby if key==primary else max(20,carrying[key]*.9)
            hub(key,"public",lo,max(lo*1.65,lo+40),3.2)
        else:
            back.setdefault(role,key);hub(key,"back",15,150,2.4)
    for a,b in g0["public_links"]:link(a,b,"open","Topology public organization")
    staff=back["staff"]
    link(staff,primary,"work","Staff access to shared public circulation")
    for role,k in back.items():
        if role!="staff":link(staff,k,"work","Controlled staff connection")
    access={}
    for index,(group,keys)in enumerate(c["groups"].items()):
        roles=defaultdict(list)
        for k in keys:
            r=rooms[k]
            allowed=c["destination_obligations"][k]
            # Window is not a patient door.
            role=("public"if "patient"in allowed["roles"]or allowed["patient_service_window"]else
                  "waste"if "waste"in allowed["roles"]else
                  "logistics"if "logistics"in allowed["roles"]else "staff")
            roles[role].append(k)
        for role,members in roles.items():
            pod=f"pod{index}_{role}"
            if role=="public":
                centre=g0["groups"][group]
                waits = {k for k in members if rooms[k]["kind"] == "hall"}
                scopes = _waiting_scopes(members, waits, g0.get("clinical_routes", ()))
                clusters = []
                for wait, destinations in scopes:
                    if wait:
                        wait_id = f"{pod}_wait" if len(waits) == 1 else f"{pod}_wait_{wait}"
                        pods.append(dict(id=wait_id, rooms=wait, waiting=wait, through=wait, distribution=""))
                        link(centre, wait, "open", "Independently positioned waiting space")
                        access[wait] = centre
                    clusters.extend((wait or centre, part) for part in _frontage_clusters(rooms, destinations))
                for j,(via,subset) in enumerate(clusters):
                    pid=f"{pod}_{j}"
                    subset_wait=[k for k in subset if k in waits]
                    pods.append(dict(id=pid,rooms=" ".join(subset),waiting=" ".join(subset_wait),through="",distribution=""))
                    local=via
                    if len(subset)>1:
                        local=f"local{index}_public_{j}"
                        length=sum(rooms[k]["short"]+.5 for k in subset)
                        net=max(12,3.0*length*.55)
                        hub(local,pid,net,max(net*1.8,net+16),3.0)
                        link(via,local,"open","Frontage-budget derived local public distribution")
                    work_via=None
                    if any(c["destination_obligations"][k]["patient_service_window"] for k in subset):
                        work_via=f"local{index}_windowwork_{j}"
                        # A service counter needs a patient-facing window and authorized staff
                        # access. It does not need to touch the building's central staff trunk.
                        hub(work_via,"back",8,36,2.4)
                        link(staff,work_via,"work","Local controlled work distribution for service windows")
                    for k in subset:
                        window=c["destination_obligations"][k]["patient_service_window"]
                        if window:
                            link(local,k,"window","Patient service counter, no patient passage");internal.append(k)
                            link(work_via,k,"work","Controlled access via local work distribution")
                        else:link(local,k,"patient","Destination access from public distribution")
                        access[k]=local
            else:
                pods.append(dict(id=pod,rooms=" ".join(members),waiting="",through="",distribution=""))
                root=back[role];via=root;mode={"staff":"work","logistics":"supply","waste":"disposal"}[role]
                if len(members)>1:
                    via=f"local{index}_{role}";hub(via,pod,max(12,len(members)*2.3),max(36,len(members)*6.5),2.4)
                    link(root,via,mode,"Grouped controlled distribution")
                for k in members:
                    internal.append(k);link(via,k,mode,"Role-specific destination no public admission");access[k]=via
    return lobby,hubs,links,pods,internal,access


def check_connections(problem, organization):
    from .commission_flows import fail
    from core.tools import ToolError
    try:
        compile_floor(problem,organization,connections_only=True)
    except ToolError:
        raise
    except ValueError as exc:
        fail(str(exc))


def compile_floor(problem, organization, *, layout=None, connections_only=False):
    layout=layout or {}
    c=problem["source_contract"];g0=organization
    rooms={}
    for key,r in c["rooms"].items():
        if connections_only:
            rooms[key]=r
            continue
        if not all(x in r for x in ("area","min_area","max_area","mindim")):
            raise ValueError("Planning range missing for "+key)
        rooms[key]=r|dict(area=r["min_area"],cap=r["max_area"],short=r["mindim"],programme_target=r["area"])
    primary=g0["gates"][c["primary"]]["node"]
    explicit="passages" in g0
    if explicit:
        from .commission_flows import physical_graph
        parts=physical_graph(c,g0,layout | dict(_connections_only=connections_only))
    else:
        parts=_legacy_connections(c,g0,rooms,primary)
    lobby,hubs,links,pods,internal,access=parts
    p=problem|dict(rooms=rooms,brief=dict(lobby=lobby),trips=c["journeys"],whole_design=True)
    if not connections_only:
        target=c["target_gross"] or (sum(r["programme_target"] for r in rooms.values())+lobby)/.64
        p["gross"]=[sum(r["area"]for r in rooms.values())+lobby,target*1.15]
    gate_rows=[dict(gate=gate,node=e["node"]) for gate,e in g0["gates"].items()]
    graph,sizes=decode_graph(dict(groups=pods,hubs=hubs,links=links,entrances=gate_rows),p)
    if explicit:
        graph["explicit_passages"]=True
        for edge in graph["relations"]:
            if edge["type"]=="interface" and edge["entrance_role"]=="patient" and not edge.get("staff_arrival"):
                edge["roles"]=["patient"]
        for k,n in g0["nodes"].items():
            graph["nodes"][k]["traffic_role"]=n["role"]
    # The original legacy task's required pair is a shared wall of at least 1.2m
    # (tools/layout10/review.contact_audit), not a direct personnel opening.
    from layout_engine.traffic import validate_graph
    real_contacts=[]
    for j,r in enumerate(c["required"]):
        a,b=r["endpoints"]
        if "minimum_contact_m"not in r:
            # Compatibility for an already-published pre-typing commission/1
            # receipt. Revalidate the original pair preserved by that receipt.
            if r.get("type")!="required_clinical_contact" or not isinstance(r.get("source"),list)or len(r["source"])!=2:
                raise ValueError("No authorized physical contact semantics")
            r=r|dict(type="required_shared_wall",minimum_contact_m=1.2,source_semantics="legacy required pair, original contact_audit")
        real_contacts.append(r)
        graph["relations"].append(dict(id=f"brief/shared_wall/{j}",a=a,b=b,type="wall",level="must",
            width=r["minimum_contact_m"],roles=[],source="brief",basis=r["source_semantics"]))
    from .clinical_routes import apply_routes
    apply_routes(organization, graph, sizes, access, internal)
    validate_graph(graph)
    if explicit:
        from .floor_input import planar_contacts
        from layout_engine.role_access_audit import preflight_errors
        from .commission_flows import fail
        planar_contacts(graph)
        errors=preflight_errors(p,graph)
        if errors:
            fail(" / ".join(errors),*sorted(set(" ".join(errors).split()) & graph["nodes"].keys()))
        if connections_only:
            return
    catchments={}
    for k,e in g0["gates"].items():
        role=e["role"];served={owner(graph,e["node"])}
        if role=="patient":
            scope=set(e.get("groups")or c["groups"])
            served.update(owner(graph,r) for group in scope for r in c["groups"][group]if "patient" in c["destination_obligations"][r]["roles"] or c["destination_obligations"][r]["patient_service_window"] and r not in internal)
            # Counter terminal is an authorized service, not direct-person adjacency:
            # exclude it from physical catchment promises.
        else:
            served.update(owner(graph,r) for r,v in c["destination_obligations"].items()if role in v["roles"] and (not explicit or k in v["anchor_ids"][role]))
        catchments[k]=sorted(served)
    # Physical public catchments exclude counter-only pods; all scoped public rooms remain.
    # staff access can enter every back and public destination through authorized staff links.
    concept=dict(version="building/1",pitch=7.8,outline="compact",axis=0,orientation={},hierarchy={key:0 if key==primary else 1 for key,n in g0["nodes"].items() if n["role"]=="patient"},
                 min_length={},clear_span=[],alternatives=[],catchments=catchments,near=[])
    if explicit:
        from layout_engine.floor_policy import support_span, public_spans
        selected=set(layout.get("single_span",[]))
        if selected-g0["nodes"].keys():
            from .commission_flows import fail
            fail("Unknown single-span traffic spaces",*sorted(selected-g0["nodes"].keys()))
        concept["pitch"]=layout.get("pitch",concept["pitch"])
        concept["clear_span"]=sorted(k for k in selected if g0["nodes"][k]["role"]=="patient")
        controlled={k for k,n in g0["nodes"].items() if n["role"]!="patient"}
        limits={k:support_span(concept["pitch"]) for k in g0["nodes"] if k not in selected}
        limits.update(public_spans(concept | dict(clear_span=sorted(selected & controlled))))
        concept["retained_spans"]=limits
        p["traffic_design"]=dict(nodes=sorted(g0["nodes"]),demands=layout.get("traffic_sizes",[]),
                                 single_span=sorted(selected))
    # Real existing macro compiler validates all declared role catchments, not just JSON shape.
    mass,spans,units=compile_mass(graph,sizes,concept)
    return dict(problem=p,graph=graph,sizes=sizes,concept=concept,internal=sorted(set(internal)),
                pods=pods,access=access,soft=[],variant=0,
                compile_receipt=dict(graph_sha256=fingerprint(graph),room_nodes=len(rooms),all_nodes=len(graph["nodes"]),
                    physical_entrances=len(gate_rows),relations=len(graph["relations"]),mass_nodes=len(mass["nodes"]),
                    catchments=catchments,required_clinical_contacts=real_contacts,
                    role_reachability="validated against current graph; no actual route or geometric proof"))
