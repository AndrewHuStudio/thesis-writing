"""Bind terminal evidence to its original journal and read it without opening a session."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from .attempts import terminal_details
from .data import Denied, decode, fingerprint, require


def selected_slot(docs, versions):
    required = {"project", "brief", "topology", "layout", "selection"}
    require(required <= docs.keys(), "missing_selection_input")
    for key in required:
        require(all(versions.get(k) == v for k, v in docs[key][2].items()), "stale_selection")
    layout, choice = docs["layout"][1], docs["selection"][1]
    require(layout["status"] == "feasible" and layout["blocked"] is False and layout.get("conflicts") == []
            and ("summary" not in layout or (layout["summary"].get("conflicts") == []
                 and layout["summary"].get("status") == "feasible" and layout["summary"].get("blocked") is False))
            and choice["completed"] is False and type(choice["layout_version"]) is int
            and choice["layout_version"] == versions["layout"]
            and choice["status"] == ("pending_review" if choice["pending"] else "selected")
            and choice["layout_task"] == layout["task_id"], "invalid_selection")
    for key in ("project", "brief", "topology"):
        require(type(layout[key + "_version"]) is int and layout[key + "_version"] == versions[key],
                "stale_selection")
    require(docs["brief"][1]["project_version"] == versions["project"]
            and docs["topology"][1]["brief_version"] == versions["brief"]
            and docs["topology"][1]["project_version"] == versions["project"], "stale_selection")
    matches = [(slot, c) for slot, c in enumerate(layout["candidates"])
               if c["id"] == choice["candidate_id"]]
    require(len(matches) == 1, "ambiguous_candidate")
    slot, candidate = matches[0]
    receipt = candidate["receipt"]
    require(receipt["candidate_id"] == candidate["id"] and choice["pending"] == receipt["pending"]
            and fingerprint(choice["receipt"]) == fingerprint(receipt), "receipt_mismatch")
    return slot


def evidence(db, path, job, decision):
    row = db.execute("""SELECT j.origin,j.project,j.revision,j.terminal,j.documents,a.allowance
        FROM jobs j JOIN admissions a ON a.job=j.job WHERE j.job=? AND a.decision=?""",
                     (job, decision)).fetchone()
    require(row is not None and row[3], "missing_terminal")
    origin, project, revision, terminal, raw, allowance = row
    docs = decode(raw)
    versions = {k: item[0] for k, item in docs.items()}
    slot = selected_slot(docs, versions) if terminal == "selected" else None
    attempts = db.execute("""SELECT sequence,decision,role,attempt,body FROM debits
                              WHERE job=? ORDER BY sequence""", (job,)).fetchall()
    stat = path.stat()
    identity = [str(path.resolve()), stat.st_dev, stat.st_ino]
    record = dict(job_id=job, terminal=terminal, revision=revision, versions=versions,
                  attempts=len(attempts), slot=slot)
    details, signatures = terminal_details(db, job)
    record.update(details)
    binding = [identity, origin, project, decision, allowance, record, docs, attempts]
    if signatures:
        binding.append(signatures)
    record["receipt_id"] = fingerprint(binding)
    return record, docs, origin


def seal(db, path, job, decision):
    try:
        record, _, _ = evidence(db, path, job, decision)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise Denied("invalid_selection") from exc
    db.execute("INSERT INTO terminal_receipts VALUES(?,?,?,?)",
               (job, decision, record["slot"], record["receipt_id"]))


class ReadOnlyJournal:
    def __init__(self, path: Path):
        self.path = path

    def _read(self, *, job_id=None, receipt_id=None):
        try:
            path = self.path
            require(path.is_file() and path.resolve() == path and path.stat().st_nlink == 1,
                    "unsafe_journal")
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN")
                rows = db.execute("""SELECT job,decision,slot,receipt_id FROM terminal_receipts
                                     WHERE job=? OR receipt_id=?""", (job_id, receipt_id)).fetchall()
                require(len(rows) == 1, "missing_terminal")
                job, decision, slot, expected = rows[0]
                record, docs, origin = evidence(db, path, job, decision)
                require(record["slot"] == slot and record["receipt_id"] == expected, "receipt_mismatch")
                return record, docs, origin
        except (sqlite3.Error, OSError, KeyError, TypeError, IndexError, ValueError, AttributeError) as exc:
            raise Denied("invalid_receipt") from exc

    def read_terminal(self, job_id: str) -> dict:
        require(type(job_id) is str and job_id, "invalid_identifier")
        return self._read(job_id=job_id)[0]

    def read_selection(self, receipt_id: str, build) -> dict:
        require(type(receipt_id) is str and re.fullmatch("[a-f0-9]{64}", receipt_id), "invalid_receipt")
        record, docs, origin = self._read(receipt_id=receipt_id)
        require(record["terminal"] == "selected", "not_selected")
        require(origin == fingerprint([build, {"project": docs["project"][1]}]), "stale_selection")
        result = {key: record[key] for key in ("job_id", "slot", "versions")}
        result.update({key: docs[key][1] for key in ("project", "brief", "topology", "selection")})
        result["candidate"] = docs["layout"][1]["candidates"][record["slot"]]
        return result
