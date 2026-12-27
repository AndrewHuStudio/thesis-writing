"""Frozen 193 contact repro, read-only replay and guard hashes."""
import json
from pathlib import Path
import sys
from hashlib import sha256

ROOT = Path(__file__).resolve().parent
PREV = ROOT.parent / "codex-clinical-topology-1226"
GRAPH = ROOT.parents[2] / "m-MediGraph/experiments/codex-gcn-design-relations-1226"
sys.path[:0] = [str(PREV), str(PREV / "macro")]
from cases import inputs, replay


def save(name, obj):
    dest = ROOT / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, allow_nan=False, indent=2)


def inventory():
    app = ROOT.parents[1]
    sources = [p for d in ("core", "agents", "tools", "tests", "layout_engine", "prompts")
               for p in (app / d).rglob("*") if p.suffix in {".py", ".md"}]
    sources.extend(p for d in (PREV, GRAPH) for p in d.rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts)
    sources.extend(d / "project.sqlite3" for d in replay.ROOTS.values())
    return {p.relative_to(app.parent).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in sorted(sources)}


def reproduce():
    from regions import diagnose
    from geometry_proof import check

    report = {}
    for i in (24, 25):
        old = json.loads((PREV / f"macro/region{i}.json").read_bytes())
        r = diagnose(i)
        for key in ("graph_hash", "options", "contacts", "budget", "seed", "sufficient", "offers"):
            assert r[key] == old[key], key
        assert r["results"]["five_contacts"]["result"]["status"] == "INFEASIBLE"
        assert all("state" in r["results"]["drop_" + k]["result"] for k in r["sufficient"])
        save(f"red/{i}.json", r)
        report[i] = check(i)
    save("checkpoints/02.json", report)
    assert all("state" in json.loads((ROOT / f"red/{i}.json").read_bytes())
               ["results"]["baseline"]["result"] for i in report), "missing regional placements 24/25"


if __name__ == "__main__":
    save("checkpoints/01.json", dict(
        input_sha256=inventory(), reference="clinical-topology/08 new; 05 new for two counterexamples",
        purpose="Independent contract and geometry arms. No model change or geometry targets.",
        outcome="Original five contacts plus all regional obligations, area, openings, posts and roles.",
        limits="Original site, gates, controls, mandatory relations and deterministic budgets. UNKNOWN stays open."))
    reproduce()
