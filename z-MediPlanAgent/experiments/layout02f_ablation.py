"""Control: apply only the new door operation to old constructed floors."""
from argparse import ArgumentParser
from pathlib import Path
from time import perf_counter
from experiments.layout02f_run import F,SOURCES,checked,read,adjust,fingerprint,materialize


def compare(root):
    for n in [23,63,154]:
        with checked(SOURCES[n]) as (store,inp):
            src = root/str(n)/"control/02B/archive"
            plan = read(src/"floor_layout.json")
            rec = read(src/"result.json")
            rows = {v["id"]:v for v in read(src/"audit.json")["spaces"]}
            start = perf_counter()
            proposal, changes = adjust(plan,rows)
            assert proposal["spaces"]==plan["spaces"]
            dest = root/str(n)/"control/02B-doors/archive"
            dest.mkdir(parents=True,exist_ok=False)
            row = dict(n=n,phase="control",strategy="02B-doors",input_hash=fingerprint(inp),reserved=[],
                       status="adjusted",source=rec["geometry_hash"],generation_s=perf_counter()-start,
                       hubs=rec["hubs"],moved=changes)
            materialize(dest,store,inp,proposal,row)
            print(n,len(changes),row["audit"],row.get("failures"),flush=True)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("root",type=Path,nargs="?",default=F)
    compare(parser.parse_args().root)
