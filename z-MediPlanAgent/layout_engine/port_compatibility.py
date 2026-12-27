"""Necessary port compatibility and bounded connected-subgraph geometric witnesses."""
from math import ceil,floor
from .coordination_graph import coordinate,rotations
from .orthogonal import FACES
from .traffic import OPENINGS
from .floor_concept import owner
from .site import approach_face


def _frontage_gaps(fronts, boxes, sizes):
    """At most two end receivers can project beyond a shared local face."""
    for (local, side), entries in fronts.items():
        if len(entries) < 2:
            continue
        axis = 1 - side % 2
        box = boxes[local]
        available = round(10 * box[axis+2]) - round(10 * box[axis])
        required = 0
        extras = []
        for receiver, (span, _) in entries.items():
            required += span
            short = ceil(10 * sizes[receiver]["short"] - 1e-7) + 2
            extras.append(max(0, short - span))
        required += sum(sorted(extras)[:-2])
        if required > available:
            yield dict(local=local, face=FACES[side], receivers=list(entries),
                       ports=[key for _, key in entries.values()], required_dm=required,
                       available_dm=available, gap_dm=required-available)


def receiver_conflicts(g, offer, sizes):
    """Necessary geometry only. Check the shared length and required contacts.

    A port on a west face makes that receiver end at the face's x coordinate.
    An east port makes its receiver begin there. A positive gap between them
    survives every rigid rotation and reflection of this offer. Test actual
    endpoints, never whole departments. Windows also need a wall, not passage.
    """
    from itertools import combinations

    if len(offer["ports"]) < 2:
        return []
    boxes = offer["result"]["plan"]["boxes"]
    ports, contacts, conflicts, fronts = [], {}, [], {}
    for edge in g["relations"]:
        if edge["level"] != "must" or edge["type"] not in OPENINGS | {"wall"}:
            continue
        a, b = edge["a"], edge["b"]
        if edge["type"] == "interface":
            continue
        if a not in boxes and b not in boxes:
            contacts[frozenset((a, b))] = edge["id"]
        if edge["id"] in offer["ports"] and (a in boxes) != (b in boxes):
            local, receiver = (a, b) if a in boxes else (b, a)
            side = FACES.index(offer["ports"][edge["id"]])
            ports.append((edge["id"], receiver, side, round(10 * boxes[local][side])))
            if edge["type"] in {"open", "door", "window"}:
                # Same overlap as orthogonal.contact. Multiple cuts into one
                # receiver need only one footprint in this necessary bound.
                width = ceil(10 * edge.get("width", 1.8 if edge["type"] == "open" else 1.1))
                span = 2 * (ceil(width / 2) + 3)
                group = fronts.setdefault((local, side), {})
                if receiver not in group or group[receiver][0] < span:
                    group[receiver] = span, edge["id"]
    conflicts.extend(_frontage_gaps(fronts, boxes, sizes))
    for (left, a, side, x), (right, b, opposite, y) in combinations(ports, 2):
        if (side + 2) % 4 != opposite:
            continue
        link = contacts.get(frozenset((a, b)))
        gap = y - x if side < 2 else x - y
        if gap > 0 and (link or a == b):
            conflicts.append(dict(ports=[left, right], receivers=[a, b], contact=link,
                                  gap_dm=gap, axis=side % 2, planes_dm=[x, y]))
    return conflicts


def compatibility(p,g,sizes,pool):
    poses={u:[(cells,faces)for row in offers if row['result']['status']=='verified'for cells,faces in rotations(row)] for u,offers in pool.items()}
    domains={u:set(range(len(rows)))for u,rows in poses.items()}
    rows=[];pairs=[]
    for e in g['relations']:
        if e['level']!='must' or e['type'] not in OPENINGS|{'wall'}:continue
        a,b=e['a'],e['b'];u,v=owner(g,a),owner(g,b)
        if u==v:continue
        width=ceil(10*e.get('width',1.8 if e['type']=='open' else 1.1))
        margin=0 if e['type']=='wall'else (ceil(width/2)+3)
        required=width if e['type']=='wall'else margin*2
        if e['type']=='interface':
            face=approach_face(p,b[1:]); others=[(face+2)%4]
            # Gate CP width also includes exterior approach margin; use only the
            # weaker common physical lower bound so this cannot reject a valid gate.
        else:face=None;others=list(range(4))
        def supports(k,group,orientation):
            if group not in poses:
                if k.startswith('@'):return [(None,orientation,None)]
                sp=sizes[k];max_dim=floor(10*sp['cap']/sp['short']+2+1e-7)
                return [(None,orientation,None)] if max_dim>=required else []
            j=1-orientation%2;result=[]
            for i,(cells,faces) in enumerate(poses[group]):
                r=cells[k]
                if e['id']in faces and faces[e['id']]!=orientation:continue
                if r[j+2]-r[j]<required:continue
                result.append((i,orientation,[r[j],r[j+2],r[orientation]]))
            return result
        possible=[]; intervals=[]
        permitted=[face] if face is not None else [FACES.index(x) for x in (e.get('face') or FACES)]
        for side in permitted:
            left=supports(a,u,side);right=supports(b,v,(side+2)%4)
            for i,_,x in left:
                for j,_,y in right:
                    possible.append((i,j))
                    if x and y:
                        # For b translated relative to a, exact normal offset and
                        # a tangent interval with enough common clear frontage.
                        lo=x[0]+required-y[1];hi=x[1]-required-y[0]
                        intervals.append(dict(a_pose=i,b_pose=j,side=FACES[side],normal=x[2]-y[2],tangent=[lo,hi]))
        unique=set(possible)
        if u in domains:domains[u]&={i for i,j in unique}
        if v in domains:domains[v]&={j for i,j in unique}
        if u in domains and v in domains and u!=v:
            pairs.append((u,v,sorted(unique)))
        rows.append(dict(id=e['id'],a=a,b=b,owners=[u,v],kind=e['type'],required_dm=required,compatible_pose_pairs=len(unique),
                         alternatives_by_direction=len(possible),intervals=intervals))
    # Arc consistency on finite rigid pose pairs; necessary only. A continuous
    # receiver is not assigned a fictional width/position and stays unconstrained.
    changed=True
    while changed:
        changed=False
        for u,v,allowed in pairs:
            valid=[(i,j)for i,j in allowed if i in domains[u] and j in domains[v]]
            for k,index in ((u,0),(v,1)):
                kept={x[index]for x in valid};new=domains[k]&kept
                if new!=domains[k]:domains[k]=new;changed=True
    return dict(edges=rows,domains={k:sorted(v)for k,v in domains.items()},pairs=pairs,
                zero_edges=[r['id']for r in rows if not r['compatible_pose_pairs']],empty_domains=sorted(k for k,v in domains.items()if not v),
                total_pose_options=sum(map(len,poses.values())),remaining_pose_options=sum(map(len,domains.values())),
                semantics='necessary direction and actual tangent width; not global position/path feasibility')


def connected_witness(p,g,sizes,pool,compat,*,budget,seed,initial_share=.35):
    """Largest actually admitted connected subgraph in deterministic budget.
    The subset is used only for hints; full graph admission retains every edge.
    """
    import networkx as nx
    from .site import anchors
    if budget<=0:return dict(status='NO_BUDGET',events=[])
    net=nx.Graph();net.add_nodes_from(owner(g,k)for k in g['nodes'])
    for e in compat['edges']:
        u,v=e['owners']
        if not v.startswith('@'):net.add_edge(u,v)
    backbone={k for k,v in g['nodes'].items()if v['group'] in ('public','back')}
    backbone|={owner(g,e['a'])for e in g['relations']if e['type']=='interface'}
    events=[];remaining=budget
    def solve(selection,limit,hint=None):
        keys={k for k in g['nodes']if owner(g,k)in selection}
        sg=g|dict(nodes={k:g['nodes'][k]for k in keys},relations=[e for e in g['relations']if e['a']in keys and (e['b']in keys or e['b'].startswith('@'))])
        opts={k:v for k,v in pool.items()if k in selection}
        pd={k:v for k,v in compat['domains'].items()if k in opts}
        pp=[(u,v,rs)for u,v,rs in compat['pairs'] if u in opts and v in opts]
        q=coordinate(p,sg,{k:sizes[k]for k in keys},opts,exact=True,budget=limit,seed=seed,report_time=True,
                     compact_occupancy=True,pose_domains=pd,pose_pairs=pp,hint=hint)
        events.append(dict(units=sorted(selection),nodes=len(keys),status=q['status'],deterministic=q.get('deterministic',limit),witness=q))
        return q
    selected=set(backbone);initial=budget*initial_share;q=solve(selected,initial);remaining-=q.get('deterministic',initial)
    if 'state' not in q:return dict(status=q['status'],events=events,units=sorted(selected),budget=budget)
    best=q;failed=set()
    # Jointly attach connected candidates, largest successful prefix. All prior
    # positions are hints only, not hard placement. Max 3 expansions per turn.
    for _ in range(3):
        candidates=[u for u in net if u not in selected|failed and set(net[u])&selected]
        if not candidates or remaining<=.02:break
        candidates.sort(key=lambda u:(-len(set(net[u])&selected),-len(net[u]),u))
        target=candidates[0];limit=remaining/(3-_)
        trial=solve(selected|{target},limit,best['state']);remaining-=trial.get('deterministic',limit)
        if 'state' in trial:selected.add(target);best=trial
        else:failed.add(target)
    return dict(status='FEASIBLE_SUBGRAPH',units=sorted(selected),nodes=len(best['boxes']),events=events,
                state=best['state'],boxes=best['boxes'],budget=budget,deterministic=sum(e['deterministic']for e in events))
