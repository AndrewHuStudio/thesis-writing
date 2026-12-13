"""Run matched offline 02D trials from the archived, pinned input snapshots."""
import argparse
from dataclasses import asdict
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.store import Store
from core.workspace import TEMP
from experiments.layout02c import copy_db, candidate_receipt, timed, write_json
from experiments.layout_evidence import C, formal, read
from tools.layout_contract import INPUT_FIELDS, prepare_layout_input
from tools.layout_embedding import Search, solve_embedding
from tools.layout_geometry.audit import fingerprint


def trial(method, inp, store, request, config):
    if method == "A":
        return solve_embedding(store, request, config)
    from experiments.layout02d_partition import partition
    return partition(inp, method, config)


def run(args):
    for n in args.cases:
        src = C / ("topology-proof" if n == 35 else f"optimization-{n}") / f"formal{n}"
        folder = args.output / f"formal{n}" / args.method
        folder.mkdir(parents=True, exist_ok=False)
        with TemporaryDirectory(dir=TEMP) as tmp:
            db = Path(tmp) / "input.sqlite3"
            copy_db(src / "source.sqlite3", db)
            store = Store(db)
            original = read(src / "inputs.json")
            request = {k: original[k] for k in INPUT_FIELDS}
            prepared = prepare_layout_input(store, request)
            if prepared != original:
                raise ValueError("Archive no longer matches its formal input")
            write_json(folder / "inputs.json", prepared)
            diagnosis = formal(src)
            digest = fingerprint(prepared)
            write_json(folder / "preflight.json", diagnosis | {"input_hash": digest})
            if not diagnosis["planar"]:
                print(n, "nonplanar", len(diagnosis["K33"]), flush=True)
                continue
            for seed in args.seeds:
                config = Search("compact", args.seconds, seed=seed, workers=args.workers)
                dest = folder / str(seed)
                dest.mkdir()
                layout, rec = timed(lambda: trial(args.method, prepared, store, request, config))
                if fingerprint(prepared) != digest:
                    raise ValueError("Input mutation")
                rec.update(method=args.method, strategy=asdict(config), input_hash=digest)
                candidate_receipt(dest, store, layout, rec)
                for trace in rec.get("attempts", []):
                    if "layout" not in trace:
                        continue
                    branch = dest / f"v{trace['variant']}"
                    branch.mkdir()
                    details = {k: v for k, v in trace.items() if k != "layout"}
                    details.update(strategy=asdict(config), input_hash=digest, generation_wall_s=trace["wall_s"])
                    candidate_receipt(branch, store, trace["layout"], details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("method", choices=("A", "B", "C"))
    parser.add_argument("--cases", nargs="+", type=int, default=[35, 17, 21])
    parser.add_argument("--seeds", nargs="+", type=int, default=list(range(2026, 2031)))
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--seconds", type=float, default=30)
    run(parser.parse_args())
