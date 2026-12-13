"""Post hoc trade-off study. Try exact net-area loss and reserve common dual-door frontage."""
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
from tools.layout_embedding import Search
from tools.layout_geometry.audit import fingerprint


def refine(cut):
    m, losses = cut.model, []
    vertical = cut.variant >= 4
    for key, room in cut.r.items():
        value = cut.amount.get(cut.info[key]["room_id"])
        if value is not None:
            rows = [(w, h, abs(w*h-round(value*4))) for w, h, _ in cut.domain[key]]
            loss = m.new_int_var(0, max(d for _, _, d in rows), "area_quarters")
            m.add_allowed_assignments([room.width, room.height, loss], rows)
            losses.append(loss)
        if cut.types[key] != "consultation":
            continue
        # Half-metre grid. Keep one common 1.5 m slot on the same end at both faces.
        def interval(r):
            return (r.y, r.top) if vertical else (r.x, r.right)

        u, v = interval(room)
        m.add(v-u >= 6)
        m.add((room.width if vertical else room.height) >= 10)
        low = m.new_bool_var("access_end")
        for peer in cut.graph[key]:
            a, b = interval(cut.r[peer])
            m.add(a <= u).only_enforce_if(low)
            m.add(b >= u+3).only_enforce_if(low)
            m.add(a <= v-3).only_enforce_if(low.Not())
            m.add(b >= v).only_enforce_if(low.Not())
    m.minimize(sum(cut.cost) + 20*sum(losses))


def main(root):
    results = []
    for n in (17, 21):
        src = C / f"optimization-{n}/formal{n}"
        dest = root / "budget" / f"formal{n}"
        dest.mkdir(parents=True, exist_ok=False)
        with TemporaryDirectory(dir=TEMP) as tmp:
            db = Path(tmp)/"copy.sqlite3"
            copy_db(src/"source.sqlite3", db)
            store = Store(db)
            inp = read(src/"inputs.json")
            digest = fingerprint(inp)
            assert digest == read(root/f"eight/formal{n}/C/preflight.json")["input_hash"]
            config = Search("compact", 30, seed=2029, workers=8)
            layout, rec = timed(lambda: partition(inp, "C", config, refine=refine))
            assert fingerprint(inp) == digest
            rec.update(strategy=asdict(config), method="C_area_and_opening", input_hash=digest)
            candidate_receipt(dest, store, layout, rec)
            row = score(dest, store, root, True)
            print(row, flush=True)
            results.append(row)
            save(root/"budget/results.json", results)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
