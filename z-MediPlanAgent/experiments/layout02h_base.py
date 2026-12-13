"""A/B differ only by the frozen screen-derived mask. Never replace the source site."""
from time import perf_counter
import sys

from shapely import box
from shapely.affinity import affine_transform
from shapely.geometry import mapping
from experiments.layout02h_boundary import mask, ACCEPTANCE, save, read
from experiments.layout02g_design import EndClinics, Search, fit_rooms
from experiments.layout02f_run import checked, SOURCES, fingerprint, materialize
from tools.layout_embedding import mask_cells

LIMIT=15


def place(shell):
    # map screenshot bottom to the west-facing synthetic parcel interface
    return [0,-1,1,0,5500+shell.bounds[3],4500]


def lock_boundary(model,floor):
    x,y=model.origin
    blocked=[]
    for j in range(model.h):
        start=None
        for i in range(model.w+1):
            occupied=i<model.w and not floor.covers(box(x+i*500,y+j*500,x+(i+1)*500,y+(j+1)*500))
            if occupied and start is None:
                start=i
            if not occupied and start is not None:
                blocked.append((start,j,i,j+1))
                start=None
    m=model.model
    intervals=[[],[]]
    for r in model.r.values():
        intervals[0].append(m.new_interval_var(r.x,r.width,r.right,'occupied_x'))
        intervals[1].append(m.new_interval_var(r.y,r.height,r.top,'occupied_y'))
    for q in blocked:
        for i in [0,1]:
            intervals[i].append(m.new_fixed_size_interval_var(q[i],q[i+2]-q[i],'mask'))
    m.add_no_overlap_2d(*intervals)
    return sum(c-a for a,b,c,d in blocked)


def baseline(inp,floor=None):
    cfg=Search('compact',LIMIT,workers=1,seed=2029,entry_recess_m=0)
    model=EndClinics(inp,cfg,False,0,True,True)
    model.build()
    for k,t in model.types.items():
        if t=='hall':
            model.excess(model.r[k].width-2*model.r[k].height,5)
            model.excess(model.r[k].height-2*model.r[k].width,5)
    model.model.minimize(sum(model.cost))
    blocked=lock_boundary(model,floor) if floor is not None else 0
    layout,rec=model.run(LIMIT)
    rec.update(blocked_cells=blocked,free_cells=model.w*model.h-blocked,grid_mm=500)
    if layout:
        layout,rec['dual']=fit_rooms(layout,model.types,True)
    return layout,rec


def run(root,arm,mm=33.5,margin=0):
    dest=root/arm
    dest.mkdir(parents=True)
    row=read(root/'boundary/H5.json')
    shell,court,cores,domain=mask(row,mm)
    if margin:
        domain=domain.buffer(-margin,join_style='mitre')
    matrix=place(shell)
    floor=affine_transform(domain,matrix)
    save(dest/'mask.json',dict(source=row['sha256'],mm_per_px=mm,margin_mm=margin,origin_px=[46,14],
                               interpretation='test_assumption',to_site_mm=matrix,shell=mapping(shell),
                               court=mapping(court),cores=[mapping(c) for c in cores],floor=mapping(domain)))
    with checked(SOURCES[17]) as (store,inp):
        digest=fingerprint(inp)
        if not (root/'inputs.json').exists():
            save(root/'inputs.json',inp)
        assert inp==read(root/'inputs.json')
        start=perf_counter()
        if arm.startswith('C'):
            from experiments.layout02h_banks import construct
            layout,rec=construct(inp,shell,court,cores,domain,matrix,dest)
        else:
            layout,rec=baseline(inp,None if arm.startswith('A') else floor)
        assert fingerprint(inp)==digest
        rec.update(strategy=arm,input_hash=digest,seed=2029 if not arm.startswith('C') else None,
                   generation_s=perf_counter()-start,hubs=[],reserved=[])
        materialize(dest,store,inp,layout,rec)
        print(arm,rec['status'],rec.get('audit'),rec.get('failures'),rec.get('blocked'),flush=True)


if __name__=='__main__':
    for spec in sys.argv[2:]:
        arm,*args=spec.split('/')
        run(ACCEPTANCE/sys.argv[1],arm,*map(float,args))
