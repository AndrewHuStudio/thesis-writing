"""Replay the frozen Frequency receipt and exercise the registered read tool, offline."""

import sys
import hashlib
import sqlite3
import json

from core.workspace import ACCEPTANCE
from tools.group_brief import BRIEF
from experiments.campus.concept_run import offline
from experiments.campus.concept_handoff import registered
from experiments.campus.run import frozen


def read_consult():
    src = ACCEPTANCE / "sites-1223/03b-1223-03/M.sqlite3"
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    wal = src.with_name(src.name + "-wal")
    assert not wal.exists() or not wal.stat().st_size
    with sqlite3.connect(src.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        row = db.execute("SELECT value FROM artifact_revisions WHERE key=? AND revision=1", (BRIEF,)).fetchone()
        brief = json.loads(row[0])
        data = {
            key: (rev, json.loads(value))
            for key, rev, value in db.execute(
                "SELECT key,revision,value FROM project_state WHERE key IN ('project','design_brief')"
            )
        }
        assert data[BRIEF] == (1, brief)
    db.close()
    assert frozen("M") == brief["problem"]

    class Archive:
        def read(self, keys):
            return {k: data[k] for k in keys}

    consult, _, publish = registered(brief["problem"], Archive())["topology"]
    assert "case_review" in publish.parameters["required"]
    result = consult.run({"brief_revision": 1})
    assert result["model"] == "Frequency" and result["candidates"]
    assert [x["case"] for x in result["organization_examples"]] == ["02", "06", "09"]
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before
    return dict(
        source=before,
        method="offline read of 03B r1 + local annotations",
        tool=consult.name,
        provider_calls=0,
        receipt=result,
    )


if __name__ == "__main__":
    sys.addaudithook(offline)
    value = read_consult()
    result = value["receipt"]
    print(value["tool"], result["model"], result["status"], len(result["candidates"]), result["checkpoint"])
    with (ACCEPTANCE / sys.argv[1]).open("x", encoding="utf8") as dst:
        json.dump(value, dst, ensure_ascii=False, indent=2)
