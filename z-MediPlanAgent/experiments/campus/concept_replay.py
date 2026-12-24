"""Read-only 03B replay. Never open an old experiment for writing."""

import json
import sqlite3
import hashlib
from core.workspace import ACCEPTANCE
from tools.traffic_draft import access_issues, compile_graph
from tools.floor_input import checked_graph
from core.tools import ToolError


def replay(path, local):
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        wal = path.with_name(path.name + "-wal")
        if wal.exists() and wal.stat().st_size:
            raise ValueError("Replay only closed archives")
        data = dict(db.execute("SELECT key,value FROM project_state"))
        brief = json.loads(data["design_brief"])
        versions = db.execute(
            "SELECT revision,value FROM artifact_revisions WHERE key='traffic_sections' ORDER BY revision"
        )
        rows = []
        for revision, value in versions:
            d = json.loads(value)
            issues = access_issues(d, brief, local)
            row = dict(revision=revision, issues=issues, saved=d["missing"], count=len(d["links"]))
            rows.append(row)
            if revision < 2 or local:
                continue
            try:
                checked_graph(brief, *compile_graph(d, brief))
                row["preflight"] = "ok"
            except ToolError as exc:
                row["preflight"] = str(exc)
        if local:
            trial = json.loads(data["ground_study"])["trials"][0]
            rows[-1]["actual"] = sorted(trial["check"]["levels"]["patient@main"])
    db.close()
    assert before == hashlib.sha256(path.read_bytes()).hexdigest()
    return dict(source=str(path.relative_to(ACCEPTANCE)), sha256=before, rows=rows)


if __name__ == "__main__":
    import sys

    with (ACCEPTANCE / sys.argv[1]).open("x", encoding="utf8") as dst:
        runs = [
            replay(ACCEPTANCE / k, local)
            for k, local in [
                ("sites-1223/03b-1223-03/M.sqlite3", False),
                ("03b-1223/local7/G/local.sqlite3", True),
            ]
        ]
        json.dump(runs, dst, ensure_ascii=False, indent=2)
        for run in runs:
            print(run["rows"][-1])
