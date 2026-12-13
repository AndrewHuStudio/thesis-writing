"""Repartition an existing courtyard solution by anchoring two terminal rooms at opposite ends."""
from itertools import product
from shapely import box, union_all
from experiments.layout02hb_court import build, joined


def terminal_bays(p, depth, width, leg, trim, change=False, rail=1250, wing=2980):
    # Lock the other banks to the earlier solution, then release only this chain of interfaces.
    base = build(p, wing, depth, rail, 2740, 4200, 5298, -1, 'side')
    if isinstance(base, str):
        return base
    plan = {k:base[v] for k,v in p.keys.items()}
    l,t,r,b = map(int, p.garden.bounds)
    w,h = p.frame[2:]
    top, right = p.levels[3], p.shafts[2][0]
    high = top + round(p.a['sample']/(right-r))
    bottom = p.levels[-3]
    if bottom <= p.levels[-4]:
        return 'step'
    low = bottom-round(p.a['sample']/(w-r))
    if low < p.levels[-4]:
        return 'end depth'
    plan['sample'] = box(r, top, right, high)
    plan['sample2'] = box(r, low, w, bottom)
    head = p.floor & box(r,high,w,low)
    start = t-trim
    x = r-round((p.a['diagnostic_wait']-head.area)/trim)
    if start-depth < 1220 or x < l or start < high:
        return 'upper rail'
    plan['diagnostic_wait'] = joined(head, box(x,start,r,t))
    left, arrival = map(int, plan['wait'].bounds[:2])
    # Keep the inner side of the court free up to the new WC door.
    stop = b + leg
    plan['toilet'] = box(l,b,l+width,b+round(p.a['toilet']/width))
    link = plan['patient_link'] & box(0,0,r,h)
    plan['patient_link'] = joined(link-plan['diagnostic_wait'],box(left,arrival,l,stop))
    zone = (p.floor & box(left,b,p.edges[-3],h)) - union_all(
        [plan['toilet'],plan['patient_link'],plan['sample2']])
    if zone.area < p.a['wait']:
        return 'waiting area'
    # Cut a straight end, leaving one continuous unassigned bay, not a strip around the seats.
    from experiments.layout02h_banks import slice_at
    cut = slice_at(zone,p.a['wait'],left,p.edges[-3])
    plan['wait'] = (zone & box(0,0,cut,h)).simplify(0)
    if change:
        # Bring the station towards the clinical bank; re-size its neighbour to preserve both areas.
        old = plan['nurse']
        a, top_y, right_x, _ = map(int,plan['clean_store'].bounds)
        nw = right_x-a
        if nw < 3000:
            a = right_x-3000
            nw = 3000
        h1 = round(p.a['nurse']/nw)
        plan['nurse'] = box(a, top_y, right_x, top_y+h1)
        plan['clean_store'] = box(0,0,old.bounds[2],round(p.a['clean_store']/old.bounds[2]))
        plan['work_link'] = joined(plan['work_link'],old-plan['clean_store']) - plan['nurse']
        plan['patient_link'] = plan['patient_link']-plan['nurse']
        plan['treatment'] = plan['treatment']-plan['nurse']
    return p.check(plan)


def variants():
    return product([8750,8850,8950,9050,9150], [3000,3300,3600,3950,4220,4600],
                   [1400,1550,1750], [1250,1370,1499])
