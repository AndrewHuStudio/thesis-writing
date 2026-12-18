"""Recreate the archived plans from the commissions. Never write into either trial."""

from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from zipfile import ZipFile

from experiments.layout10.bench import get, write
from experiments.layout10.test_agent import make
from tools.layout11.search import solve
from tools.layout_geometry.audit import fingerprint

from . import OUT
from .bench import sources, verify


def read_trial(batch, locked):
    root = OUT / batch
    lock = get(root / "freeze.json")
    issued = get(root / "issued.json")
    data = get(root / "inputs.json")
    if lock["files"] != locked or lock["source"] != fingerprint(locked):
        raise ValueError("Source has changed")
    with ZipFile(root / "source.zip") as z:
        if {k: sha256(z.read(k)).hexdigest() for k in z.namelist()} != locked:
            raise ValueError("Snapshot has changed")
    if issued["inputs"] != fingerprint(data) or lock["time"] > issued["time"]:
        raise ValueError("Commission record has changed")
    if batch == "heldout" and make(issued["seed"]) != data:
        raise ValueError("Blind draw not reproducible")
    return [(batch, c, lock["seed"]) for c in data]


def replay(job):
    batch, c, seed = job
    key = c["id"]
    path = OUT / batch / key
    record = get(path / "result.json")
    if get(path / "input.json") != c:
        raise ValueError(f"Different commission in {path}")
    plans = solve(c["project"], c["schedule"], c["required"], seed=seed)
    digests = []
    for i, (plan, option) in enumerate(zip(plans, record["options"], strict=True), 1):
        saved = get(path / f"r{i:02}.json")
        if fingerprint(plan) != fingerprint(saved) or plan["digest"] != option["digest"]:
            raise ValueError(f"Different plan in {path}, rank {i}")
        audit, routes = verify(c, plan)
        if not audit["ok"] or any(
            fingerprint(v) != fingerprint(option[k]) for k, v in audit.items()
        ):
            raise ValueError(f"Audit mismatch in {path}, rank {i}")
        if i == 1 and fingerprint(routes) != fingerprint(get(path / "routes.json")):
            raise ValueError(f"Route mismatch in {path}")
        digests.append(plan["digest"])
    if not digests:
        raise ValueError(f"No plans in {path}")
    print(batch, key, len(digests), flush=True)
    return {"batch": batch, "id": key, "digests": digests}


def main():
    started = datetime.now(UTC).isoformat()
    locked = sources()
    jobs = read_trial("historic", locked) + read_trial("heldout", locked)
    with ProcessPoolExecutor(8) as pool:
        records = list(pool.map(replay, jobs))
    if sources() != locked:
        raise ValueError("Source changed during replay")
    count = sum(len(r["digests"]) for r in records)
    write(
        OUT / "recheck.json",
        {
            "source": fingerprint(locked),
            "started": started,
            "finished": datetime.now(UTC).isoformat(),
            "matched": count,
            "records": records,
        },
    )
    print("Reproduced", len(records), count)


if __name__ == "__main__":
    main()
