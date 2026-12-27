"""One contracted study per registered run. Keep the structural admission independent."""
import json
from commission import HERE, save
from entry import registered
from trial import trials
from verify import audit_row
from compare import compare, draw


def execute(batch,seed):
    label=f"{batch}/seed{seed}"
    history=json.loads((HERE/"history.json").read_bytes())
    def solve(p,d,ctl,intent):
        rows=trials(p,d,ctl,intent,seed,history)
        for r in rows:
            if not r["errors"]:
                r["audit"]=audit_row(r,p["source_contract"])
                r["errors"]=r["audit"]["errors"]
        save(label+"/attempts.json",rows)
        return dict(errors=[] if any(not x["errors"] for x in rows) else ["no verified candidate"],
                    results=rows,experiment_seed=seed)
    study=registered(label,replacement=solve)
    return study["geometry_trial"]["results"]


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


if __name__=="__main__":
    import sys
    batch=sys.argv[1]
    if not batch.isidentifier() or (HERE/batch).exists():
        raise ValueError("Use a new run label; preserve prior receipts")
    rows=[]
    for seed in (17,18,19):
        rows+=execute(batch,seed)
    delivery(batch,rows)
