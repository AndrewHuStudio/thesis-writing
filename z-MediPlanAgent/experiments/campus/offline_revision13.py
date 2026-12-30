"""Direct SQLite publication race check on an isolated copy."""
import json
from core.store import Store
from tools.group_brief import BRIEF


def save(file, data):
    with file.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def race(db, params, publish):
    # Two independent SQLite connections race the exact validated r1 request.
    # No outcome from this additional clone is presented to the CLI as its own.
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from core.store import StaleState
    wait = Barrier(2)
    writers = [Store(db), Store(db)]

    def attempt(index):
        wait.wait(timeout=10)
        try:
            result = publish(writers[index], "race-"+str(index), **params)
            return result["revision"]
        except StaleState:
            return "stale"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (0, 1)))
    assert set(results)=={2, "stale"}
    assert writers[0].read_revision(BRIEF,3) is None
    save(db.parent/"race.json", dict(mode="offline-store-race", result=results, third_version=False))
