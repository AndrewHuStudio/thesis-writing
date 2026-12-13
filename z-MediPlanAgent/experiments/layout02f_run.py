"""Run 02F offline with snapshot revalidation, no writes to project stores."""
import argparse
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.store import Store
from core.workspace import ACCEPTANCE, TEMP
from experiments.layout02c import copy_db
from experiments.layout02e_use import network_use
from experiments.layout02f import Program, generate, options
from experiments.layout02f_use import adjust, evaluate
from experiments.layout_evidence import B, C, cases, formal, read, save
from experiments.layout_scale_metrics import design_metrics
from tools.layout_contract import INPUT_FIELDS, prepare_layout_input
from tools.layout_geometry.audit import audit_layout, fingerprint

D = ACCEPTANCE/"layout02d-20261213"
E = ACCEPTANCE/"layout02e-20261213"
F = ACCEPTANCE/"layout02f-20261213"
SOURCES = {23:B/"small",63:B/"departments",154:B/"general",
           17:C/"optimization-17/formal17",21:C/"optimization-21/formal21",35:C/"topology-proof/formal35"}
SEEDS = dict(pilot=[2026], repeat=[2026], main=[2027,2028,2029,2030,2031], control=[None])


@contextmanager
def checked(source):
    with TemporaryDirectory(dir=TEMP) as folder:
        scratch = Path(folder)/"source.sqlite3"
        copy_db(source/"source.sqlite3", scratch)
        store = Store(scratch)
        inp = read(source/"inputs.json")
        assert prepare_layout_input(store, {k:inp[k] for k in INPUT_FIELDS})==inp
        yield store, inp


def controls(n):
    if n in [23,63,154]:
        return {"02B":SOURCES[n]/("shallow_frontage" if n==23 else "compact")}
    if n in [17,21]:
        arm = "turn0" if n==17 else "turn8"
        return {"02C":SOURCES[n]/"compact","02D":D/f"eight/formal{n}/C/2029",
                "02E":E/f"main/formal{n}/{arm}/PU/2029"}
    return {}


def preflight(root):
    root.mkdir(parents=True,exist_ok=True)
    samples = cases()
    assert len(samples["samples"])==110 and not any(x["hashes_differ"] for x in samples["samples"])
    save(root/"samples.json",samples)
    for n,src in SOURCES.items():
        with checked(src) as (_, inp):
            path = root/str(n)
            path.mkdir(exist_ok=True)
            save(path/"inputs.json",inp)
            topo = inp["spatial_topology"]
            a = {v["id"]:v["unit_net_m2"]["value"] for v in inp["design_brief"]["rooms"]}
            rows = {v["id"]:[v["name"],v["semantics"]["type"],a.get(v["room_id"])] for v in topo["instances"]}
            bucket = Counter()
            for _,kind,area in rows.values():
                bucket[kind] += area or 0
            diagnosis = formal(src)
            assert diagnosis["planar"]==(n!=35) and len(rows)==n
            if n==35:
                assert len(diagnosis["K33"])==4
            save(path/"preflight.json",diagnosis | dict(input_hash=fingerprint(inp),targets=rows,
                 areas=bucket,gross=inp["design_brief"]["site"]["target_gross_floor_m2"],
                 relations=Counter(r["kind"] for r in topo["instance_plan"]["relations"])))
            print("preflight",n,sum(bucket.values()),diagnosis["planar"],flush=True)


def materialize(dest,store,inp,layout,rec):
    if layout is None:
        save(dest/"result.json",rec)
        return
    start = perf_counter()
    audit = audit_layout(store,layout)
    rec["audit_s"] = perf_counter()-start
    save(dest/"floor_layout.json",layout)
    save(dest/"audit.json",audit)
    rec.update(audit=audit["status"],geometry_hash=fingerprint(layout),
               metrics=design_metrics(layout,audit,rec["hubs"]))
    if audit["status"]=="passed":
        start = perf_counter()
        usage = evaluate(layout,audit)
        save(dest/"usage.json",usage)
        routes = network_use(layout,audit)
        save(dest/"routes.json",routes)
        rec.update(failures=len(usage["failures"]),blocked=len(routes["blocked"]),
                   use_s=perf_counter()-start)
    save(dest/"result.json",rec)


def run(root,phase,scales):
    for n in scales:
        if n==35 or n in (17,21) and phase!="control":
            continue
        with checked(SOURCES[n]) as (store,inp):
            digest = fingerprint(inp)
            assert read(root/str(n)/"preflight.json")["input_hash"]==digest
            types = {s["id"]:dict(type=s["semantics"]["type"],name=s["name"])
                     for s in inp["spatial_topology"]["instances"]}
            for seed in SEEDS[phase]:
                for mode in controls(n) if phase=="control" else options(Program(inp).n):
                    dest = root/str(n)/phase/mode/str(seed if seed else "archive")
                    if (dest/"result.json").exists():
                        raise FileExistsError(dest)
                    dest.mkdir(parents=True,exist_ok=True)
                    if phase=="control":
                        src = controls(n)[mode]
                        layout = read(src/"floor_layout.json")
                        assert read(src/"audit.json")["layout"]["sha256"]==fingerprint(layout)
                        assert all(layout[k]==inp[k] for k in INPUT_FIELDS)
                        old = read(src/"result.json")
                        rec = dict(status="archived", strategy=mode, source=src.relative_to(ACCEPTANCE).as_posix(),
                                   generation_s=old.get("generation_wall_s"), original=old["strategy"],
                                   hubs=old.get("primary_ids",[]),reserved=[])
                    else:
                        start, cpu = perf_counter(),process_time()
                        layout,rec = generate(inp,mode,seed)
                        if layout:
                            layout, rec["moved"] = adjust(layout,types)
                        rec.update(generation_s=perf_counter()-start,cpu_s=process_time()-cpu)
                    assert digest==fingerprint(inp)
                    rec.update(n=n,input_hash=digest,phase=phase)
                    materialize(dest,store,inp,layout,rec)
                    if phase=="repeat":
                        prior = read(root/str(n)/"pilot"/mode/str(seed)/"result.json")
                        assert prior["geometry_hash"]==rec["geometry_hash"]
                    print(phase,n,mode,seed,rec.get("audit"),rec.get("failures"),rec.get("blocked"),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase",choices=["prepare",*SEEDS])
    parser.add_argument("--root",type=Path,default=F)
    parser.add_argument("--cases",type=int,nargs="+",default=list(SOURCES))
    args = parser.parse_args()
    if args.phase=="prepare":
        preflight(args.root)
    else:
        run(args.root,args.phase,args.cases)
