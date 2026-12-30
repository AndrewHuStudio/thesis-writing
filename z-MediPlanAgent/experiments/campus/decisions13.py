"""Offline regression on isolated copies. No calls to a provider or a live task."""

import json, os, shutil, sys
from pathlib import Path
from hashlib import sha256

W = Path("workspace/acceptance/13-1224").resolve()
ROOT = W / "offline-contract"
RUN = W / "reestimate" / "session"
ATTEMPTS = (14, 15, 16, 17, 21, 22, 23, 24)
NETWORK = []


def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "urllib.Request", "http.client.connect"):
        NETWORK.append(event)
        raise PermissionError("network disabled")
    if event == "sqlite3.connect" and str(args[0]) != ":memory:":
        if not Path(args[0]).resolve().is_relative_to(ROOT):
            raise PermissionError("clones only")
    if event == "open" and isinstance(args[0], str) and Path(args[0]).name in {".env", "local.env"}:
        raise PermissionError("no credentials")


if __name__ == "__main__":
    sys.addaudithook(offline)
    os.environ.update(
        MEDIPLAN_BUILDING_EXPERIMENT="brief09",
        MEDIPLAN_HANDOFF_EXPERIMENT="contacts11b",
        MEDIPLAN_ROOM_TARGETS="programme-area/1",
        MEDIPLAN_ACCESS_MODEL="Frequency",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        MEDIPLAN_SCALE_RUN="denied",
    )

from core.store import Store
from core.tools import ToolError
from core.runtime import error_receipt
from agents.brief_design import organize
from tools.group_brief import BRIEF, ORG
from tools.campus_patterns import patterns


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def original(n):
    event = json.loads((RUN / "decisions.jsonl").read_text("utf8").splitlines()[n - 7])
    assert event["n"] == n
    return json.loads(event["actions"][0]["arguments"])


def clone(src, dest, expected):
    assert not dest.exists() and dest.resolve().is_relative_to(ROOT)
    assert not Path(str(src) + "-wal").exists() and digest(src) == expected
    shutil.copyfile(src, dest)
    assert digest(dest) == expected
    return Store(dest)


def submitted():
    # The fourth tool in each sequence was denied before validation.
    work = read(RUN / "inspect.json")
    assert not work["pending_nodes"] and work["status"] == "blocked"
    events = [json.loads(line) for line in (RUN / "events.jsonl").read_text("utf8").splitlines()]
    receipts = [e["receipt"] for e in events if e.get("receipt", {}).get("tool") == "organize_ground_floor"]
    assert len(receipts) == len(ATTEMPTS)
    return {n: x["error"]["code"] for n, x in zip(ATTEMPTS, receipts)}


def attempt(fn, *args, **kwargs):
    try:
        data = fn(*args, **kwargs)
    except ToolError as e:
        return error_receipt(e)
    return {"ok": True, "data": data}


def baseline(folder, store):
    b = store.read([BRIEF])[BRIEF]
    assert b[0] == 2 and not store.read([ORG])[ORG][0]
    recorded = submitted()
    result = {}
    for n in ATTEMPTS:
        rec = dict(actual=recorded[n])
        if n not in (17, 24):
            response = attempt(organize, original(n), store.read, prior=patterns())
            assert not response["ok"] and response["error"]["code"] == recorded[n]
            rec["replay"] = response["error"]
        else:
            assert recorded[n] == "permission_denied"
        result[n] = rec
    save(folder / "baseline.json", result)
    print(recorded)


from tools.decisions13 import check_public
from tools.demand13 import verified
from tools.brief09 import program


def workload():
    # Research transcription of the original assumptions for the capacity rejection check.
    base = original(9)
    first, returns = [72, 54, 54], [28.8, 21.6, 21.6]
    label = "?????13??? r2????????"
    demand = [
        dict(activity=name, first=x, returns=y, per_room_hour=4, utilization=0.9)
        for name, x, y in zip(("内科诊室", "外科诊室", "耳鼻喉科诊室"), first, returns)
    ]
    return base | dict(
        peak_hour=sum(first),
        capacity=dict(basis=label, without_consult=0, demand=demand),
        decision=label,
        assumptions=label,
    )


def check_drafts(store, folder):
    b = store.read([BRIEF])[BRIEF][1]
    checks = {}
    for n in ATTEMPTS:
        x = original(n)["concept"]
        if not all(k in x["structure"] for k in ("bands", "exterior", "depth", "axes", "returns", "routes")):
            checks[n] = "missing fields"
            continue
        rec = attempt(check_public, x, set(b["problem"]["services"]))
        checks[n] = rec.get("error")
        print(n, checks[n] and checks[n]["message"][:174])
    save(folder / "separate.json", checks)
    assert "ret_c" in checks[14]["affected_entities"] and "rt1" in checks[21]["affected_entities"]
    assert "PUB0" in checks[21]["affected_entities"]
    assert not attempt(verified, b)["ok"]
    fail = attempt(program, workload(), store.read, capacity=True)
    assert fail["error"]["code"] == "capacity"
    print(fail["error"]["message"])
    save(folder / "capacity.json", fail)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].isalnum():
        raise SystemExit("Provide a new alphanumeric output folder under offline-contract.")
    folder = ROOT / sys.argv[1]
    folder.mkdir()
    baseline_hashes = read(W / "reestimate/published.json")
    assert all(digest(Path(p)) == h for p, h in baseline_hashes.items())
    store = clone(
        W / "cold/project.sqlite3",
        folder / "actual-copy.sqlite3",
        read(W / "reestimate/proof3/核验.json")["db_sha256"],
    )
    baseline(folder, store)
    check_drafts(store, folder)
    assert not NETWORK
    assert all(digest(Path(p)) == h for p, h in baseline_hashes.items())
    save(folder / "integrity.json", dict(unchanged=len(baseline_hashes), network=NETWORK))
