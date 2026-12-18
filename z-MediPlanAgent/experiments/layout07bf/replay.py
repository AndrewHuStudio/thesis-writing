"""Verify frozen source bytes and replay the exact holdouts after the import-collision fix."""

from concurrent.futures import ProcessPoolExecutor, as_completed
from hashlib import sha256
from zipfile import ZipFile
import sys
from . import SOURCE
from .holdout import construct, snapshot, STRATA
from .paired import STRATA as SECOND, digest
from .run import ROOT, get, write, fingerprint, experiment
from .relay import commission_trial

CHANGED = "tools/layout07/__init__.py"


def check_history():
    with ZipFile(ROOT / "frozen.zip") as z:
        for key, prefix, groups, files in (
            ("blind", "U", STRATA, snapshot()),
            ("paired", "V", SECOND, digest()),
        ):
            sub = ROOT / key
            lock = get(sub / "lock.json")
            seed = get(sub / "seeds.json")
            inputs = get(sub / "inputs.json")
            assert fingerprint(lock["files"]) == lock["source"]
            assert {n: sha256(z.read(n)).hexdigest() for n in lock["files"]} == lock["files"]
            assert set(lock["files"]) == set(files)
            assert {k for k, h in files.items() if h != lock["files"][k]} == {CHANGED}
            original = z.read(CHANGED).decode("utf-8").replace("\r\n", "\n")
            expected = original.replace(
                "import search, improve", "import search as search_single_entry, improve"
            )
            expected = expected.replace("pool, context = search(", "pool, context = search_single_entry(")
            assert expected == (SOURCE / CHANGED).read_text("utf8")
            assert lock["created"] < seed["sampled"] and len(inputs) == len(groups)
            for j, s in enumerate(groups, 1):
                name = f"{prefix}{j:02}"
                assert (
                    fingerprint(inputs[name])
                    == seed["hashes"][name]
                    == fingerprint(construct(seed["seed"] + str(j), s))
                )


def compare_case(job):
    dest, key = job
    old = ROOT / key
    new = dest / key
    c = get(old / "input.json")
    if not new.exists():
        if "relay" in key:
            commission_trial((new.parent.relative_to(ROOT), new.name, c))
        else:
            experiment(new, c)
    assert get(new / "input.json") == c
    original = get(old / "options.json")
    again = get(new / "options.json")
    for z in (original, again):
        z["journal"].pop("elapsed_s", None)
    assert original == again, key
    issues = get(old / "result.json")["issues"]
    assert get(new / "result.json")["issues"] == issues
    proofs = []
    for z in issues:
        name = "r%02d.json" % z["revision"]
        before = get(old / name)
        after = get(new / name)
        for h in ("assessment_sha256", "geometry_sha256", "service_sha256"):
            assert after["proof"][h] == before["proof"][h]
        assert before["flow_sha256"] == after["flow_sha256"]
        assert before["metrics"] == after["metrics"]
        proofs.append(
            {k: after["proof"][k] for k in ("assessment_sha256", "geometry_sha256", "service_sha256")}
            | dict(flow_sha256=after["flow_sha256"], revision=z["revision"])
        )
    return key, dict(
        options=fingerprint(again), attempts=len(again["journal"]["attempts"]), receipts=proofs
    )


if __name__ == "__main__":
    dest = ROOT / sys.argv[1]
    dest.mkdir(exist_ok=True)
    check_history()
    keys = [
        str(p.parent.relative_to(ROOT).as_posix())
        for group in ("paired/standard", "paired/relay", "blind")
        for p in sorted((ROOT / group).glob("*/input.json"), reverse=True)
    ]
    results = {}
    with ProcessPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(compare_case, (dest, key)) for key in keys]
        for f in as_completed(futures):
            key, m = f.result()
            results[key] = m
            write(dest / "matches.json", results)
            print("match", key, len(m["receipts"]), flush=True)
    assert len(results) == 26
    print(sum(len(v["receipts"]) for v in results.values()), "matched")
    check_history()
