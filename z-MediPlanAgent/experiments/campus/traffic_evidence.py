"""Read-only accounting. Failed tasks and non-deliveries must remain visible."""

from collections import Counter
import json
import sys
from core.workspace import ACCEPTANCE
from tools.traffic_sections import issues
from .run import frozen
from .traffic_recheck import ReadOnly
from layout_engine.validation import fingerprint


def account(name):
    root = ACCEPTANCE / "sites-1223" / name
    result = json.loads((root / "M.result").read_bytes())
    extension = root / "M.resume.result"
    continuation = (
        json.loads(extension.read_bytes()) if extension.exists() and extension.stat().st_size else None
    )
    run = json.loads((root / "M.run").read_bytes())
    if run["input"] != fingerprint(frozen("M")):
        raise ValueError("M input drift")
    store = ReadOnly(root / "M.sqlite3")
    with store.connection() as con:
        keys = {
            k: (n, json.loads(v))
            for k, n, v in con.execute(
                "select key,revision,value from project_state where key not like '_core%'"
            )
        }
        if keys["project"][1] != frozen("M"):
            raise ValueError("M differs")
    reports = []
    counts = Counter()
    reasons = []
    lines = (root / "M.events").read_text(encoding="utf8").splitlines()
    if continuation:
        lines += (root / "M.resume.events").read_text(encoding="utf8").splitlines()
    for line in lines:
        event = json.loads(line)
        if event.get("kind") == "model_failed":
            reasons.append([event["agent"], "model_failed", event.get("message", "")[:140]])
        if event.get("kind") != "tool_result":
            continue
        r = event["receipt"]
        counts[(r["tool"], r["ok"])] += 1
        if not r["ok"]:
            error = r["error"]
            reasons.append([r["tool"], error.get("code"), error.get("message", "")[:300]])
        if r["tool"] == "delegate" and r["ok"]:
            data = r["data"]
            reports.append(
                [data["agent"], data["status"], data.get("stop_reason"), str(data.get("result"))[:240]]
            )
    check = {}
    if "traffic_sections" in keys:
        record = keys["traffic_sections"][1]
        check = dict(
            missing=record["missing"],
            sections=len(record["sections"]),
            offline_review=issues(record["sections"], keys["design_brief"][1]),
        )
    with store.connection() as con:
        options = []
        for rev, v in con.execute(
            "select revision,value from artifact_revisions where key='ground_study'"
        ):
            a = json.loads(v)
            options.append(
                dict(
                    revision=rev,
                    candidates=len(a["trials"]),
                    valid=sum(not t["errors"] for t in a["trials"]),
                    report=a["report"],
                )
            )
    return dict(
        name=name,
        extension={k: continuation[k] for k in ("budget", "status")} if continuation else None,
        model=result["model"],
        status=result["status"],
        budget=result["budget"],
        input=run["input"],
        prediction=run["model"],
        options=options,
        tools=[[k, ok, v] for (k, ok), v in counts.items()],
        failures=reasons,
        delegations=reports,
        artifacts={k: v[0] for k, v in keys.items()},
        fragments=check,
        selected=keys.get("floor_layout", (0, {}))[1].get("delivery"),
    )


if __name__ == "__main__":
    out = ACCEPTANCE / sys.argv[1] / sys.argv[2]
    with out.open("x", encoding="utf8") as f:
        json.dump([account(name) for name in sys.argv[3:]], f, ensure_ascii=False, indent=2)
