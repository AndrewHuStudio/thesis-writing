from pathlib import Path
p=Path(__file__).resolve().parent
src=(p/'audit.py').read_text(encoding='utf-8-sig')
src=src.replace("if k=='service_hub':return u+'/service_hub',None","if k in ('service_hub','service_hub_alt'):return u+'/'+k,None")
src=src.replace("else 'public' if k==v['hub'] else 'room'","else 'public' if k==v['hub'] or k=='service_hub_alt' else 'room'")
src=src.replace("contacts.append(dict(a=a,b=b,kind='door',width=1.1,role=role))","contacts.append(dict(a=a,b=b,kind='open' if r['a']=='service_hub_alt' else 'door',width=2.4 if r['a']=='service_hub_alt' else 1.1,role=role))")
(p/'audit_multi.py').write_text(src,encoding='utf8')
src=(p/'expand.py').read_text(encoding='utf-8-sig')
# outer caller modifies original solve source through refine and expand wrappers.
src=src.replace("ns=dict(__name__","src=src.replace('import audit','import audit_multi as audit').replace('space=.55+.24','space=(1.2 if e[\'a\']==\'service_hub_alt\' else .55)+.24').replace('>=.81-1e-7','>=(1.46 if e[\'a\']==\'service_hub_alt\' else .81)-1e-7')\nns=dict(__name__")
# simpler execute expanded source explicitly to avoid nested wrapper transformation ambiguity
base=(p/'solve.py').read_text(encoding='utf-8-sig')
base=base.replace("data=read(OLD/(name+'.json'));base=data['geometry_candidates'][0];o=read(OLD/'actual_audit.json');old=o[name+('_attempt2' if kind=='branch' else '_attempt1')]","data=read(P/'v15_branch_55_35.json');base=data['geometry_candidates'][0];old=audit.actual(base,data)")
base=base.replace('import audit','import audit_multi as audit').replace('space=.55+.24',"space=(1.2 if e['a']=='service_hub_alt' else .55)+.24").replace('>=.81-1e-7',">=(1.46 if e['a']=='service_hub_alt' else .81)-1e-7")
base=base.replace("if k in ('S','B'):","if k=='S':").replace('num_search_workers=8','num_search_workers=4')
base=base.replace("# Actual occupancy, exact exclusivity.","""# Eliminate known deep recess by genuine room footprint, independent original geometric check.
 for recess in old['enclosure']['voids']:
  poly=Polygon(recess['outline']);target=[c for c in GRID if poly.covers(Point((M.geomcell(c)[0]+M.geomcell(c)[2])/2,(M.geomcell(c)[1]+M.geomcell(c)[3])/2))]
  terms=[q for c in target for q in occ.get(c,[])]
  print('RECESS CUT',target,len(terms),flush=True)
  if terms:m.add(sum(terms)>=min(2,len(target)))
 # Actual occupancy, exact exclusivity.""")
ns=dict(__name__='__main__',__file__=str(p/'solve.py'));exec(compile(base,'<multi-node-tech-envelope>','exec'),ns)
