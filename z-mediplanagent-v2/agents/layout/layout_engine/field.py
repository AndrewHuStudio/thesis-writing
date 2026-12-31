"""Offline two-way study: give Topology potential faces, then replay its actual decisions."""
from collections import defaultdict
from dataclasses import replace
from copy import deepcopy
from services.geometry.inputs import mm, read, require, Unsupported
from services.geometry.fabric import fit_regions
from services.geometry.precheck import check_area, organization_conflict
from services.geometry.regions import Region
from services.geometry.verification import inspect
from services.documents.spatial_program import group_interfaces

from .domains import Choice, perimeter
from .field_mesh import mesh, outdoor, arrivals, fringe
from .field_owners import assign
from .bay_design import close_perimeter, design_mesh
from .frontage import carve
from .dividers import refine
from .study import materialize


def indexed(problem, cells, boxes):
    choices, occupants = {}, {}
    for key, area in cells.items():
        ring = perimeter(area, boxes.__getitem__)
        require(ring, "region_outline")
        region = Region.parse(ring)
        if key in problem.rooms:
            room = problem.rooms[key]
            require(room.minimum <= region.area <= room.maximum, "area_bounds")
            require(region.width >= room.min_side, "min_side")
            for p in area:
                require(p not in occupants,"overlap")
                occupants[p] = key
        choices[key] = Choice(frozenset(area),frozenset(fringe(area)),region)
    contacts = defaultdict(int)
    order = {r:i for i,r in enumerate(problem.rooms)}
    for (x,y), key in occupants.items():
        left,bottom,right,top = boxes[x,y]
        for q,length in (((x+1,y),top-bottom),((x,y+1),right-left)):
            other = occupants.get(q)
            if other is not None and other != key:
                pair = tuple(sorted((key,other),key=order.get))
                contacts[pair] += length
    return choices, [(a,b,n) for (a,b),n in sorted(contacts.items(),key=lambda row:tuple(map(order.get,row[0])))]


def read_bound(site, brief, organization):
    org = deepcopy(organization)
    org["group_interfaces"] = group_interfaces(brief,org)
    return read(site,brief,org), org


def allocate(*, site, brief, organization, connectors, propose, pitches, target_m2, phases=(0,1,2,3),
             wall_span=None, preferred_areas=None, dimensions=None, min_piece=1650,
             outdoor_goal_m2=None, compose_envelope=False, guidance=None):
    """Study a provisional organization. Never change a frozen public topology in place."""
    trials = []
    source, _ = read_bound(site, brief, organization)
    if guidance is not None:
        require(dimensions is not None and guidance.problem.revision == source.revision, "service_revision")
    require(connectors and set(connectors) <= source.rooms.keys()
            and len(connectors)==len(set(connectors)), "connectors")
    require(set(preferred_areas or {}) <= source.rooms.keys(), "preferred_areas")
    require(len({e["room"] for e in source.entries}) == len(source.entries), "distinct_arrival_rooms")
    require(target_m2>0 and pitches and phases, "trial_settings")
    require(outdoor_goal_m2 is None or outdoor_goal_m2>0,"outdoor_goal")
    cap = mm(wall_span) if wall_span is not None else None
    require(cap is None or cap>0, "wall_span")
    if dimensions is not None:
        require(wall_span is None and not preferred_areas, "frame_settings")
        require(set(dimensions)==source.rooms.keys() and all(len(d)==2 and
                all(type(v) is int and v>0 for v in d) for d in dimensions.values()),"dimensions")
    else:
        require(all(len(t)==2 and all(type(v) is int and v>0 for v in t) for t in pitches), "bay_limits")
    area, conflict = check_area(source)
    if conflict:
        return dict(status="infeasible",conflicts=[conflict],trials=trials,candidates=[],measurements=area)
    for pitch in pitches:
        for phase in phases:
            trial = dict(pitch_mm=list(pitch), phase=phase)
            trials.append(trial)
            try:
                frame = None
                unit_pitch=pitch
                if dimensions:
                    boxes,usable,frame,unit=design_mesh(source,pitch,phase,min_piece)
                    frame["open_spaces"] = list(connectors)
                    unit_pitch=(unit,unit)
                else:
                    boxes, usable = mesh(source,pitch,phase)
                indoor, outside, envelope = outdoor(source,boxes,usable,target_m2,unit_pitch,phase,
                                                    default_area=outdoor_goal_m2,
                                                    compose_envelope=compose_envelope)
                trial.update(usable=len(usable),indoor=len(indoor))
                fixed = arrivals(source,boxes,indoor,envelope,phase,dimensions)
                if frame:
                    owners = carve(source,indoor,boxes,fixed,connectors,phase,frame,dimensions,trial, guidance)
                else:
                    owners = assign(source,indoor,boxes,fixed,connectors,phase,preferred_areas or {})
                choices, contacts = indexed(source,{**owners,**outside},boxes)
                if frame:
                    initial={k:choices[k].region for k in source.rooms}
                    updated,shifts=refine(source,initial,frame,dimensions)
                    trial["partition_changes"]=shifts
                    for k,r in updated.items():
                        choices[k]=replace(choices[k],region=r)
                    contacts=[(a,b,sum(j-i for _,_,i,j in updated[a].interfaces(updated[b])))
                              for a,b,_ in contacts]
                trial["contacts"] = len(contacts)
                proposal = propose(deepcopy(brief),deepcopy(organization),tuple(connectors),contacts)
                require(all(proposal.get(k)==v for k,v in organization.items()
                            if k not in ("links","group_interfaces")), "organization_changed")
                require(all(e in proposal["links"] for e in source.links),"lost_link")
                problem, org = read_bound(site,brief,proposal)
                if conflict := organization_conflict(problem,single_box=False):
                    trial["conflict"] = conflict
                    continue
                rooms = {k:choices[k].region for k in problem.rooms}
                if frame:
                    frame=close_perimeter(frame,rooms)
                fittings, issue = fit_regions(problem,rooms,wall_span=cap,frame=frame)
                if issue:
                    trial["issue"] = issue
                    continue
                geometry = materialize(problem,choices,fittings)
                if frame:
                    geometry["frame"]=frame
                if cap:
                    geometry["wall_span"] = wall_span
            except Unsupported as exc:
                trial["unsupported"] = str(exc)
                continue
            except ValueError as exc:
                trial["issue"] = str(exc)
                continue
            try:
                receipt, measurements = inspect(problem,geometry)
            except ValueError as exc:
                trial["issue"] = str(exc)
                return dict(status="unknown", candidates=[], trials=trials, measurements=area,
                            conflicts=[dict(code="verification_failed", check=str(exc))])
            trial["verified"] = True
            candidate = dict(id=receipt["candidate_id"],geometry=geometry,receipt=receipt)
            return dict(status="feasible",candidates=[candidate],topology=org,conflicts=[],
                        trials=trials,measurements=measurements)
    return dict(status="unknown",candidates=[],conflicts=[dict(code="no_verified_placement")],
                trials=trials,measurements=area)
