from pathlib import Path
import json,math,itertools
from shapely import box,Point,union_all
import unified as U
from layout_engine.concept_grid import anchored
from layout_engine.fit_detail import support_options
from layout_engine.openings import axis
P=Path(__file__).resolve().parent;r=U.read(P/'all_zero_structure_corrected.json')['records'][0];pl=r['review']['plan'];pitch=pl['reference_pitch'];walls={(i,c,*z[1-i::2]) for z in pl['boxes'].values() for i in (0,1) for c in z[i::2]};occ=union_all([box(*z) for z in pl['boxes'].values()]);grid=[axis([v for z in pl['boxes'].values() for v in z[j::2]],pitch) for j in (0,1)]
pts=[(grid[0][3],grid[1][3]),(grid[0][3],grid[1][4])];opts=[support_options(p,walls,pl['doors'],pitch/2) for p in pts];pairs=[(a,b,b[1]-a[1],math.dist(a,b)) for a,b in itertools.product(*opts)];qualified=[z for z in pairs if z[2]>=4.2-1e-6];valid=[z for z in qualified if z[3]<=pitch+.600001];best=min(qualified,key=lambda z:z[3]) if qualified else None
ag=anchored(pl,pitch)[0];p=(ag[0][3],ag[1][4]);anchor_options=support_options(p,walls,pl['doors'],pitch/2)
out=dict(source=r['run'],candidate=r['index'],default_grid=grid,actual_failed_pair=pts,inside=[occ.covers(Point(*p)) for p in pts],reference_distance=math.dist(*pts),wall_support_options=[len(x) for x in opts],total_pairs=len(pairs),min_projection_qualified=len(qualified),max_bay=pitch+.6,valid_pairs=len(valid),nearest_qualified_pair=best,anchored_grid=ag,anchored_failed_post=p,anchored_post_inside=occ.covers(Point(*p)),anchored_wall_options=len(anchor_options))
U.write('support_bottleneck_corrected.json',out);print(out)
