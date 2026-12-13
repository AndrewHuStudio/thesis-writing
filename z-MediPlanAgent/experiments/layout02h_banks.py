"""Experimental one-court, two-front arrangement in a screen-aligned millimetre frame."""
from collections import Counter
from itertools import product
from math import dist
from shapely import box, union_all, get_parts
from shapely.affinity import affine_transform
from experiments.layout_evidence import save
from experiments.layout02e_use import fit_rooms
from tools.layout_embedding import formal_graph, assemble_layout


def joined(*parts):
    return union_all(parts).simplify(0)


def slice_at(poly,target,left,right):
    # Allocate a non-rectangular hall by its actual area, including its return.
    while right-left>1:
        mid=(left+right)//2
        if poly.intersection(box(-1,-1,mid,50000)).area<target:
            left=mid
        else:
            right=mid
    return right


class Wing:
    def __init__(self,inp,shell,court,cores,floor):
        self.inp=inp
        topo=inp['spatial_topology']
        self.info={i['id']:i for i in topo['instances']}
        self.graph=formal_graph(topo)
        self.keys={k.split(':')[1]+('2' if k.endswith(':2') else '3' if k.endswith(':3') else ''):k
                   for k in self.info}
        self.a={r['id']:int(r['unit_net_m2']['value']*1e6) for r in inp['design_brief']['rooms']}
        self.shell,self.floor=shell,floor
        self.garden=court
        self.shafts=[tuple(map(int,c.bounds)) for c in cores]
        self.frame=list(map(int,shell.bounds))
        self.edges=sorted(set(int(x) for x,y in shell.exterior.coords))
        self.levels=sorted(set(int(y) for x,y in shell.exterior.coords))
        if len(self.info)!=17 or len(self.shafts)!=4 or len(self.edges)!=8:
            raise ValueError('unsupported wing profile')

    def allocate(self,exam_width,passage,wing,door_hall,sample_w,corner):
        _,_,width,H=self.frame
        a=self.a
        L,T,R,B=map(int,self.garden.bounds)
        shaft,lift,stair,sw=self.shafts
        west=self.edges[1]
        rail=self.edges[-2]
        setback=self.edges[-3]
        start=R-3*exam_width
        elbow=start-wing
        if start<lift[2] or L-elbow<1250:
            return 'elbow'
        top=shaft[3]
        base=top+round(a['nurse']/wing)  # initial cross-section reference only
        exam_bottom=base-corner
        exam_top=exam_bottom-round(a['exam']/exam_width)
        if exam_top<self.levels[1]+1250 or T-base<1250:
            return 'cross_section'
        cut=top+3150
        stem=lift[0]-elbow
        rise=round((a['clean_store']-wing*(cut-top))/stem)
        plan={'clean_store':joined(box(elbow,top,start,cut),box(elbow,top-rise,lift[0],top))}
        for i,k in enumerate(['exam','exam2','exam3']):
            x=start+i*exam_width
            plan[k]=box(x,exam_top,x+exam_width,exam_bottom)
        # Outside work rail steps into the wider arm. No room crosses a protected core.
        face=west+passage
        mid=top+round(a['treatment']/(elbow-face))
        return_width=1300
        end=mid+round(a['treatment']/(elbow-return_width))
        if mid<self.levels[6]+1170 or sw[1]-end<1208:
            return 'west_neck'
        plan['treatment']=box(face,top,elbow,mid)
        plan['treatment2']=box(return_width,mid,elbow,end)
        clean_w=3550
        clean_h=round(a['nurse']/clean_w)
        plan['nurse']=box(0,0,clean_w,clean_h)
        beam=shaft[1]-1450
        if clean_w+1250>shaft[0]:
            return 'supply'
        plan['work_link']=joined(box(clean_w,beam,shaft[0],top),
            box(0,clean_h,clean_w,top),box(west,top,face,mid),
            box(0,self.levels[6],return_width,end-550),box(return_width,self.levels[6],face,mid),
            box(shaft[0],beam,elbow,shaft[1]),box(shaft[2],self.levels[1],lift[0],top),
            box(lift[0],self.levels[1],R,exam_top)).difference(plan["clean_store"]).simplify(0)
        wc_w=stair[0]-R
        wc_y=self.levels[3]
        wc_end=wc_y+round(a['toilet']/wc_w)
        plan['toilet']=box(R,wc_y,R+wc_w,wc_end)
        # Entrance and registration both open to the connector, not to each other.
        lower=H-2*round(a['entry']/door_hall)
        if lower<sw[3] or L-door_hall<2450:
            return 'entry_clearance'
        plan['entry']=box(0,H-round(a['entry']/door_hall),door_hall,H)
        plan['registration']=box(0,lower,door_hall,H-round(a['entry']/door_hall))
        neck=max(door_hall+1250,elbow)
        landing=end+1300
        plan['arrival']=joined(box(0,end-550,return_width,end),box(0,end,elbow,sw[1]),
                              box(sw[2],sw[1],elbow,lower),box(door_hall,landing,neck,H))
        # South hall wraps the courtyard corner. Keep the full patient corridor
        # connected to both arrival and hall, including a door-sized interface.
        plan['patient_link']=joined(box(elbow,cut,start,base),box(elbow,base,L,landing),box(L,base,R,T),
                                    box(start,exam_bottom,R,base),box(R,wc_end,rail,wc_end+1260))
        east_start=self.levels[-4]
        if width-sample_w-R<1205:
            return 'east_clearance'
        plan['sample']=box(width-sample_w,east_start,width,east_start+round(a['sample']/sample_w))
        bottom_w=4000
        plan['sample2']=box(setback-bottom_w,H-round(a['sample']/bottom_w),setback,H)
        remaining=self.floor.difference(union_all(list(plan.values())))
        zone=remaining.intersection(joined(box(neck,landing,R,H),box(R,wc_end+1260,width,H)))
        cut=slice_at(zone,a['wait'],neck,setback-bottom_w)
        plan['wait']=(zone & box(0,0,cut,H)).simplify(0)
        east=zone-plan['wait']
        if east.area<a['diagnostic_wait']*.99:
            return 'short_east'
        # Remove the extremity below the exterior notch first.
        east=east-box(setback,self.levels[-2],width,H)
        if east.area<a['diagnostic_wait']*.99:
            return 'short_east_trim'
        if east.area>a['diagnostic_wait']:
            lo,hi=wc_end+1260,T
            while hi-lo>1:
                y=(lo+hi)//2
                if (east & box(0,y,width,H)).area>a['diagnostic_wait']:
                    lo=y
                else:
                    hi=y
            extra=east & box(0,0,width,lo)
            if extra.area:
                plan['patient_link']=joined(plan['patient_link'],extra)
            east=east & box(0,lo,width,H)
        plan['diagnostic_wait']=east.simplify(0)
        return plan

    def check(self,plan):
        for k,p in plan.items():
            if p.geom_type!='Polygon' or not p.is_valid or p.interiors:
                return 'shape_'+k
            if not self.floor.covers(p):
                return 'outside_'+k
            area=self.a.get(k.rstrip('23'))
            if area and abs(p.area/area-1)>.01:
                return 'area_'+k
        floor=union_all(list(plan.values()))
        if sum(p.area for p in plan.values())-floor.area>1:
            return 'overlap'
        pp={self.keys[k]:p for k,p in plan.items()}
        for i,j in self.graph.edges:
            wall=pp[i].boundary & pp[j].boundary
            if max((v.length for v in get_parts(wall)),default=0)<1300:
                return 'contact_'+i+'_'+j
        return pp


def construct(inp,shell,court,cores,domain,matrix,dest):
    p=Wing(inp,shell,court,cores,domain)

    history=[]
    choices=[]
    for ew,wing,hall,sw,corner in product([2900,2920],[2930,2950,2980,3000,3050],
                                          [5380,5400,5450,5500],[2800,2740],[1600,1650]):
        # Give a 1.2 m disk space to turn between the opposing re-entrant corners.
        elbow=int(court.bounds[2])-3*ew-wing
        run=p.levels[6]+1170-p.shafts[0][3]
        passage=elbow-p.edges[1]-int(p.a['treatment']/run)
        args=(ew,passage,wing,hall,sw,corner)
        plan=p.allocate(*args)
        out=plan if isinstance(plan,str) else p.check(plan)
        history.append([args,out if isinstance(out,str) else 'feasible'])
        if isinstance(out,dict):
            choices.append((args,out))
    print(Counter(r for _,r in history),flush=True)
    save(dest/'search.json',history)
    if not choices:
        return None,dict(status='no_candidate')
    args,pp=min(choices,key=lambda item:(-item[0][4],-item[0][2],item[0][3]))
    layout,missing=assemble_layout(inp,p.info,p.graph,pp,{p.keys['entry']:3},1200)
    from tools.layout_generation import straight_segments, place_door
    from tools.layout_geometry.routes import inner_portal
    revisions=[]
    for o in layout['openings']:
        i,j=o['from_id'],o['to_id']
        if not j:
            # Select a position near the test anchor without changing its side.
            ax,ay=inp['site']['entrance_anchors'][0]['point']
            x,y,u,v=pp[i].bounds
            xmid=min(u-700,max(x+700,round(1000*ay)-matrix[5]))
            o['segment']=[[(xmid+dx)/1000,v/1000] for dx in (-600,600)]
            assert abs(xmid+matrix[5]-ay*1000)<=8000
            continue
        if not any('sample' in k for k in (i,j)):
            continue
        # Prefer a wall which admits a radius 0.6 m portal in BOTH rooms.
        wall=pp[i].boundary & pp[j].boundary
        options=[]
        for piece in straight_segments(wall):
            segment=place_door([piece],1200)
            if not segment:
                continue
            if all(inner_portal(pp[k],segment,602) for k in (i,j)):
                options.append((dist(*piece),segment))
        if options:
            segment=[[x/1000,y/1000] for x,y in max(options)[1]]
            if o['segment']!=segment:
                revisions.append([o['id'],o['segment'],segment])
                o['segment']=segment
    layout,fits=fit_rooms(layout,{k:v['semantics']['type'] for k,v in p.info.items()},True)
    for room in layout['spaces']:
        poly=affine_transform(pp[room['id']],matrix)
        room['polygon']['exterior']=[[x/1000,y/1000] for x,y in list(poly.exterior.coords)[:-1]]
    for o in layout['openings']:
        o['segment']=[[round(matrix[4]/1000-y,3),round(matrix[5]/1000+x,3)] for x,y in o['segment']]
    return layout,dict(status='generated',args=args,missing=missing,local_fits=fits,portal_changes=revisions)
