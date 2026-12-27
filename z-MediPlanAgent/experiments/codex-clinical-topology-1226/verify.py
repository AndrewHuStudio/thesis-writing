"""Compare the final state with the pre-edit local tree, not with a clean HEAD."""
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
import csv
import json
import platform
import subprocess

from cases import OUT, HERE, replay, data
from prepare import publish
from checkpoints import CP, fingerprint, read
from importlib.metadata import version


def changes():
    initial = read(OUT / "snapshot.json")
    all_files = {Path(k) for k in initial}
    for folder in ("tools", "agents", "core", "layout_engine", "tests"):
        all_files.update(Path(folder).rglob("*.py"))
    all_files.update(HERE.relative_to(Path.cwd()).rglob("*.py"))
    modified = {}
    totals = {}
    for path in sorted(all_files):
        key = path.as_posix()
        before = initial.get(key)
        if before and fingerprint(path) == before["sha256"]:
            continue
        assert not key.startswith("core/")
        old = []
        if before:
            prev = OUT / "before" / (key+".txt")
            assert fingerprint(prev) == before["sha256"]
            old = prev.read_text(encoding="utf-8-sig").splitlines()
        src = path.read_text(encoding="utf-8-sig")
        lines = src.splitlines()
        if path.suffix == ".py":
            assert len(lines) <= 599, key
            compile(src, key, "exec")
        add = remove = 0
        for tag, a,b,c,d in SequenceMatcher(None,old,lines,autojunk=False).get_opcodes():
            if tag != "equal":
                add += d-c
                remove += b-a
                assert not any(x.rstrip() != x for x in lines[c:d]), key
        assert len(lines) - len(old) == add-remove
        modified[key] = dict(before=len(old), lines=len(lines), added=add, removed=remove,
                             net=add-remove, sha256=fingerprint(path))
        cat = {"experiments":"experiment_scripts","tests":"tests","docs":"docs",
               "prompts":"prompts"}.get(path.parts[0],"production")
        totals.setdefault(cat,Counter()).update(dict(files=1, added=add, removed=remove, net=add-remove))
    git = subprocess.run(["git","-c","core.whitespace=cr-at-eol","diff","--check","--",*modified],
                         capture_output=True, text=True, encoding="utf8")
    print("tracked diff check",git.returncode,git.stdout[:600])
    assert not git.returncode
    print("initial",len(initial), "totals",totals)
    return dict(input_files=len(initial), snapshot_sha256=fingerprint(OUT/"snapshot.json"),
                tracked_diff_check="pass", totals=totals, by_file=modified)


def rebuild():
    original = read(CP/"01.json")
    for key, value in original["baselines"].items():
        assert fingerprint(replay.ACCEPTANCE/"codex-cleanup-1226"/key) == value
    result = {}
    for n in (46,80,193):
        ref = original["cases"][str(n)]
        root = replay.ROOTS[n]
        assert fingerprint(root/"project.sqlite3") == ref["database_sha256"]
        frozen, args = replay.source(n)
        assert replay.digest([frozen,args]) == ref["metadata"]["input_sha256"]
        intents = []
        for arm in ("old","new"):
            row = read(HERE/"inputs"/f"{n}-{arm}.json")
            org, params = publish(n, frozen, arm)
            assert row["args"] == params
            intents.append(org["intent"])
            for i in range(2 if n==46 else 1):
                key = f"{n}-{arm}" + (f"-v{i}" if i else "")
                p, d = data(n, i, frozen | {"ground_organization":(1,org)})
                assert replay.digest(d) == replay.digest(read(HERE/"inputs"/(key+"-compiled.json"))), key
                assert replay.digest(p["layout_site"]) == row["variants"][str(i)]["site_hash"]
                assert replay.digest(p["rooms"]) == row["variants"][str(i)]["room_hash"]
                assert p["gross"] == ref["gross"]
                result[key] = dict(compiled_sha256=replay.digest(d),
                                   graph_id=row["variants"][str(i)]["graph_id"],
                                   inputs=row["input_sha256"], original=row["source_hash"],
                                   seed=ref["metadata"]["seed"])
        before,after = intents
        assert {k for k in before.keys() | after.keys() if before.get(k)!=after.get(k)} == {
            "clinical_routes", "binding"}
        print("frozen DB, input hash, paired organizer, full compiled object", n, "OK")
    return result


def verify():
    delta = changes()
    compiled = rebuild()
    rows = list(csv.DictReader((HERE/"rooms.csv").open(encoding="utf-8-sig")))
    assert len(rows) == 319 and sum(bool(x["新局部门号"]) for x in rows) == 13
    assert sum(bool(x["医护组织"]) for x in rows) == 91
    v11 = read(HERE/"v11-check07.json")
    assert v11 == read(HERE/"v11-initial.json")
    tests = (HERE/"regression-08.log").read_text("utf8").splitlines()[-1]
    assert "359 passed, 12 subtests passed" in tests
    local = read(CP/"04.json")
    for pair in local["pairs"].values():
        assert fingerprint(HERE/pair["receipt"]) == pair["sha256"]
    final = read(CP/"08.json")
    status = {}
    for arm in ("old","new"):
        counts = Counter()
        for pair in final["cases"].values():
            row = pair[arm]
            assert row["receipt_sha256"] == fingerprint(replay.ACCEPTANCE/row["receipt"])
            assert not row["plan"]
            counts.update(row["status"])
        assert sum(counts.values()) == 17
        status[arm] = counts
    print("regressions", tests, "v11 exact equality", len(v11["checks"]), "floor",status)
    evidence = {p.relative_to(HERE).as_posix():fingerprint(p)
                for p in HERE.rglob("*") if p.is_file() and p.name not in
                ("09.json","verification.log","REPORT.md") and p.suffix in (".json",".png",".csv",".log")}
    replay.save(CP/"09.json", dict(rebuilt=compiled, unchanged="3 original SQLite files, previous routes, "
                "regression and v11 files, Core sources", regression=tests,
                exceptions=["archive-frozen.log (missing phase1.8 evidence.zip)",
                            "archive-phase19.log (missing phase1.9 README.md)"],
                v11_equal=5, changes=delta, status=status, evidence_sha256=evidence,
                conclusion="No verified full floor. Four local pairs, 13/13 staff legs avoiding waiting after revision.",
                python=platform.python_version(), packages={k:version(k) for k in
                ("ortools","networkx","shapely","pytest","pillow")}))


if __name__ == "__main__":
    verify()
