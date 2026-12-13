"""Paired campaigns for Layout 02E. No writes to the original stores."""
from argparse import ArgumentParser
from dataclasses import asdict
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.store import Store
from core.workspace import TEMP
from experiments.layout02c import copy_db, candidate_receipt
from experiments.layout02e import Network
from experiments.layout02e_use import fit_rooms
from experiments.layout_evidence import C, read, save, formal
from tools.layout_contract import INPUT_FIELDS, prepare_layout_input
from tools.layout_embedding import Search
from tools.layout_geometry.audit import fingerprint


def solve(inp, cfg, bend, mode):
    start = perf_counter()
    trials, candidates = [], []
    for v in range(2):
        net = Network(inp, cfg, bend, v, "U" in mode, "P" in mode)
        net.build()
        remain = start+cfg.seconds-perf_counter()
        if remain < .05:
            break
        plan, rec = net.run(min(cfg.seconds/2, remain))
        trials.append(rec)
        if plan is None:
            continue
        rec["layout"] = plan
        if rec["unplaced"] or rec["holes"]:
            continue
        if "U" in mode:
            plan, fits = fit_rooms(plan, net.types, True)
            rec["fitted"] = sum(map(bool, fits.values()))
            rec["layout"] = plan
            if rec["fitted"] != 3:
                continue
        candidates.append((rec["objective"],v,plan))
    record = dict(strategy=asdict(cfg), bend=bend, mode=mode, attempts=trials,
                  generation_wall_s=perf_counter()-start, input_hash=fingerprint(inp))
    if not candidates:
        impossible = len(trials)==2 and all(x["status"]=="infeasible" for x in trials)
        return None, record | {"status":"restricted_infeasible" if impossible else "no_candidate"}
    _, variant, plan = min(candidates)
    return plan, record | {"status":"feasible", "selected":variant}


def run(args):
    for n in args.cases:
        src = C/("topology-proof" if n==35 else f"optimization-{n}")/f"formal{n}"
        folder = args.root/f"formal{n}"
        folder.mkdir(parents=True, exist_ok=True)
        inp = read(src/"inputs.json")
        digest = fingerprint(inp)
        with TemporaryDirectory(dir=TEMP) as temp:
            scratch = Path(temp)/"source.sqlite3"
            copy_db(src/"source.sqlite3",scratch)
            store = Store(scratch)
            assert prepare_layout_input(store, {k:inp[k] for k in INPUT_FIELDS}) == inp
            diagnosis = formal(src)
            if not (folder/"inputs.json").exists():
                save(folder/"inputs.json",inp)
                save(folder/"preflight.json",diagnosis | {"input_hash":digest})
            assert read(folder/"inputs.json")==inp
            if not diagnosis["planar"]:
                assert n==35 and len(diagnosis["K33"])==4
                continue
            for mode in args.modes:
                for seed in (args.seeds if mode=="PU" else [2029]):
                    for recess in ([0] if n==17 else [0,8]):
                        for arm in ("straight","turn"):
                            dest = folder/f"{arm}{recess}"/mode/str(seed)
                            dest.mkdir(parents=True, exist_ok=False)
                            cfg = Search("compact",args.seconds,seed=seed,workers=8,entry_recess_m=recess)
                            layout, record = solve(inp,cfg,arm=="turn",mode)
                            assert fingerprint(inp)==digest
                            candidate_receipt(dest,store,layout,record)
                            print(n,arm,recess,mode,seed,round(record["generation_wall_s"],2),
                                  [t["status"] for t in record["attempts"]],flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("--cases",nargs="+",type=int,default=[35,17,21])
    parser.add_argument("--modes",nargs="+",choices=("PU","P","U","base"),default=["PU","P","U","base"])
    parser.add_argument("--seconds",type=float,default=30)
    parser.add_argument("--seeds",nargs="+",type=int,default=[2029,2026,2027,2028,2030])
    run(parser.parse_args())
