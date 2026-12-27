from macro import *
import audit
records={}
for f in sorted(P.glob('v15_*.json')):
 try:
  x=read(f);r=audit.actual(x['geometry_candidates'][0],x);records[f.stem]=r
  audit.draw(r,f.stem)
  print(f.stem,'strict',r['strict'],'gross',round(r['gross'],2),'recess',r['enclosure']['unassigned_m2'],'holes',r['enclosure']['axis_holes'],'other',r['errors'],flush=True)
 except Exception as e: print(f.stem,'error',repr(e),flush=True);records[f.stem]={'exception':repr(e)}
write(P/'actual_audit.json',records)
