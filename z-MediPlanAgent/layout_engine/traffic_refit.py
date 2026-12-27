"""Metric feedback for commissioned passage networks. No room order or fixed grid."""
from math import ceil
from .openings import axis
from .floor_check import envelope


def active(p,g):
    return bool(g.get("explicit_passages") and p.get("traffic_design"))


def post_exposure(boxes, widths, choices):
    """Two wall faces can each lose only their actual post projection.

    This is clearance at risk among support options, not a claim that a
    particular support is mandatory. Use it only after a failed post trial.
    """
    from .boundaries import INTERIOR
    pts={pt for _,opts,_ in choices.values() for pt in opts}
    result={}
    for k,minimum in widths.items():
        r=boxes[k]
        j=int(r[2]-r[0]>=r[3]-r[1])
        i=1-j
        sides=set()
        for pt in pts:
            if pt[i]+.18<=r[i]+INTERIOR or pt[i]-.18>=r[i+2]-INTERIOR:
                continue
            sides.update(wall for wall in (j,j+2) if abs(pt[j]-r[wall])<1e-6)
        needed=minimum+len(sides)*(.18-INTERIOR)
        if sides and needed>r[j+2]-r[j]-2*INTERIOR+1e-6:
            result[k]=round(needed,4)
    return result


def feedback(row):
    margins={}
    for attempt in row.get("grids",()):
        for k,w in attempt.get("strip_risk",{}).items():
            margins[k]=max(w,margins.get(k,0))
    return margins


def objective(m, k, spec, slack, traffic):
    """Net areas in dm², identical to the occupied-cell objective."""
    if traffic:
        return slack
    if "programme_target" in spec:
        deviation=m.new_int_var(0,ceil(100*spec["cap"]),"target/"+k)
        target=round(100*spec["programme_target"])-ceil(100*spec["area"]-1e-7)
        m.add_abs_equality(deviation,slack-target)
        return deviation
    return 0


def grid(m, fixed, bounds, nodes, radius, pitch, costs, *, parcel=None):
    """Jointly move reference axes and walls. A bay may split or disappear.

    Only the existing structural spacing range applies to active bays. Reference
    intersections are proposals for post_grid, which verifies real supports and cuts.
    """
    axes=[]
    for j in (0,1):
        faces=[(fixed[k][i] if fixed else None,bounds[k][i]) for k in nodes for i in (j,j+2)]
        if parcel is None:
            low=min(x for x,_ in faces)-radius
            high=max(x for x,_ in faces)+radius
            reference=axis([x/10 for x,_ in faces],pitch)
        else:
            # No pre-existing wall or grid on a fresh commission.
            low,high=parcel[j::2]
            reference=[]
        start=m.new_int_var(low,high,"extent")
        stop=m.new_int_var(low,high,"extent")
        m.add_min_equality(start,[v for _,v in faces])
        m.add_max_equality(stop,[v for _,v in faces])
        ticks=[start]
        # Trailing repeated end ticks have no columns and are removed at readback.
        for i in range(1,(high-low)//42+1):
            last=ticks[-1]
            v=m.new_int_var(low,high,"reference")
            m.add(v<=stop)
            on=m.new_bool_var("bay")
            m.add(last==stop).only_enforce_if(on.Not())
            m.add(v==stop).only_enforce_if(on.Not())
            m.add(v-last>=42).only_enforce_if(on)
            m.add(v-last<=round(10*(pitch+.6))).only_enforce_if(on)
            if i<len(reference)-1:
                guide=round(reference[i]*10)
                m.add_hint(v,guide)
                # The former wall is a soft reference, never a fixed coordinate.
                alignment=min(faces,key=lambda face:abs(face[0]-guide))[1]
                drift=m.new_int_var(0,high-low,"wall drift")
                m.add(drift>=v-alignment).only_enforce_if(on)
                m.add(drift>=alignment-v).only_enforce_if(on)
                costs.append(drift)
            ticks.append(v)
        m.add(ticks[-1]==stop)
        axes.append(ticks)
    return axes


def observed(row, p, g, sizes):
    plan=row["plan"]
    env=row.get("enclosure") or envelope(plan)
    traffic=fit=0
    for k,(x,y,u,v) in plan["boxes"].items():
        area=(u-x-.2)*(v-y-.2)
        if g["nodes"][k]["kind"]=="traffic":
            traffic+=area
        elif "programme_target" in sizes[k]:
            fit+=abs(area-sizes[k]["programme_target"])
    gross=env["shell_m2"]
    a,b=p["gross"]
    return dict(traffic=round(traffic,4),fit=round(fit,4),gross=gross,excess=max(0,a-gross,gross-b),
                unassigned=env["unassigned_m2"],holes=env["axis_holes"],cavities=len(env["wall_cavities_m2"]))


def improve(old,new):
    """Intermediate measurements only. A delivery still needs the full review."""
    # A thin slit already closed by wall thickness can become an axis hole
    # while contracting. Compare both views of that void without double counting.
    def defects(row):
        return row["excess"],row["unassigned"],max(row["holes"],row["cavities"])
    before,after=defects(old),defects(new)
    if any(b>a for a,b in zip(before,after)):
        return False
    return (after!=before or
            new["traffic"]+new["fit"]<old["traffic"]+old["fit"])
