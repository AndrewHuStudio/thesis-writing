"""Offline reproduction of the 05 action list from the run's own unmodified evidence."""

import json
import sqlite3
from hashlib import sha256
from pathlib import Path
from core.workspace import ACCEPTANCE
from core.tools import ToolError
from mediplan import load_prompt
from agents.scale_design import runtime
from tools.traffic_draft import access_issues
from tools.group_brief import BRIEF, ORG
from tools.traffic_sections import PARTS


def audit(folder):
    src = folder / "project.sqlite3"
    if not (folder / "cold/end.json").exists() or src.with_name(src.name + "-wal").exists():
        raise ValueError("need a closed task")
    before = sha256(src.read_bytes()).hexdigest()
    with sqlite3.connect(src.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        records = {
            k: (n, json.loads(v)) for k, n, v in db.execute("SELECT key,revision,value FROM project_state")
        }
    db.close()

    class View:
        published_history = None
        read_revision = None

        def backfill_dependencies(self, *args):
            # This immutable projection is never a target for schema changes.
            return None

        def read(self, keys):
            return {k: records.get(k, (0, None)) for k in keys}

        def describe(self, keys):
            return {k: (n, v, False) for k, (n, v) in self.read(keys).items()}

    log = [json.loads(line) for line in (folder / "cold/events.jsonl").read_bytes().splitlines()]
    actual = [row["receipt"] for row in log if row.get("agent") == "topology" and row["kind"] == "tool_result"]
    denied = sum(
        e["tool"] == "organize_ground_floor" and e.get("error", {}).get("code") == "permission_denied"
        for e in actual
    )
    receipt = next(e for e in actual if e["tool"] == "consult_access" and e["ok"])
    n = receipt["data"]["brief_revision"]
    assert records[BRIEF][0] == n
    scope = dict(operation="organize", brief_revision=n)
    state = dict(
        agent="topology",
        completion_type="topology",
        completion_scope=scope,
        evidence=[
            dict(agent="topology", tool="consult_access", arguments=dict(brief_revision=n), receipt=receipt)
        ],
    )
    r = runtime(None, View(), load_prompt)
    tools = r.scoped_tools(state, r.registry(r.agents["topology"], False))
    visible = "organize_ground_floor" in tools
    feedback = r.task_context(state).get("access_feedback", {})
    rev, d = records[PARTS]
    gaps = access_issues(d, records[BRIEF][1])
    assert sorted(gaps) == sorted(d["missing"])
    # Assert the formal validator refuses the same unmodified draft without writing anything.
    error = None
    if visible and gaps:
        assert set(d["missing"]) == {k for keys in feedback.values() for k in keys}
        try:
            tools["organize_ground_floor"].run({"brief_revision": n, "sections_revision": rev}, View().read)
        except ToolError as exc:
            error = exc.code
        assert error == "access"
    assert before == sha256(src.read_bytes()).hexdigest()
    return dict(
        db_sha256=before,
        denied=denied,
        current_draft=rev,
        missing=gaps,
        granted=list(tools),
        visible="organize_ground_floor" in tools,
        stored_org=records.get(ORG, (0, None))[0],
        validation=error,
        feedback=feedback,
    )


if __name__ == "__main__":
    import sys

    for label in sys.argv[2:]:
        folder = ACCEPTANCE / "05-1223" / label
        report = audit(folder)
        with (folder / sys.argv[1]).open("x", encoding="utf8") as fp:
            json.dump(report, fp, ensure_ascii=False, indent=2)
        print(label, report["denied"], report["visible"], len(report["missing"]))
