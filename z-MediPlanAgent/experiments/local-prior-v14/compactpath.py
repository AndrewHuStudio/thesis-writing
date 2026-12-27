"""Localization: same compact physical candidates; exterior connectivity ablation, independent strict audit remains."""
from pathlib import Path
import sys
P=Path(__file__).resolve().parent
src=(P/'connected_stage.py').read_text(encoding='utf-8-sig')
src=src.replace("add_connected(m,public,court,occ);m.minimize(sum(cost))","m.minimize(sum(cost))").replace("sm.add(sum(rv.values())<=limit);add_connected(sm,used,court,soc,rv);sm.minimize","sm.add(sum(rv.values())<=limit);sm.minimize")
src=src.replace("f'connected_{kind}_{seed}.json'","f'compactpath_{kind}_{seed}.json'")
src=src.replace('max_time_in_seconds=45','max_time_in_seconds=25').replace('max_time_in_seconds=35','max_time_in_seconds=20')
ns=dict(__name__='__main__',__file__=str(P/'connected_stage.py'));exec(compile(src,'<connectivity-localization>','exec'),ns)
