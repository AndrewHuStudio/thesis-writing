"""Bounded samples inside the registered study tool. The enclosing delivery stays blocked."""
from random import Random
from time import perf_counter

from layout_engine.floor_check import passage_errors
from layout_engine.concept_grid import review_with_grid
from layout_engine.packing import Conflict
from embed import solve_positions
from relations import sample


def trials(p,d,ctl,intent,seed,history,count=4):
    # Partition the registered two global turns. No retries on budget exhaustion.
    rows=[]
    for i in range(count):
        start=perf_counter()
        s=seed+1009*i
        g,sizes=sample(p,d,intent,Random(s))
        pos,events=solve_positions(p,g,sizes,s,ctl["global"]*ctl["rounds"]/count,history)
        row=dict(seed=s,nodes=len(sizes),graph=g,sizes=sizes,events=events,
                 rooms=p["source_contract"]["rooms"],source=intent["contract"],binding=intent["binding"])
        if pos:
            try:
                q=review_with_grid(p,g,sizes,pos,ctl["pitch"],s)
                row.update(q)
                if not row["errors"]:
                    row["errors"].extend(passage_errors(q["plan"],g,sizes))
            except Conflict as exc:
                row.update(errors=[str(exc)])
        else:
            row["errors"]=["embedding"]
        row["seconds"]=round(perf_counter()-start,3)
        rows.append(row)
        print(s,len(sizes),[(t["status"],t.get("gaps"),round(t["time"],3)) for t in events],
              row["errors"][:4],row["seconds"],flush=True)
    return rows
