"""Separate 02E tests for per-arm minima, total caps and an end consultation room."""
from dataclasses import asdict
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.workspace import TEMP
from core.store import Store
from experiments.layout02c import candidate_receipt, copy_db
from experiments.layout02e import Network
from experiments.layout02e_use import fit_rooms
from experiments.layout_evidence import C, read
from tools.layout_embedding import Search
from tools.layout_geometry.audit import fingerprint


class EndRoom(Network):
    def divide(self, front, keys, vertical=False):
        if front == self.front:
            # Preserve the three exams and two treatments, changing only their order.
            last = next(k for k in reversed(keys) if self.types[k]=="consultation")
            keys.append(keys.pop(keys.index(last)))
        super().divide(front,keys,vertical)


def experiment(inp, cfg, turn, mode):
    start = perf_counter()
    attempts, choices = [], []
    for v in range(2):
        generator = EndRoom if mode == "end" else Network
        model = generator(inp,cfg,turn,v,True,True)
        model.build()
        traffic = sum(model.cells[k] for k,t in model.types.items() if t=="corridor")
        if mode == "minimum":
            model.model.minimize(model.cells[model.rear])
        elif mode == "cap":
            model.model.add(traffic <= 4*(99 if model.small else 90))
        remaining = cfg.seconds-(perf_counter()-start)
        if remaining < .05:
            break
        layout, record = model.run(min(remaining,cfg.seconds/2))
        attempts.append(record)
        if layout is not None:
            plan, fits = fit_rooms(layout,model.types,True)
            record["layout"] = plan
            record["fitted"] = sum(map(bool,fits.values()))
            if record["fitted"]==3 and not record["unplaced"] and not record["holes"]:
                choices.append((record["objective"],v,plan))
    info = dict(strategy=asdict(cfg), input_hash=fingerprint(inp), mode=mode, bend=turn, attempts=attempts,
                generation_wall_s=perf_counter()-start)
    if mode == "minimum":
        bounds = [v["bound"]/4 for v in attempts if v["status"] in ("optimal","feasible")]
        proved = len(attempts)==2 and all(v["status"] in ("optimal","infeasible") for v in attempts)
        info.update(work_minimum_m2=min(bounds) if bounds and proved else None,
                    proved=proved)
    if not choices:
        no = len(attempts)==2 and all(v["status"]=="infeasible" for v in attempts)
        return None, info | dict(status="restricted_infeasible" if no else "no_candidate")
    _, ix, plan = min(choices)
    return plan, info | dict(selected=ix,status="feasible")


def run(root):
    for n in (17,21):
        src = C/f"optimization-{n}/formal{n}"
        inp = read(src/"inputs.json")
        assert read(root/f"main/formal{n}/inputs.json") == inp
        with TemporaryDirectory(dir=TEMP) as temp:
            db = Path(temp)/"source.sqlite3"
            copy_db(src/"source.sqlite3",db)
            store = Store(db)
            for mode in ("minimum","cap","end"):
                for recess in ([0] if n==17 else [0,8]):
                    for name in ("straight","turn"):
                        cfg = Search("compact",30,workers=8,seed=2029,entry_recess_m=recess)
                        dest = root/f"checks/formal{n}/{name}{recess}/{mode}/2029"
                        dest.mkdir(parents=True,exist_ok=False)
                        layout, info = experiment(inp,cfg,name=="turn",mode)
                        candidate_receipt(dest,store,layout,info)
                        print(n,name,recess,mode,info.get("work_minimum_m2"),flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
