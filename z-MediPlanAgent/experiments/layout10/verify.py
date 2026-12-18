"""Read-only archive checks. Optionally regenerate an entire final batch without a model call."""

import json
from concurrent.futures import ProcessPoolExecutor
from csv import DictReader
from hashlib import sha256
from sys import argv
from zipfile import ZipFile

from tools.layout10.search import solve
from tools.layout_geometry.audit import fingerprint

from . import DOC
from .audit_site import check
from .bench import freeze
from .test_agent import live, make


def run(item):
    commission, record = item
    plans = solve(commission["project"], commission["schedule"], commission["required"])
    assert [p["digest"] for p in plans] == [r["digest"] for r in record["options"]], commission["id"]
    assert all(check(commission, p) == r["client"] for p, r in zip(plans, record["options"], strict=True))
    return len(plans)


def verify(batch=None):
    with ZipFile(DOC / "evidence.zip") as z:

        def load(name):
            return json.loads(z.read(name))

        for b in ["history", "blind", "known", "repair", "fresh"]:
            lock = load(b + "/lock.json")
            assert fingerprint(lock["files"]) == lock["source"]
            seed = load(b + "/seed.json")
            cases = load(b + "/inputs.json")
            assert fingerprint(cases) == seed["inputs"]
            if seed["seed"]:
                assert make(seed["seed"]) == cases
            if b in ("known", "repair", "fresh"):
                assert freeze() == lock["files"]
            if b == batch:
                jobs = [(c, load(b + "/" + c["id"] + "/result.json")) for c in cases]
                with ProcessPoolExecutor(4) as pool:
                    print(batch, len(cases), sum(pool.map(run, jobs)), "matched")
        primary = load("live/matrix/inputs.json")
        assert live(primary["seed"]) == primary["cases"]
        joint = load("confirm/inputs.json")
        assert [c for c in live(joint["seed"]) if c["id"] in {p["id"] for p in joint["cases"]}] == joint[
            "cases"
        ]
        assert joint["source"] == load("blind/lock.json")["source"]
        assert not z.testzip()
    with ZipFile(DOC / "CAD.zip") as a, ZipFile(DOC / "refined.zip") as z:
        assert not a.testzip() and not z.testzip()
        with (DOC / "coordinated.csv").open(encoding="utf-8-sig") as f:
            rows = list(DictReader(f))
        assert len({r["sheet"] for r in rows}) == len(rows) == 73
        for row in rows:
            code = row["sheet"]
            for archive, k in [(a, "original"), (z, "reviewed")]:
                p = json.loads(archive.read("geometry/" + code + ".json"))
                assert p.pop("digest") == row[k] == fingerprint(p)
            assert sha256(z.read(code + ".dxf")).hexdigest() == row["sha256_dxf"]
            assert sum(map(len, json.loads(z.read("routes/" + code + ".json")).values())) == int(row["paths"])
    manifest = (DOC / "SHA256SUMS").read_text(encoding="utf8")
    for line in manifest.splitlines():
        h, name = line.split("  ", 1)
        assert sha256((DOC / name).read_bytes()).hexdigest() == h, name
    print("Verified all inputs, final solver hashes, packaged plans, file hashes and archive CRCs")


if __name__ == "__main__":
    if argv[1:] and argv[1:] not in (["known"], ["repair"], ["fresh"]):
        raise ValueError("Expected known, repair, fresh or no argument")
    verify(argv[1] if len(argv) > 1 else None)
