from pathlib import Path
p=Path(__file__).parent/'cell_partition.py'
s=p.read_text(encoding='utf-8-sig')
def sub(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
sub("  reserved.append(Polygon(item['polygon_m']))","""  z=Polygon(item['polygon_m'])
  if not z.is_valid or z.area<=0 or not domain(p).covers(z) or z.intersection(old).area>1e-6:raise ValueError('reserved outside invalid or overlaps existing occupied design; need redesigned warm start')
  if any(z.intersection(v).area>1e-6 for v in reserved):raise ValueError('overlapping explicit outdoor reservations')
  reserved.append(z)""")
sub('reserved_count=len(reserved))','reserved_count=len(reserved),reserved_specs=trial["intent"].get("outdoor_reserved",[]))')
sub('if i in (0,len(a)-1):lo=hi=x','''if i in (0,len(a)-1):lo=hi=x
   if any(round(v[j]*10)-origin[j]==x for z in spec['reserved_specs'] for v in z['polygon_m']):lo=hi=x''')
sub("reserved_count=spec['reserved_count'],index_radius=index_radius)","reserved_count=spec['reserved_count'],reserved_specs=spec['reserved_specs'],index_radius=index_radius)")
insert='''def apply_reserved_court(plan,cv):
 # Explicit single rectangular court support through the existing real geometry contract.
 # Other designated outside polygons remain unbuilt, not inferred from residuals.
 courts=[Polygon(z['polygon_m']) for z in cv.get('reserved_specs',[]) if z.get('use')=='court']
 if not courts:return plan
 if len(courts)!=1 or not courts[0].equals(courts[0].envelope):
  raise Conflict('existing Layout contract supports one explicit rectangular court only')
 plan['court']=list(courts[0].bounds)
 return plan

'''
sub('# Reuse real callback, construction, openings, and independent geometry proof; capture actual complex from solver.',insert+'# Reuse real callback, construction, openings, and independent geometry proof; capture actual complex from solver.')
sub("S=S.replace('attempt=dict(objective=obj,bounds=vals)','attempt=dict(objective=obj,bounds=vals,cell_complex=cv)')","S=S.replace('attempt=dict(objective=obj,bounds=vals)','attempt=dict(objective=obj,bounds=vals,cell_complex=cv)')\nS=S.replace('plan=materialize(p,o,vals,origin,group_of)','plan=materialize(p,o,vals,origin,group_of)'+chr(10)+'   plan=apply_reserved_court(plan,cv)')")
sub("ENV=dict(V.solver_adapter.__globals__);ENV['build']=add_complex","ENV=dict(V.solver_adapter.__globals__);ENV['build']=add_complex;ENV['apply_reserved_court']=apply_reserved_court")
p.write_text(s,encoding='utf8')

