"""Direct sampler and independent comparison for caller-supplied solver inputs."""
import json
from commission import HERE, save
from trial import trials
from verify import audit_row
from compare import compare, draw


def execute(batch,seed,p,d,ctl,intent):
    label=f"{batch}/seed{seed}"
    history=json.loads((HERE/"history.json").read_bytes())
    rows=trials(p,d,ctl,intent,seed,history)
    for r in rows:
        if not r["errors"]:
            r["audit"]=audit_row(r,p["source_contract"])
            r["errors"]=r["audit"]["errors"]
    save(label+"/attempts.json",rows)
    return rows


def delivery(batch, rows):
    from itertools import combinations
    winners=[r for r in rows if not r["errors"]]
    print("audited",[(r["seed"],r["nodes"]) for r in winners],flush=True)
    for r in winners:
        r["label"]=str(r["seed"])
    triple=next((list(rs) for rs in combinations(winners,3) if compare(rs)["passed"]),None)
    selected=triple or winners[:3]
    for i,r in enumerate(selected,1):
        r["label"]=f"局部验证 {i}   /   种子 {r['seed']}"
        save(f"{batch}/{i}/plan.json",r)
        draw(r,HERE/f"{batch}/{i}/plan.png")
    result=compare(selected) if len(selected)>1 else dict(passed=False,pairs=[])
    result.update(passed=bool(triple),audited=[r["seed"] for r in winners],
                  selected=[r["seed"] for r in selected],
                  results=[dict(seed=r["seed"],errors=r["errors"]) for r in rows])
    save(batch+"/comparison.json",result)
    print(result["passed"],result["pairs"],flush=True)
