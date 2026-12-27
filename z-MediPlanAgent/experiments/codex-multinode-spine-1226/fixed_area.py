"""Necessary cut for one receipt, then free all host dimensions on the actual parcel."""
import json
import sys
from services import from_registered
from grow import project, record
from allocate import guard_for
from landing import WORK, replay


def run(tag,label):
    p,d,groups,prev=from_registered(tag)
    s=json.loads((WORK/tag/'study.json').read_bytes())
    macro=s['geometry_trial']['search']['events'][0]['position']['partition']['joint_macro']
    audit=macro["frontage_demands"]
    allowance=audit["available_axis_dm2"]
    limits=guard_for(audit["bounds_dm"],allowance)
    fixed={k:v for k,v in prev["placement"]["state"].items() if k in prev["selected"]}
    original={k:(r[2]-r[0])*(r[3]-r[1]) for k,r in prev["placement"]["state"].items()
              if k in audit["bounds_dm"]}
    out=WORK/label
    out.mkdir(exist_ok=False)
    metrics=dict(axes_dm2=original,available_dm2=allowance,excess_dm2=sum(original.values())-allowance,
                 missing=sorted(set(audit["bounds_dm"])-original.keys()),scope="fixed inventory only")
    print(metrics,flush=True)
    replay.save(out/"axis.json",metrics)
    for i,include in enumerate((True,False)):
        q=project(p,d,groups,prev|dict(placement=dict(state=fixed)),counters=include,
                  fix=True,budget=1.1,pressure=limits)
        record(out,i,q)


if __name__=="__main__":
    run(*sys.argv[1:])
