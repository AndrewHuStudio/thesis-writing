"""H5. Couple a staggered support bay, two clear rails and end-fed sampling."""
from itertools import product
from math import dist

from shapely import box, union_all
from shapely.affinity import affine_transform
from shapely.geometry import shape
from experiments.layout02h_banks import Wing, joined, slice_at
from experiments.layout02e_use import fit_rooms
from tools.layout_embedding import assemble_layout
from tools.layout_generation import straight_segments, place_door
from tools.layout_geometry.routes import inner_portal


def make_wing(inp, m):
    return Wing(inp,shape(m['shell']),shape(m['court']),list(map(shape,m['cores'])),shape(m['floor']))


def build(p, wing, depth, rail, wc, bottom, run, extension, mode):
    """Allocate in integer mm. 'run' is the depth of the two-sided west room."""
    w, h = p.frame[2:]
    a = p.a
    l, t, r, b = map(int,p.garden.bounds)
    shaft, lift, stair, sw = p.shafts
    top = shaft[3]
    start = r - 3*2900
    left = start - wing
    mid = top + run
    face = left - round(a['treatment']/run)
    end = mid + round(a['treatment']/(left-1300))
    clean = lift[3] + round(a['clean_store']/wing)
    arrival = end + 1300
    if mid-clean < 1300 or sw[1]-end < 1205 or face-p.edges[1]<1220:
        return 'treatment_turn'
    plan = dict(clean_store=box(left,lift[3],start,clean),
                treatment=box(face,top,left,mid), treatment2=box(1300,mid,left,end))
    for j, name in enumerate(['exam','exam2','exam3']):
        edge = start+2900*j
        plan[name] = box(edge,depth-round(a['exam']/2900),edge+2900,depth)
    y0 = int(plan['exam'].bounds[1])
    # Narrow the dead end, not the corner. Run the link above the two protected shafts.
    nw = 3550
    nh = round(a['nurse']/nw)
    plan['nurse'] = box(0,0,nw,nh)
    bridge = min(lift[1],y0)
    neck = shaft[1]-rail
    if bridge-rail < p.levels[1] or y0-rail < p.levels[1] or y0>lift[1]:
        return 'work_rail'
    plan['work_link'] = joined(
        box(nw,neck,shaft[0],top),box(face-rail,nh,nw,top),
        box(face-rail,top,face,mid),box(p.edges[1],p.levels[6]-rail,face,mid),box(0,p.levels[6],face,mid),
        box(0,mid,1300,end-550),box(shaft[0],neck,shaft[2],shaft[1]),
        box(shaft[2],neck,lift[0],lift[3]),box(lift[0]-rail,bridge-rail,r-1550,y0))
    hall = 5368
    y = h-round(a['entry']/hall)
    low = y-round(a['registration']/hall)
    edge = max(hall+1210,left)
    if l-edge<1300 or low<sw[3]:
        return 'arrival'
    plan['registration'] = box(0,low,hall,y)
    plan['entry'] = box(0,y,hall,h)
    plan['arrival'] = joined(box(0,end-550,1300,end),box(0,end,left,sw[1]),
                             box(sw[2],sw[1],left,low),box(hall,arrival,edge,h-1850))
    # Split the previously shared 3.959 m section longitudinally. WC opens only to
    # the patient link. The diagnostic hall passes on its other side.
    north = p.levels[3]
    upper = north + round(a['sample']/(stair[0]-r))
    step = p.levels[-4]
    plan['sample'] = box(r,north,stair[0],upper)
    plan['toilet'] = box(r,step,r+wc,step+round(a['toilet']/wc))
    setback = p.edges[-3]
    plan['sample2'] = box(setback-bottom,h-round(a['sample']/bottom),setback,h)
    plan['patient_link'] = joined(box(left,clean,start,t),box(left,t,l,arrival),
        box(start,depth,r,t),box(r,upper,r+1300,step))
    if mode == 'side':
        lower = north + round(a['toilet']/(stair[0]-r))
        plan['toilet'] = box(r,north,stair[0],lower)
        plan['sample'] = box(w-wc,step,w,step+round(a['sample']/wc))
        upper = lower + 1300
        plan['patient_link'] = joined(box(left,clean,start,t),box(left,t,l,arrival),
            box(start,depth,r,t),box(r,lower,p.edges[-2],upper))
    zone = (p.floor - union_all(list(plan.values()))) & joined(
        box(edge,arrival,r,h),box(r,upper,w,h))
    zone = zone - box(setback,p.levels[-2],w,h)
    end_wall = setback-bottom
    # A stepped partition can leave the longer facade to public seating.
    if extension<0:
        notch=int(plan['sample2'].bounds[1])
        tail=box(edge,notch,end_wall,h)
    else:
        tail = box(end_wall-extension,b+2000,end_wall,h)
    cut = slice_at(zone-tail,a['wait'] - max(0, round((a['wait']+a['diagnostic_wait']-zone.area)*.7)) - (zone & tail).area,edge,end_wall)
    plan['wait'] = (zone & joined(box(edge,arrival,cut,h),tail)).simplify(0)
    other = zone - plan['wait']
    if other.area < a['diagnostic_wait']*.99:
        return 'end_area'
    # Trim from the top of a side-fed hall, keeping the two leaves joined.
    if mode == 'side':
        lo,hi = upper, t
        while hi-lo>1:
            v=(hi+lo)//2
            if (other & box(0,v,w,h)).area > a['diagnostic_wait']:
                lo=v
            else:
                hi=v
        plan['patient_link']=joined(plan['patient_link'],other & box(0,0,w,lo))
        plan['diagnostic_wait']=(other & box(0,lo,w,h)).simplify(0)
        return p.check(plan)
    lo, hi = edge, end_wall
    while hi-lo>1:
        x=(hi+lo)//2
        if (other - box(0,b,x,h)).area > a['diagnostic_wait']:
            lo=x
        else:
            hi=x
    plan['diagnostic_wait'] = (other - box(0,b,lo,h)).simplify(0)
    return p.check(plan)


def propose(p, rooms, m, bias=0):
    layout,missing = assemble_layout(p.inp,p.info,p.graph,rooms,{p.keys['entry']:3},1200)
    if missing:
        return None
    # Evaluate door positions on both sides, including the narrow approach to sample 2.
    for o in layout['openings']:
        i,j = o['from_id'],o['to_id']
        if j is None:
            _,_,x,y=rooms[i].bounds
            seg=[(x-1300,y),(x-100,y)]
        else:
            wall = rooms[i].boundary & rooms[j].boundary
            choices=[]
            for piece in straight_segments(wall):
                middle=place_door([piece],1200)
                if not middle:
                    continue
                a,b=sorted(piece)
                axis=int(a[0]==b[0])
                for pos in [0,-1,1]:
                    shift=pos*int((dist(a,b)-1300)//2)
                    test=[list(q) for q in middle]
                    for q in test:
                        q[axis]+=shift
                    if all(inner_portal(rooms[k],test,602) for k in (i,j)):
                        desired = bias if p.keys['diagnostic_wait'] in (i,j) else 0
                        choices.append((abs(pos-desired),-dist(a,b),test))
            if not choices:
                return None
            seg=min(choices)[-1]
        o['segment']=[[x/1000,y/1000] for x,y in seg]
    layout,_=fit_rooms(layout,{k:v['semantics']['type'] for k,v in p.info.items()},True)
    matrix=m['to_site_mm']
    for s in layout['spaces']:
        poly=affine_transform(rooms[s['id']],matrix)
        s['polygon']['exterior']=[[x/1000,y/1000] for x,y in list(poly.exterior.coords)[:-1]]
    for o in layout['openings']:
        o['segment']=[[(matrix[4]-round(1000*y))/1000,(matrix[5]+round(1000*x))/1000] for x,y in o['segment']]
    return layout


def variants():
    for widths,mode in [([2400,2540,2680],'end'),([2650,2700,2740,2800],'side')]:
        yield from product([2950,2970,2980],[9050,9150,10050],[1250],widths,
                           [3650,3900,4050,4200,4450],[5298],[0,1350,-1],[mode])
