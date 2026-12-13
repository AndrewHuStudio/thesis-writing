"""D: two-front clinical units, side waiting pockets and coupled working depths."""
from functools import lru_cache
from itertools import product
from random import Random
from time import perf_counter
import sys

from shapely import box
from shapely.affinity import affine_transform
from experiments.layout02f import Program, compose, siting, mismatch
from experiments.layout02f_run import (checked, SOURCES, save, adjust, fingerprint,
                                       materialize, INPUT_FIELDS, prepare_layout_input)
from experiments.layout02f_metrics import measure
from experiments.layout02f_site import site_case
from experiments.layout_evidence import ACCEPTANCE, formal
from experiments.layout02e_bounds import Network, Search, experiment, fit_rooms
from tools.layout_embedding import assemble_layout


@lru_cache(maxsize=2048)
def pocket(profile,wait,depth,protected=False):
    """Solve two bank depths with a 1.2 m step at the waiting-room interface."""
    seen=set()
    best=None
    for flags in product((0,1),repeat=len(profile)):
        if not any(flags) or all(flags):
            continue
        key=tuple(sorted(g for g,i in zip(profile,flags) if i))
        if key in seen:
            continue
        seen.add(key)
        totals=[sum(a for g,j in zip(profile,flags) if i==j for _,a in g) for i in (0,1)]
        for aisle in (2400,2700,3000):
            # Step the waiting area back on one bank to keep every required door.
            lo,hi=1200,depth-1
            for _ in range(16):
                apron=(lo+hi)/2
                area=totals[0]*(apron-1200)/(depth-apron+1200)+(aisle+totals[1]/(depth-apron))*apron
                if area<wait:
                    lo=apron
                else:
                    hi=apron
            run=depth-round(apron)
            left,right=round(totals[0]/(run+1200)),round(totals[1]/run)
            if min(left,right)<2400 or depth-run<2850:
                continue
            if protected and not any(
                    not side and len(g)==1 and g[0][0] not in
                    ('consultation','treatment','imaging','sterile_supply','waste_handling')
                    and g[0][1]/left>=2800 for g,side in zip(profile,flags)):
                continue
            loss,form=0,0
            for group,side in zip(profile,flags):
                for t,a in group:
                    w=(left,right)[side]
                    length=a/w
                    delta,_=mismatch(t,w,length)
                    loss+=delta
                    ratio=max(w,length)/min(w,length)
                    optimum={'imaging':1.28,'consultation':1.41,'treatment':1.41}.get(t,1.45)
                    form+=abs(ratio-optimum)
            technical=any(t in ('laboratory','imaging') for group in profile for t,_ in group)
            form+=abs(aisle-(3000 if technical else 2400))/300
            form+=abs((aisle+right)/(depth-run)-1.86)
            choice=((loss,form),flags,left,right,aisle,depth-run)
            if best is None or choice<best:
                best=choice
    return best


class BayProgram(Program):
    protected=False

    def unit(self,g,depth,rng):
        choice=pocket(self.profiles[g.branch],self.a[g.gate],depth,self.protected)
        if not choice or choice[0][0]>0:
            return super().unit(g,depth,rng)
        cost,flags,left,right,aisle,apron=choice
        width=left+right+aisle
        data={g.gate:(0,0,width,apron-1200),g.branch:(left,apron,left+aisle,depth)}
        priority={'nurse_station':-3,'consultation':-2,'patient_preparation':-1,
                  'sterile_supply':2,'waste_handling':3}
        for side,x,u,y in [(0,0,left,apron-1200),(1,left+aisle,width,apron)]:
            groups=[b for b,i in zip(g.bundles,flags) if i==side]
            groups.sort(key=lambda b:(min(priority.get(self.kind[k],0) for k in b),rng.random()))
            rooms=[k for b in groups for k in b]
            if not side:
                suitable=[b for b in groups if len(b)==1 and self.kind[b[0]] not in
                          ('consultation','treatment','imaging') and self.a[b[0]]/(u-x)>=2800]
                if self.protected:
                    suitable=[b for b in suitable if self.kind[b[0]] not in ('sterile_supply','waste_handling')]
                if not suitable:
                    return super().unit(g,depth,rng)
                first=suitable[0][0]
                rooms.remove(first)
                rooms.insert(0,first)
            total=sum(self.a[k] for k in rooms)
            start,used=y,0
            for k in rooms:
                used+=self.a[k]
                end=start+round((depth-start)*used/total)
                data[k]=(x,y,u,end)
                y=end
        if rng.random()<.5:
            data={k:(width-u,y,width-x,v) for k,(x,y,u,v) in data.items()}
        return data,width,cost


def design(inp,mode,seed,protected=False):
    p=BayProgram(inp)
    p.protected=protected
    mean=sum(a for profile in p.profiles.values() for bundle in profile for _,a in bundle)/p.n
    trials=[]
    best=None
    for depth in range(round(mean/12000/250)*250+2500,round(mean/7300)+6500,250):
        plan,doors,courts,rec=compose(p,mode,depth,Random(seed))
        bays=[]
        for g in p.groups:
            gate,branch=plan[g.gate],plan[g.branch]
            if gate.distance(branch)<1:
                continue
            assert gate.distance(branch)==1200
            x,y,u,v=gate.bounds
            l,b,r,t=branch.bounds
            cut=next(plan[k] for group in g.bundles for k in group if plan[k].distance(gate)==0)
            a,c=(l,u) if cut.centroid.x<l else (x,r)
            extra=box(a,v,c,b) if b>v else box(a,t,c,y)
            plan[g.gate]=gate.union(extra).simplify(0)
            bays.append(g.branch)
        fits=list(siting(p,plan,doors))
        trials.append([depth,len(fits),len(bays),rec['clinical_shortfall_mm']])
        if not fits:
            continue
        approach,matrix,sides=min(fits)
        area=sum(v.area for v in plan.values())/1e6
        score=(rec['clinical_shortfall_mm'], -len(bays), rec['shape_penalty']+area/40+approach/10000)
        if best is None or score<best[0]:
            best=score,plan,courts,rec,matrix,sides,bays
    report=dict(strategy=mode,seed=seed,trials=trials,hubs=[p.main,p.work],reserved=[])
    if not best:
        return None,report|dict(status='no_siting')
    score,plan,courts,rec,matrix,sides,bays=best
    shapes={k:affine_transform(v,matrix) for k,v in plan.items()}
    layout,missing=assemble_layout(inp,p.info,p.graph,shapes,sides,1200)
    reserve=[[v/1000 for v in affine_transform(c,matrix).bounds] for c in courts]
    return layout,report|rec|dict(transform=matrix,reserved=reserve,side_wait=bays,score=score,
                                  unplaced=missing,status='incomplete' if missing else 'generated')


class EndClinics(Network):
    def divide(self,front,keys,vertical=False):
        if front==self.front:
            clinics=[k for k in keys if self.types[k]=='consultation']
            keys.remove(clinics[0])
            keys.remove(clinics[-1])
            keys[:]=[clinics[0],*keys,clinics[-1]]
        super().divide(front,keys,vertical)


def formal_design(inp,n):
    cfg=Search('compact',15,workers=1,seed=2029,entry_recess_m=8 if n==21 else 0)
    m=EndClinics(inp,cfg,n==21,0,True,True)
    m.build()
    for k,t in m.types.items():
        if t=='hall':
            m.excess(m.r[k].width-2*m.r[k].height,5)
            m.excess(m.r[k].height-2*m.r[k].width,5)
    m.model.minimize(sum(m.cost))
    layout,rec=m.run(15)
    if layout:
        layout,fits=fit_rooms(layout,m.types,True)
        rec['dual']=fits
    return layout,rec|dict(hubs=[],reserved=[],strategy='end',seed=2029)


def trial(root,n,mode,site='base',seed=2026,protected=False):
    folder=root/('D2' if protected else 'D')/str(n)/mode/site
    folder.mkdir(parents=True,exist_ok=False)
    with checked(SOURCES[n]) as (store,original):
        inp=original if site in ('base','revised') else site_case(original,int(site[1:])/100,site[0])
        assert prepare_layout_input(store,{k:inp[k] for k in INPUT_FIELDS})==inp
        save(folder/'inputs.json',inp)
        digest=fingerprint(inp)
        start=perf_counter()
        if n==35:
            proof=formal(SOURCES[n])
            assert len(proof['K33'])==4 and proof['edges']==56
            save(folder/'result.json',proof|dict(status='nonplanar',input_hash=digest))
            return
        if n in (17,21):
            layout,rec=formal_design(inp,n)
            if n==21:
                _,bounds=experiment(inp,Search('compact',40,workers=4,seed=2029,entry_recess_m=8),True,'minimum')
                save(folder/'minimum.json',bounds)
        else:
            layout,rec=design(inp,mode,seed,protected)
            rec["protected"]=protected
            if layout and not rec['unplaced']:
                info={s['id']:dict(type=s['semantics']['type'],name=s['name']) for s in inp['spatial_topology']['instances']}
                layout,rec['moved']=adjust(layout,info)
        assert digest==fingerprint(inp)
        rec.update(n=n,input_hash=digest,phase='D',perturbation=site,generation_s=perf_counter()-start)
        materialize(folder,store,inp,layout,rec)
        if rec.get('audit')=='passed':
            row=measure(folder)
            save(folder/'metrics.json',row)
        print(n,mode,site,rec['status'],rec.get('audit'),rec.get('failures'),len(rec.get('side_wait',[])),flush=True)


if __name__=='__main__':
    root=ACCEPTANCE/sys.argv[1]
    for spec in sys.argv[2:]:
        n,mode,*args=spec.split('/')
        trial(root,int(n),mode,*args,protected=n.startswith("+"))
