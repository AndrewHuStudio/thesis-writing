"""Verify raw receipts; make the compact published experiment table."""

from collections import Counter
from datetime import datetime
from experiments.phase19.records import events, read
from .archive import HOME, frozen, digest
from .analysis import original


def costs(stage):
    usage = read(stage / "timing.json")
    assert not usage["missing"]
    return {k: round(v, 3) for k, v in usage.items() if k not in ("missing", "exit")}


def ledger():
    result = []
    for log in sorted(HOME.glob("C*/timing.json")):
        s = log.parent
        cfg = read(s / "run.json")
        assert cfg["goal"] == read(HOME / "C01/run.json")["goal"]
        actual = read(s / "result.json") if (s / "result.json").stat().st_size else {}
        timeline = events(s)
        assert not any(t.get("agent") == "reviewer" for t in timeline)
        tools = [t for t in timeline if t["kind"] == "tool_result" and t["receipt"]["ok"]]
        roles = Counter(t["agent"] for t in tools)
        if (s / "original.json").exists():
            assert set(roles) == {"lead", "analyst", "topology", "layout"}
            assert actual["delivery"]["current"] and actual["status"] == "completed"
        result.append(
            dict(
                label=s.name,
                commit=cfg["commit"][:8],
                status=actual.get("status", "no_output"),
                archived=(s / "original.json").exists(),
                roles=dict(roles),
                **costs(s),
            )
        )
    return result


def selections():
    manifest = read(HOME / "freeze.json")
    result = []
    for k, files in manifest["files"].items():
        assert frozen(k) == files
        s = HOME / k / "review"
        assert datetime.fromisoformat(read(s / "run.json")["start"]) > datetime.fromisoformat(
            manifest["time"]
        )
        assert {e["agent"] for e in events(s) if e["kind"] == "tool_result"} == {"reviewer"}
        case = original(k)
        audit = read(s / "audit.json")
        assert audit["check"] == case["check"]
        case["record"]["audit"] = dict(
            **costs(s), event_hash=digest(s / "events.jsonl"), owner=audit["owner"], status=audit["outcome"]
        )
        result.append(case["record"])
    return dict(freeze=manifest["time"], designs=result, runs=ledger())


if __name__ == "__main__":
    for row in ledger():
        print(row)
