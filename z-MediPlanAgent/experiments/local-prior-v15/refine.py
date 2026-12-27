from pathlib import Path
p=Path(__file__).resolve().parent
src=(p/'solve.py').read_text(encoding='utf-8-sig')
src=src.replace("data=read(OLD/(name+'.json'));base=data['geometry_candidates'][0];o=read(OLD/'actual_audit.json');old=o[name+('_attempt2' if kind=='branch' else '_attempt1')]","data=read(P/'v15_branch_55_35.json');base=data['geometry_candidates'][0];old=audit.actual(base,data)")
src=src.replace("# Actual occupancy, exact exclusivity.", """# Exact measured building recess feedback: at least 2 actual program cells (not extra circulation) enter each old recess domain.
 for recess in old['enclosure']['voids']:
  poly=Polygon(recess['outline']);target=[c for c in GRID if poly.covers(Point((M.geomcell(c)[0]+M.geomcell(c)[2])/2,(M.geomcell(c)[1]+M.geomcell(c)[3])/2))]
  terms=[q for c in target for q in occ.get(c,[])]
  print('RECESS CUT',target,len(terms),flush=True)
  if terms:m.add(sum(terms)>=min(2,len(target)))
 # Actual occupancy, exact exclusivity.""")
ns=dict(__name__='__main__',__file__=str(p/'solve.py'));exec(compile(src,'<exact-recess-local-neighbourhood>','exec'),ns)
