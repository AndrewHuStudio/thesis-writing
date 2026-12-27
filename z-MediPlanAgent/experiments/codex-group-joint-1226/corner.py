"""Spend the second conditional share on a distinct, post-tested trunk approach."""
from joint import candidate, measure, site_guard, subgraph
from entrance import offer
from layout_engine.coordination_graph import coordinate
from layout_engine.regional_portfolio import receiving_face


def alternatives(p,g,sizes,region,h,seed,budget, *, return_side=False, clearance="bay"):
    if clearance=="recess":
        first = candidate(p,g,sizes,region,h,2,seed,.60*budget)
        return [first,candidate(p,g,sizes,region,h,1,seed,budget-first["deterministic"]-.008)]
    # Do not regenerate the same clinical branches to vary an external landing.
    primary = candidate(p,g,sizes,region,h,1,seed,.60*budget)
    remaining = budget - primary["deterministic"] - .008
    if remaining <= 0:
        return [primary]
    if not primary["result"]["accepted"]:
        return [primary, candidate(p,g,sizes,region,h,0,seed,remaining)]
    members = region["members"]
    trunk = set(region["receivers"])
    keys = trunk | set(members)
    actual = subgraph(g,keys)
    specs = {k:sizes[k] for k in keys}
    key = region["id"]
    data = offer(key,members,actual,primary["cp"]["boxes"])
    patient, = [e["id"] for e in actual["relations"]
                if {e["a"],e["b"]}=={h["patient"],h["wait"]} and e["type"]=="open"]
    assert data["ports"][patient]=="W"
    data["ports"][patient] = "S"
    if return_side:
        staff, = set(data["ports"])-{patient}
        assert data["ports"][staff]=="W"
        data["ports"][staff] = "E"
    pitch = region["reference_pitch"]
    working = actual | dict(nodes={k:v | dict(group=key) if k in members else v
                                   for k,v in actual["nodes"].items()})
    def guard(m,r):
        site_guard(m,{k:r[k] for k in sorted(trunk)},actual,specs,pitch)
        # Prefer continued wall lines on the two new host sides.
        m.add(r[h["staff"]][3] <= r[key][3])
        if return_side and clearance!="boxed":
            # The lobby cannot fit inside the department's projection with
            # its full net minimum. Allow its outer end to extend freely.
            waiting = data["result"]["plan"]["boxes"][h["wait"]]
            m.add(r[h["patient"]][2] == r[key][0]+round(10*waiting[2]))
            if clearance=="bay" and specs[h["patient"]]["area"] > pitch*waiting[2]:
                # Break the long/short symmetry only on oversized receivers.
                patient_box = r[h["patient"]]
                m.add(patient_box[3]-patient_box[1] == round(10*pitch))
                work = data["result"]["plan"]["boxes"][h["work"]]
                m.add(r[h["staff"]][1] == r[key][1]+round(10*work[1]))
        else:
            m.add(r[h["patient"]][0] == r[key][0])
            m.add(r[h["patient"]][2] <= r[key][2])
    pos = coordinate(p,working,specs,{key:[data]},exact=True,compact_occupancy=True,
                     pose_domains={key:[0]},constrain=guard,report_time=True,
                     budget=.30*remaining,seed=seed)
    detail = measure(p,actual,specs,pos,pitch,seed,max(0,remaining-pos["deterministic"]))
    if detail["accepted"]:
        assert receiving_face(pos["boxes"][h["wait"]],pos["boxes"][h["patient"]]) == "S"
    q = dict(mode="return" if return_side else "corner",cp=pos,result=detail,budget=remaining,
             deterministic=pos["deterministic"]+detail["grid"].get("deterministic",0))
    return [primary,q]
