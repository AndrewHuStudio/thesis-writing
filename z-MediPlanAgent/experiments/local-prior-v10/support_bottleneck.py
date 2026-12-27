from pathlib import Path
import json,math,itertools
from shapely import box,Point,union_all
import unified as U
from layout_engine.concept_grid import anchored
from layout_engine.fit_detail import support_options
P=Path(__file__).resolve().parent;r=U.read(P/'all_zero_structure.json')['records'][0];pl=r['review']['plan'];pitch=pl['reference_pitch'];grid=anchored(pl,pitch)[0];walls={(i,c,*z[1-i::2]) for z in pl['boxes'].values() for i in (0,1) for c in z[i::2]};pts=[(grid[0][0],grid[1][0]),(grid[0][1],grid[1][0])];opts=[support_options(p,walls,pl['doors'],pitch/2) for p in pts];pairs=[(a,b,b[0]-a[0],math.dist(a,b)) for a,b in itertools.product(*opts)];qualified=[z for z in pairs if z[2]>=4.2-1e-6];valid=[z for z in qualified if z[3]<=pitch+.600001];best=min(qualified,key=lambda z:z[3]) if qualified else None
out=dict(source=r['run'],candidate=r['index'],anchored_reference_grid=grid,failed_reference_pair=pts,reference_distance=math.dist(*pts),wall_support_options=[len(x) for x in opts],total_pairs=len(pairs),pairs_projected_at_least_4_2=len(qualified),max_bay=pitch+.6,valid_pairs=len(valid),nearest_valid_projection_pair=best,reason='structural wall support combinations cannot simultaneously meet required minimum projection and maximum physical span; before clear strip constraint')
U.write('support_bottleneck.json',out);print(out)
