"""Local occupied-cell regional portfolios followed by joint movable floor synthesis.
No previous-floor coordinates are consumed. Region candidates are witnessed against
actual member relations and abstract receivers, then global coordinates must be
rechecked in the canonical full model before standard geometric review.
"""
from concurrent.futures import ThreadPoolExecutor
from math import ceil,sqrt
from time import perf_counter
from .coordination_graph import coordinate,rotations
from .orthogonal import FACES
from .floor_concept import owner
from .traffic import OPENINGS
from .partitioned_floor import region_contract


def dm(rect):return [round(10*v) for v in rect]


def receiving_face(a,b):
    a,b=dm(a),dm(b)
    for i in range(4):
        j=1-i%2
        if a[i]==b[(i+2)%4] and min(a[j+2],b[j+2])>max(a[j],b[j]):return FACES[i]
    raise ValueError('witness receiver lacks common boundary')


def _waiting_alignment(region, graph, specs, singles):
    """Keep the receiver mobile. Only original waiting spaces set a grid phase."""
    if "reference_pitch" not in region:
        return None
    halls = [k for k in region["members"] if k in singles.values()
             and graph["nodes"][k].get("kind") == "waiting" and specs[k].get("programme_target")]
    if not halls:
        return None
    from .brief_grid import lines

    root = max(halls, key=lambda k: specs[k]["programme_target"])
    c = dict(pitch=region["reference_pitch"], frontage=dict(main=root))
    units = {singles.get(u, u) for u in region["units"]}

    def align(m, rects):
        drift = lines(m, {k:rects[k] for k in units}, c)
        costs = []
        for k in halls:
            spec = specs[k]
            r = rects[k]
            clear = [r[j+2]-r[j]-2 for j in (0, 1)]
            high = ceil(100 * spec["cap"])
            area = m.new_int_var(0, high, "waiting net")
            m.add_multiplication_equality(area, clear)
            target = round(100 * spec["programme_target"])
            deviation = m.new_int_var(0, max(high,target), "waiting deviation")
            m.add_abs_equality(deviation, area-target)
            # Scale area drift by the short side: equivalent wall movement in dm.
            length = max(1, round(10 * spec["short"]))
            shift = m.new_int_var(0, max(high,target), "waiting shift")
            m.add_division_equality(shift, deviation, length)
            costs.append(shift)
            # Test a seating allowance along both edges without turning that
            # furniture assumption into a hard minimum on the frozen brief.
            links = [e for e in graph["relations"] if k in (e["a"], e["b"])
                     and e["type"] == "open" and e["level"] == "must"]
            branches = {x for e in links for x in (e["a"], e["b"]) if x != k
                        and x in region["members"] and graph["nodes"][x].get("kind") == "traffic"}
            if branches:
                preferred = 12 + ceil(10*max(specs[x]["short"] for x in branches)-1e-7)
                deficit = m.new_int_var(0, preferred, "seated passage shortfall")
                m.add_max_equality(deficit, [0, *(preferred-x for x in clear)])
                costs.append(deficit)
        # lines() returns four times the distance in dm per wall. Use its
        # mean, so adding another branch never multiplies its relative weight.
        m.minimize(4*max(1,len(drift))*sum(costs) + sum(drift))

    return align


def local_portfolio(g,sizes,region,pool,singles,*,budget,seed,receiving=None):
    members=set(region['members']); receivers={e['b'] if e['a'] in members else e['a'] for e in g['relations']
                   if (e['a'] in members)!=(e['b'] in members) and e['level']=='must' and e['type'] in OPENINGS|{'wall'}}
    if any(k.startswith('@') for k in receivers):raise ValueError('gate-bearing regions must stay macro')
    # A relaxed abstract receiver only models port frontage; it is not a room in
    # the final output. Its position/size is re-solved with the true skeleton.
    keys=members|receivers
    working=g|dict(nodes={k:g['nodes'][k]|dict(group='back') if k in receivers or k in singles.values() else g['nodes'][k] for k in keys},
                   relations=[e for e in g['relations'] if e['a'] in keys and e['b'] in keys and (e['a'] in members or e['b'] in members)])
    if receiving:
        # Conditional on current same-run regional receiver sides. Re-embed all
        # original member units; the source medical graph is never changed.
        relations=[]
        for e in working['relations']:
            if e['id'] in receiving and (e['a'] in members)!=(e['b'] in members) and e['type'] in OPENINGS:
                side=receiving[e['id']];side=side if e['a']in members else (side+2)%4
                relations.append(e|dict(face=FACES[side]))
            else:relations.append(e)
        working=working|dict(relations=relations)
    specs={k:sizes[k] for k in keys};specs.update({k:dict(area=max(8,sizes[k]['short']**2),cap=sizes[k]['cap'],short=sizes[k]['short'],aspect=max(2.35,sizes[k].get('aspect',2.35))) for k in receivers})
    for k in receivers:specs[k]['cap']=max(specs[k]['area']+2,specs[k]['cap'])
    extent=ceil(2.3*sqrt(sum(x['cap'] for x in specs.values()))+8)
    poly=dict(exterior=[[0,0],[extent,0],[extent,extent],[0,extent]])
    p=dict(layout_site=dict(units='m',boundary=dict(polygon=poly),buildable_areas=[dict(polygon=poly)]))
    offers={k:v for k,v in pool.items() if k in region['units']}
    align = _waiting_alignment(region,working,specs,singles)
    # A square, unanchored regional problem has eight equivalent orientations.
    # Keep every verified shape of one unit, with its own local axes. The macro
    # solver still rotates or reflects the entire offer. Never pin an assigned face.
    domains = None
    if (len(offers) > 1 and len(receivers) > 1 and not receiving
            and not any(e.get("face") for e in working["relations"])):
        root = max(offers, key=lambda u: len(offers[u][0]["ports"]))
        count = sum(r["result"]["status"] == "verified" for r in offers[root])
        domains = {root: list(range(0, 8*count, 8))}
    q=coordinate(p,working,specs,offers,exact=True,budget=budget,seed=seed,report_time=True,
                 constrain=align, pose_domains=domains, compact_occupancy=bool(domains))
    if domains:
        q["local_orientation"] = domains
    if 'state' not in q:return dict(region=region['id'],status=q['status'],witness=q,offer=None)
    boxes=q['boxes'];base=[min(boxes[k][j] for k in members)for j in (0,1)]
    placed={k:[round(v-base[j%2],6)for j,v in enumerate(boxes[k])]for k in sorted(members)}
    links=[];faces={}
    for e in working['relations']:
        if e['a']in members and e['b']in members:links.append(e);continue
        if e['type'] not in OPENINGS or e['level']!='must':continue
        a,b=(e['a'],e['b'])if e['a']in members else (e['b'],e['a'])
        links.append(e|dict(a=a,b='@'+b,type='interface'))
        faces[e['id']]=receiving_face(boxes[a],boxes[b])
    return dict(region=region['id'],status=q['status'],witness=q,offer=dict(unit=region['id'],graph=dict(relations=links),ports=faces,
                result=dict(status='verified',plan=dict(boxes=placed))))


def original_state(g,units,pool,singles,boxes):
    result={}
    for k,v in g['nodes'].items():
        if v['group'] in ('public','back') or k in singles.values():result[k]=dm(boxes[k])
    for u,members in units.items():
        if u in singles:continue
        target={k:dm(boxes[k])for k in members};base=[min(v[j]for v in target.values())for j in (0,1)]
        local={k:[v-base[j%2]for j,v in enumerate(r)]for k,r in target.items()}
        index=0;matched=False
        for row in pool[u]:
            if row["result"]["status"] != "verified":
                continue
            for cells,_ in rotations(row):
                if cells==local:
                    result[u]=base+[max(v[j]for v in target.values()) for j in (2,3)]+[index];matched=True;break
                index+=1
            if matched:break
        if not matched:raise ValueError('regional witness cannot reconstruct '+u)
    return result


def solve_portfolios(p,g,sizes,units,pool,singles,ctl,guards,*,seed,budget,skeleton_budget,concept=None):
    start=perf_counter();capacity_mode=ctl.get('solver_mode')=='site-capacity/1';contract=region_contract(g,units,merge_shared_receivers=not capacity_mode);regions=contract['regions']
    independent=[r for r in regions if capacity_mode and len(r['units'])==1]
    combined=[r for r in regions if r not in independent]
    if capacity_mode:
        for region in combined:
            region["reference_pitch"] = ctl["pitch"]
    # Same total deterministic resources: macro share + 40% previous global share
    # for parallel regional witnesses, 50% global for macro joint, 10% final.
    local_budget=(skeleton_budget+.4*budget)/max(1,len(combined))
    with ThreadPoolExecutor(max_workers=4)as ex:
        fs=[ex.submit(local_portfolio,g,sizes,r,pool,singles,budget=local_budget,seed=seed+i)for i,r in enumerate(combined)]
        local=[f.result()for f in fs]
    if capacity_mode:
        from .boundaries import cavities
        from .metric_precision import box
        from shapely import union_all

        for q in local:
            if q["offer"] is None:
                continue
            cells = q["offer"]["result"]["plan"]["boxes"]
            holes = list(cavities(union_all([box(*r) for r in cells.values()])))
            if holes:
                # A local pose cannot certify the use of an enclosed outdoor
                # space. Keep the full original units movable for the global
                # court/entry checks. No wall is filled and no room is lost.
                q.update(offer=None, status="DEFERRED_ENCLOSURE",
                         enclosed_m2=[round(h.area, 4) for h in holes])
    history=dict(version='regional-portfolio/1',contract=contract,local=local,local_budget=local_budget,
                 deterministic_local=sum(q['witness'].get('deterministic',0)for q in local),
                 verified_regions=sum(q['offer'] is not None for q in local),independent_components=[dict(region=r['id'],unit=r['units'][0],mode='continuous'if r['units'][0]in singles else 'existing_verified_portfolio')for r in independent])
    admitted={q['region'] for q in local if q['offer'] is not None}
    history['unresolved_regions']=[r['id'] for r in regions if r['id'] not in admitted]
    # Continue with independently verified original units for unresolved regions;
    # no rooms, clinical relations or geometry obligations are removed.
    mapping={k:r['id']for r in regions if r['id'] in admitted for k in r['members']}
    macro_graph=g|dict(nodes={k:v|dict(group=mapping[k]) if k in mapping else (v|dict(group='back')if k in singles.values()else v)for k,v in g['nodes'].items()})
    macro_pool={k:v for k,v in pool.items() if k in contract['skeleton'] or any(k in r['units'] for r in regions if r['id'] not in admitted)}
    macro_pool.update({q['region']:[q['offer']]for q in local if q['offer'] is not None})
    # Any final accepted result must be witnessed by original unit model.
    from .port_compatibility import compatibility,connected_witness
    compat=compatibility(p,macro_graph,sizes,macro_pool)
    history['port_compatibility']=compat
    if compat['zero_edges'] or compat['empty_domains']:
        return dict(status='REGIONAL_PORT_INCOMPATIBLE',partition=history,seconds=perf_counter()-start)
    # Existing macro half-budget is divided into a connected witnessed subset and
    # the original fully movable macro. No extra budget and no fixed positions.
    if ctl.get('solver_mode')=='site-capacity/1':
        from .capacity_refinement import _refine
        # Reallocate only *unused* regional aggregation time. Independent components
        # retain all true local alternatives and may interlock at the actual shared receiving edge.
        local_used=history['deterministic_local'];available=.5*budget+max(0,skeleton_budget+.4*budget-local_used)
        # Apply constraints while the public axes and entrances can still move.
        # A folded region hides original IDs needed by the full-floor guard.
        # In that case the reconstructed original graph remains authoritative.
        macro=_refine(p,macro_graph,sizes,macro_pool,compat,ctl['pitch'],budget=available,
                      seed=seed,guards=None if admitted else guards,concept=concept)
    else:
        witness=connected_witness(p,macro_graph,sizes,macro_pool,compat,budget=.2*budget,seed=seed)
        history['connected_witness']=witness
        left=max(.01,.5*budget-sum(e['deterministic'] for e in witness['events']))
        macro=coordinate(p,macro_graph,sizes,macro_pool,exact=True,budget=left,seed=seed,report_time=True,
                         compact_occupancy=True,diagnose_contacts=True,hint=witness.get('state'),
                         pose_domains=compat['domains'],pose_pairs=compat['pairs'])
    history['joint_macro']=macro
    if 'state' not in macro:return dict(status='REGIONAL_MACRO_'+macro['status'],partition=history,seconds=perf_counter()-start)
    reconstructed=original_state(g,units,pool,singles,macro['boxes'])
    working=g|dict(nodes={k:v|dict(group='back')if k in singles.values()else v for k,v in g['nodes'].items()})
    remaining = .1 * budget
    retain, hint = reconstructed, None
    if capacity_mode:
        from .receiver_projection import prefreeze

        check = prefreeze(working, sizes, macro, ctl['pitch'], seed, remaining / 4)
        history['prefreeze'] = check
        remaining -= check.get('deterministic', 0)
        if not check['keep']:
            # A failed reference grid invalidates freezing, not the whole floor.
            retain, hint = None, reconstructed
    if remaining <= 0:
        return dict(status='REGIONAL_CHECK_BUDGET',partition=history,seconds=perf_counter()-start)
    final = coordinate(p, working, sizes, pool, exact=True, budget=remaining, seed=seed,
                       retain=retain, hint=hint, constrain=guards, report_time=True,
                       gate_anchor_tolerance=ctl['pitch'] if capacity_mode else None)
    history['full_check']=final
    return final|dict(partition=history,seconds=perf_counter()-start)
