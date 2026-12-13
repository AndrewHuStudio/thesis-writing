"""Separate 2 by 2 sensitivity check for the service end of the 21-instance plan."""
from dataclasses import asdict
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.store import Store
from core.workspace import TEMP
from experiments.layout02c import copy_db, candidate_receipt, timed
from experiments.layout02d_partition import partition
from experiments.layout02d_use import score
from experiments.layout_evidence import C, read, save
from tools.layout_contract import INPUT_FIELDS, prepare_layout_input
from tools.layout_embedding import Search
from tools.layout_geometry.audit import fingerprint


def far_end(cut):
    """Require the transfer door midpoint in the quarter opposite the exit."""
    m = cut.model
    buffer = cut.one("waste_handling")
    waste, = set(cut.graph[buffer]) - {cut.rear}
    a, b = cut.r[buffer], cut.r[waste]
    lo, hi = [m.new_int_var(0, cut.w, k) for k in ("shared_left", "shared_right")]
    m.add_max_equality(lo, [a.x, b.x])
    m.add_min_equality(hi, [a.right, b.right])
    m.add(2*(lo+hi-2*b.x) <= b.width)
    m.add(b.width >= b.height)


def main(root, guard=False):
    src = C / "optimization-21/formal21"
    folder = root / ("guard" if guard else "return")
    folder.mkdir(parents=True, exist_ok=False)
    rows = []
    with TemporaryDirectory(dir=TEMP) as tmp:
        db = Path(tmp)/"copy.sqlite3"
        copy_db(src/"source.sqlite3", db)
        store = Store(db)
        inp = read(src/"inputs.json")
        assert prepare_layout_input(store, {k: inp[k] for k in INPUT_FIELDS}) == inp
        digest = fingerprint(inp)
        for recess in (0, 8):
            for form in (("fold",) if guard else ("straight", "fold")):
                config = Search("compact", 30, seed=2029, workers=8, entry_recess_m=recess)
                dest = folder / f"{form}{recess}"
                dest.mkdir()
                layout, rec = timed(lambda: partition(inp, "C", config, fold=form == "fold",
                                                      refine=far_end if guard else None))
                assert fingerprint(inp) == digest
                rec.update(strategy=asdict(config), method="C", form=form, input_hash=digest)
                if guard:
                    rec["transfer_entry_quarter"] = True
                candidate_receipt(dest, store, layout, rec)
                row = score(dest, store, root, True)
                print(row, flush=True)
                rows.append(row)
                save(folder/"results.json", rows)


if __name__ == "__main__":
    main(Path(sys.argv[1]), "--guard" in sys.argv[2:])
