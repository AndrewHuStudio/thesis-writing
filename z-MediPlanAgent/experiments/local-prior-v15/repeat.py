from pathlib import Path
p=Path(__file__).resolve().parent
src=(p/'pair_exact.py').read_text(encoding='utf-8-sig')
src=src.replace("out=[]","out=[];seen=set();passed=0")
src=src.replace("for i,(missing,_,q,a,b) in enumerate(ranked[:25]):","for i,(missing,_,q,a,b) in enumerate(ranked[:150]):\n geom=tuple(sorted(tuple(round(z,4) for z in r) for v in (a,b) for r in M.room_rect(v['variant'],v['x'],v['y']).values()))\n if geom in seen:continue\n seen.add(geom)")
src=src.replace("f'v15_pair_{i:02}'","f'v15_repeat_{i:02}'").replace("if res['strict']:break","if res['strict']:passed+=1\n if len(out)>=12 or passed>=3:break").replace("pair_evidence.json","pair_repeat_evidence.json")
ns=dict(__name__='__main__',__file__=str(p/'pair_exact.py'));exec(compile(src,'<distinct-two-unit-geometry-repeatability>','exec'),ns)
