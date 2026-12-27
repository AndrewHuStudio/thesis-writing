"""Soft scale costs in the same joint clinical CP, never shrinking the brief."""
from contextlib import contextmanager
from unittest.mock import patch
import landing
import joint
from outreach import experiment as outer

channel = joint.channel


def scales(m,r,h,sizes,pitch,mode):
    channel(m,r,h,sizes,pitch,mode)
    # The same unit-scale reference is applied to all prototype rooms.
    # A minimum-axis-area relaxation budgets the receiver network separately.
    costs = []
    for k,(x,y,u,v) in r.items():
        spec = sizes[k]
        if k in (h["patient"],h["staff"]):
            continue
        if spec.get("programme_target"):
            # Only penalize deviation in perimeter from a square of target
            # area. The CP and the independent post audit still enforce bands.
            delta = m.new_int_var(0,10000,"perimeter deviation")
            m.add_abs_equality(delta,u-x+v-y-round(20*spec["programme_target"]**.5+4))
            costs.append(delta)
        else:
            costs.append(u-x+v-y)
    m.minimize(sum(costs))


@contextmanager
def experiment(n):
    with patch.object(joint,"channel",scales),outer(n):
        yield


def compare():
    import corner
    from landing import read193,WORK,replay
    from layout_engine.floor_policy import occupied
    from layout_engine.regional_portfolio import dm
    p,d,groups=read193("net-arm-193")
    trial = __import__("json").loads((WORK/"net-arm-193/study.json").read_bytes())["geometry_trial"]
    part = trial["search"]["events"][0]["position"]["partition"]
    with patch.object(joint,"channel",scales):
        for v in part["local"]:
            key = v["region"]
            if key not in groups:
                continue
            row = groups[key]
            old = row["rows"][0]["result"]["plan"]["boxes"]
            tests = corner.alternatives(p,d["graph"],d["sizes"],row["region"],row["h"],
                                        v["witness"]["seed"],part["local_budget"])
            def area(c):
                return occupied({k:dm(c[k]) for k in old})/100
            print(key,area(old),[(q["cp"]["status"],q["result"]["accepted"],
                 area(q["cp"]["boxes"]) if "boxes" in q["cp"] else None,q["result"]["errors"][:2])
                 for q in tests],flush=True)


if __name__=="__main__":
    compare()
