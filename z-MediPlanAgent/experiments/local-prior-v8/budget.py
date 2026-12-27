"""V8: true shell budget + exact actual-grid posts + calibrated opening conditions."""
from pathlib import Path
import sys,ast,json,math,itertools,copy,inspect
from collections import Counter,defaultdict
P=Path(__file__).resolve().parent;P7=P.parent/'local-prior-v7';sys.path.insert(0,str(P7))
import joint as J
from joint import *
import inspect as pyinspect
P=Path(__file__).resolve().parent;P7=P.parent/'local-prior-v7';P6=P.parent/'local-prior-v6';P5=P.parent/'local-prior-v5'
write=lambda n,d:(P/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
J.v6['audit'].__globals__['Counter']=Counter
stats=J.read(P7/'historical_joint_evidence.json')['aspect_distributions']
# Raw pre-column cap was approximate. Replace with exact clear-area calculation below.
orig=C.BASE_BUILD
src=pyinspect.getsource(orig).replace('if cap is not None:m.add(ar<=math.floor(cap*100+.5)+50)','if cap is not None: pass')
baseenv=dict(orig.__globals__);exec(compile(src,'<v8-no-approximate-raw-cap>','exec'),baseenv)
base=baseenv['build']
def flag_and(m,items,name):
 z=m.new_bool_var(name);m.add_bool_and(items).only_enforce_if(z);m.add_bool_or([q.Not() for q in items]).only_enforce_if(z.Not());return z
def flag_or(m,items,name):
 z=m.new_bool_var(name);m.add_bool_or(items).only_enforce_if(z);m.add_bool_and([q.Not() for q in items]).only_enforce_if(z.Not());return z
def exact_columns(m,R,p,o,control,trial):
 meta=m._cell_meta;ax=meta['original_axis'];I=meta['index_vars'];radius=trial['intent']['cell_complex']['line_radius_dm'];pitch=round(control['pitch']*10);ranges={};possible={}
 for k,idx in I.items():
  mins=[];maxs=[]
  for j in range(2):
   lo=list(idx[j].proto.domain)[0];hi=list(idx[j+2].proto.domain)[-1]
   mins.append(max(0,ax[j][lo]-radius));maxs.append(min(ax[j][-1],ax[j][hi]+radius))
  ranges[k]=(mins,maxs);possible[k]=list(itertools.product(*[[i*pitch for i in range(math.floor(ax[j][-1]/pitch)+1) if mins[j]-2<=i*pitch<=maxs[j]+2] for j in range(2)]))
 exists={}
 for x,y in sorted({a for z in possible.values() for a in z}):
  hits=[]
  for k,b in R.items():
   lo,hi=ranges[k]
   if not lo[0]<=x<=hi[0] or not lo[1]<=y<=hi[1]:continue
   checks=[]
   for j,c in enumerate((x,y)):
    a=m.new_bool_var('post_ge_lo');z=m.new_bool_var('post_le_hi')
    m.add(b[j]<=c).only_enforce_if(a);m.add(b[j]>c).only_enforce_if(a.Not());m.add(b[j+2]>=c).only_enforce_if(z);m.add(b[j+2]<c).only_enforce_if(z.Not());checks.extend([a,z])
   hits.append(flag_and(m,checks,'contains_post_center'))
  exists[x,y]=flag_or(m,hits,'actual_grid_post') if hits else m.new_constant(0)
 clear={};rawmap={}
 for k,b in R.items():
  loss=[]
  for x,y in possible[k]:
   # Exact square post intersection with wall-clear rectangle (cm2), only if actual center belongs to footprint.
   widths=[]
   for j,c in enumerate([x,y]):
    a=m.new_int_var(-100000,100000,'post_lo');z=m.new_int_var(-100000,100000,'post_hi');m.add_max_equality(a,[10*b[j]+10,10*c-18]);m.add_min_equality(z,[10*b[j+2]-10,10*c+18])
    de=m.new_int_var(-100000,100000,'intersection');m.add(de==z-a);w=m.new_int_var(0,36,'width_cm');m.add_max_equality(w,[de,0]);widths.append(w)
   r=m.new_int_var(0,1296,'potential_post_cm2');m.add_multiplication_equality(r,widths);a=m.new_int_var(0,1296,'actual_post_cm2');m.add_multiplication_equality(a,[r,exists[x,y]]);loss.append(a)
  raw=m.new_int_var(0,ax[0][-1]*ax[1][-1],'net_rect_dm2');m.add_multiplication_equality(raw,[b[2]-b[0]-2,b[3]-b[1]-2]);rawmap[k]=raw
  q=m.new_int_var(0,ax[0][-1]*ax[1][-1]*100,'actual_clear_cm2');m.add(q==100*raw-sum(loss));clear[k]=q
  if k in p['rooms']:
   r=p['rooms'][k];m.add(q>=math.ceil(max(r['area'],r.get('minimum',0))*10000-1e-6));m.add(q<=math.floor(r['cap']*10000+1e-6))
  else:
   target=next((x['area'] for x in o['centres'] if x['id']==k),9.6);m.add(q>=math.ceil(target*10000-1e-6))
 print('EXACT POST',len(exists),sum(map(len,possible.values())),flush=True);return clear
def shell_budget(m,R,trial):
 meta=m._cell_meta;L=meta['line_vars'];inside=meta['inside_vars'];axis=meta['original_axis'];radius=trial['intent']['cell_complex']['line_radius_dm']
 nx,ny=len(L[0])-1,len(L[1])-1;active=[];ds=[]
 for j in range(2):
  a=[];d=[]
  for l,u in zip(L[j],L[j][1:]):
   z=m.new_int_var(0,axis[j][-1],'line_span');m.add(z==u-l);q=m.new_bool_var('span_pos');m.add(z>=1).only_enforce_if(q);m.add(z==0).only_enforce_if(q.Not());a.append(q);d.append(z)
  active.append(a);ds.append(d)
 per=[]
 for (i,j),q in inside.items():
  for ax,direction in itertools.product((0,1),(-1,1)):
   v=(i,j)[ax];other=(i,j)[1-ax];lim=(nx,ny)[ax];peers=[]
   for t in range(v+direction,lim if direction>0 else -1,direction):
    lo,hi=min(v,t),max(v,t)
    if hi-lo>1 and axis[ax][hi]-axis[ax][lo+1]>2*radius:break
    k=(t,other) if ax==0 else (other,t)
    peer=inside[k]
    peers.append(flag_and(m,[peer,*[active[ax][z].Not() for z in range(lo+1,hi)]],'adjacent_inside_across_collapsed'))
   connected=flag_or(m,peers,'inside_neighbor') if peers else m.new_constant(0)
   # no arithmetic subtraction assumption: exposed only if current positive inside and nearest positive neighbor not owned.
   expose=flag_and(m,[q,connected.Not()],'exposed_edge')
   z=m.new_int_var(0,axis[1-ax][-1],'perimeter_dm');m.add(z==ds[1-ax][other]).only_enforce_if(expose);m.add(z==0).only_enforce_if(expose.Not());per.append(z)
 gross=[]
 for k,b in R.items():
  q=m.new_int_var(0,axis[0][-1]*axis[1][-1],'gross_rectangle_dm2');m.add_multiplication_equality(q,[b[2]-b[0],b[3]-b[1]]);gross.append(q)
 # Rectilinear occupied shell buffer: area <= union gross + 0.16*exposed perimeter + 4*.16^2.
 # No holes other than explicit reserves, connected graph of positive contacts. Closing narrow gaps can only lower this conservative bound.
 shell=m.new_int_var(0,100000000,'shell_upper_cm2');m.add(shell==100*sum(gross)+160*sum(per)+1024)
 m.add(shell<=round(trial['gross_cap']*10000));dev=m.new_int_var(0,100000000,'shell_excess_cm2');m.add_max_equality(dev,[shell-round(trial['gross_target']*10000),0]);ex=m.new_int_var(0,10000,'shell_excess_m2');m.add(10000*ex>=dev)
 meta['shell_upper_var']=shell;meta['perimeter_vars']=per
 print('SHELL',trial['gross_target'],trial['gross_cap'],'exposed_edges',len(per),flush=True);return ex
def opening_constraints(m,R,p,o,control,ref):
 pitch=round(control['pitch']*10);pairs=[]
 for g in o['groups']:
  for h in g['hubs']:
   for k in h['rooms']:pairs.append((k,h['name'],11 if p['rooms'][k]['kind'] not in ('registration','pharmacy_counter') else 24,'room'))
 pairs.extend([(a,b,24,'public') for a,b in list(o['links'])+list(o['attach'].items())])
 N=1000;allopen=[]
 for a,b,w,kind in pairs:
  ar,br=R[a],R[b];X=m.new_int_var(0,N,'opening_x');Y=m.new_int_var(0,N,'opening_y');xy=[X,Y];dirs=[]
  # Same margin as actual opening fit, discretized upwards to 0.1m.
  margin=math.ceil(w/2+(1.2 if kind=='public' else 2.3));tan=math.ceil(w/2+2.6)
  for i in range(4):
   j=i%2;k=1-j;q=m.new_bool_var('opening_side');dirs.append(q);m.add(ar[i]==br[(i+2)%4]).only_enforce_if(q);m.add(xy[j]==ar[i]).only_enforce_if(q)
   for z in [ar,br]:
    m.add(xy[k]>=z[k]+margin).only_enforce_if(q);m.add(xy[k]<=z[k+2]-margin).only_enforce_if(q)
   rx=m.new_int_var(0,pitch-1,'post_normal_phase');ry=m.new_int_var(0,pitch-1,'post_tangent_phase');m.add_modulo_equality(rx,xy[j],pitch);m.add_modulo_equality(ry,xy[k],pitch)
   far=m.new_bool_var('normal_far');side=m.new_bool_var('tangent_far')
   m.add(rx>=7).only_enforce_if(far);m.add(rx<=pitch-7).only_enforce_if(far);m.add(ry>=tan).only_enforce_if(side);m.add(ry<=pitch-tan).only_enforce_if(side);m.add_bool_or([q.Not(),far,side])
  m.add_exactly_one(dirs);allopen.append((a,b,w,X,Y))
  old=next((z for z in ref['doors'] if {z['a'].replace('$hall','FOY'),z['b'].replace('$hall','FOY')}=={a,b}),None)
  # actual old opening positions serve as warm guidance but are not locked; grid origin from original frozen inset.
  if old:
   origin=m._cell_meta['origin']
   for j,z in enumerate(xy):m.add_hint(z,max(0,round(old['point'][j]*10)-origin[j]))
 # Door pairs sharing a room cannot occupy the same corner. Chebyshev sufficient clearance, not a relaxation.
 for (a,b,w,x,y),(c,d,v,u,z) in itertools.combinations(allopen,2):
  if not ({a,b}&{c,d}):continue
  minimum=math.ceil((w+v)/2+1);flags=[]
  for dx in (x-u,u-x,y-z,z-y):
   q=m.new_bool_var('door_separation');m.add(dx>=minimum).only_enforce_if(q);flags.append(q)
  m.add_bool_or(flags)
def build(p,o,control,ref,trial,style,locked=None):
 with patch.object(C,'BASE_BUILD',base):
  m,R,origin,G=J.dynamic(p,o,control,ref,trial,style,locked)
 clear=exact_columns(m,R,p,o,control,trial);J.v6['widths'](m,R,p,o,control);opening_constraints(m,R,p,o,control,ref)
 cost=[40*shell_budget(m,R,trial)];hubs={h['name'] for g in o['groups'] for h in g['hubs']};commons={c['id']:c for c in o['centres']}
 # Allocate across functions, not individual fixed room dimensions. Preserve task hard minima/caps; soft excess competes with other rooms.
 for k,b in R.items():
  role=p['rooms'].get(k,{}).get('kind','hall' if k in hubs or commons.get(k,{}).get('use')=='hall' else 'corridor')
  if role in stats:
   ds=[m.new_int_var(1,1000,'clear_dimension') for _ in range(2)]
   for j,q in enumerate(ds):m.add(q==b[j+2]-b[j]-2)
   l=m.new_int_var(1,1000,'long');s=m.new_int_var(1,1000,'short');m.add_max_equality(l,ds);m.add_min_equality(s,ds);z=m.new_int_var(0,1000000,'aspect_deviation');m.add_abs_equality(z,100*l-round(100*stats[role]['median'])*s);scaled=m.new_int_var(0,10000,'aspect_dev_dm');m.add(100*scaled>=z);cost.append(2*scaled)
  t=max(p['rooms'][k]['area'],p['rooms'][k].get('minimum',0)) if k in p['rooms'] else commons.get(k,{}).get('area',9.6)
  e=m.new_int_var(0,100000000,'planning_excess_cm2');m.add_max_equality(e,[clear[k]-round(t*11000),0]);q=m.new_int_var(0,10000,'excess_m2');m.add(10000*q>=e);cost.append(12*q)
 po=m.proto.objective;original=sum(int(c)*m.get_int_var_from_proto_index(i) for i,c in zip(po.vars,po.coeffs));m.minimize(original+sum(cost))
 return m,R,origin,G
def adapter(ref,trial,seconds):
 env=dict(C.ENV);env.update(build=build,audit=J.full_audit)
 src=C.S.replace("**{k:v for k,v in meta.items() if k not in ('line_vars','index_vars')}","**{k:v for k,v in meta.items() if k not in ('line_vars','index_vars','inside_vars','outside_vars','categories','shell_upper_var','perimeter_vars')},categories=[[i,j,'reserved' if z=='reserved' else 'inside' if self.value(meta['inside_vars'][i,j]) else 'outside'] for i,j,z in meta['categories']],shell_upper_m2=self.value(meta['shell_upper_var'])/10000,perimeter_m=sum(self.value(v) for v in meta['perimeter_vars'])/10")
 src=src.replace('e=enclosure(plan);groups=defaultdict(list)','audit(p,o,plan);e=enclosure(plan);groups=defaultdict(list)')
 src=src.replace("rank=(e['unassigned_m2']+sum(e['wall_cavities_m2']),sum(v.get('space')!=v.get('target') for v in plan['entries'].values()),len(e['short_steps']),-min(over,4) if style!='generic' else 0,u['journeys']['patient']['mean'])","rank=(e['unassigned_m2']+sum(e['wall_cavities_m2']),sum(v.get('space')!=v.get('target') for v in plan['entries'].values()),obj,len(e['short_steps']),u['journeys']['patient']['mean'])")
 exec(compile(src,'<v8-area-budget>','exec'),env);return env['solver_adapter'](ref,trial,'v8_budget',seconds)
spec=[
 dict(id='ring27_v6_s42',shape='ring',ref='v6ring',seed=42,radius=30,ir=1,coverage_min_pct=75,gap_weight=12,route_weight=3,interface_reward=40,gross_target=780,gross_cap=800),
 dict(id='ring27_v7_s43',shape='ring',ref='v7ring',seed=43,radius=35,ir=1,coverage_min_pct=75,gap_weight=12,route_weight=3,interface_reward=40,gross_target=780,gross_cap=800),
 dict(id='chain27_v6_s44',shape='chain',ref='v6chain',seed=44,radius=35,ir=1,coverage_min_pct=65,gap_weight=12,route_weight=3,interface_reward=40,gross_target=780,gross_cap=800),
 dict(id='chain27_v5_s42',shape='chain',ref='v5chain',seed=42,radius=35,ir=1,coverage_min_pct=75,gap_weight=12,route_weight=3,interface_reward=40,gross_target=780,gross_cap=800),
 dict(id='ring24_v7_s42',shape='ring',ref='new24',seed=42,radius=30,ir=1,coverage_min_pct=80,gap_weight=12,route_weight=3,interface_reward=40,gross_target=755,gross_cap=800),
 dict(id='ring24_v5_s44',shape='ring',ref='new24old',seed=44,radius=35,ir=1,coverage_min_pct=80,gap_weight=12,route_weight=3,interface_reward=40,gross_target=755,gross_cap=800)]
src=pyinspect.getsource(J.run).replace("'v5chain':P5/'chain_complex_adaptive.json'","'v5chain':P5/'chain_complex_adaptive.json','v7ring':P7/'replay/ring_joint42.json','new24':P7/'profile/new24_profile43.json','new24old':P5/'pressure/column_safe_new24_ring.json'")
src=src.replace("p=TASK;trial=V.contract(shape);trial.update(r);trial['mode_name']=shape","p=J.read(P5/'pressure/column_safe_new24_ring.json')['task'] if r['ref'].startswith('new24') else TASK;trial=copy.deepcopy(ref['contract']) if r['ref'].startswith('new24') else V.contract(shape);trial.update(r);trial['mode_name']=shape")
# independent actual gross-shell assertion; never accept beyond research cap.
src=src.replace("assert dp(warm)==dp(pl);assert e['unassigned_m2']<=.001 and not e['wall_cavities_m2']","assert dp(warm)==dp(pl);assert e['unassigned_m2']<=.001 and not e['wall_cavities_m2'];assert q['footprint']<=r['gross_cap']+.001")
env=dict(J.__dict__);env.update(P=P,P7=P7,P6=P6,P5=P5,J=J,adapter=adapter,write=write)
exec(compile(src,'<v8-runner>','exec'),env)
if __name__=='__main__':
 write('protocol.json',dict(scenarios=spec,seconds_each=65,scope='same task same research shell hard upper 800m2, soft target 780/755, no user project gross limit; old all room target/min/caps kept',area='exact footprint gross+exposed orthogonal perimeter offset conservative shell; exact active grid column intersections; cross-room soft distribution',clearance='same v7 strict public 2.4 and no-post 3m core; actual opening margins exact discretized; no lowered clinical constraints'))
 for r in spec:
  print('START',r,flush=True);env['run'](r)

