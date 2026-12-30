"""Bind terminal evidence to its original journal and read it without opening a session."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from .attempts import terminal_details
from . import dialogue, monitor
from .data import Denied, decode, fingerprint, require
from .supplements import original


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


def design_feedback(steps, versions):
    confirmation = steps[-1]
    index = confirmation.get("confirmed_gap")
    require(confirmation["tools"] == ["wait_for_supplement"] and type(index) is int
            and 0 < index < len(steps), "invalid_gap_receipt")
    report = steps[index - 1]
    require(report["sequence"] == index and report["role"] == "Analyst"
            and report["tools"] == ["report_planning_gaps"] and report.get("gaps")
            and report["outcome"] == "read_only"
            and all(versions.get(k, 0) == v for k, v in report["versions"].items())
            and all(s["role"] == "Lead" and s["outcome"] == "validation" for s in steps[index:-1]),
            "invalid_gap_receipt")
    return dict(role="Analyst", confirmed_by="Lead", source_sequence=index, gaps=report["gaps"])


def evidence(db, path, job, decision, *, waiting=False):
    row = db.execute("""SELECT j.origin,j.project,j.revision,j.terminal,j.documents,a.allowance
        FROM jobs j JOIN admissions a ON a.job=j.job WHERE j.job=? AND a.decision=?""",
                     (job, decision)).fetchone()
    require(row is not None and (row[3] is None if waiting else row[3]), "missing_terminal")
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
    if waiting or terminal == "gaps_reported":
        step = details["steps"][-1]
        require(step["outcome"] == "gaps_reported" and step["sequence"] == len(attempts)
                and step["versions"]["project"] == versions["project"], "invalid_gap_receipt")
        if step["role"] == "Lead":
            record["feedback"] = design_feedback(details["steps"], versions)
        else:
            require(step["role"] == "Analyst" and step["tools"] == ["report_planning_gaps"] and step["gaps"],
                    "invalid_gap_receipt")
            record["feedback"] = dict(role="Analyst", status="no_publication", published={}, gaps=step["gaps"])
        if step["role"] == "Analyst" and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='planning_feedback'").fetchone():
            row = db.execute("SELECT payload FROM planning_feedback WHERE job=? AND sequence=?",
                             (job, step["sequence"])).fetchone()
            if row:
                record["feedback"]["planning"] = decode(row[0])
    binding = [identity, origin, project, decision, allowance, record, docs, attempts]
    if signatures:
        binding.append(signatures)
    record["receipt_id"] = fingerprint(binding)
    return record, docs, origin


def waiting_status(db, path, job):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_waits'").fetchone():
        return {}
    row = db.execute("SELECT decision,digest FROM user_waits WHERE job=?", (job,)).fetchone()
    if not row:
        return {}
    record, _, _ = evidence(db, path, job, row[0], waiting=True)
    require(record["receipt_id"] == row[1], "receipt_mismatch")
    return dict(state="waiting_user", project_version=record["versions"]["project"],
                feedback=record["feedback"])


def seal(db, path, job, decision):
    db.execute("DELETE FROM continuations WHERE job=?", (job,))
    try:
        record, _, _ = evidence(db, path, job, decision)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise Denied("invalid_selection") from exc
    db.execute("INSERT INTO terminal_receipts VALUES(?,?,?,?)",
               (job, decision, record["slot"], record["receipt_id"]))


class ReadOnlyJournal:
    def __init__(self, path: Path):
        self.path = path

    def usage(self, job_id):
        """Count committed reservations, including failures, without resuming or disclosing inputs."""
        require(type(job_id) is str and re.fullmatch("[A-Za-z0-9_-]{1,96}", job_id), "invalid_identifier")
        path = self.path
        require(path.is_file() and path.resolve() == path and path.stat().st_nlink == 1, "unsafe_journal")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            row = db.execute("SELECT revision,active,terminal,documents FROM jobs WHERE job=?", (job_id,)).fetchone()
            require(row is not None, "missing_job")
            revision, active, terminal, documents = row
            by_role = dict(db.execute("SELECT role,COUNT(*) FROM debits WHERE job=? GROUP BY role", (job_id,)))
            history = db.execute("""SELECT a.decision,a.allowance,COUNT(d.sequence)
                FROM admissions a LEFT JOIN debits d ON a.job=d.job AND a.decision=d.decision
                WHERE a.job=? GROUP BY a.rowid ORDER BY a.rowid""", (job_id,)).fetchall()
            thresholds = {}
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='token_budgets'").fetchone():
                thresholds = dict(db.execute("""SELECT decision,threshold FROM token_budgets
                    JOIN admissions USING(decision) WHERE job=?""", (job_id,)))
            details, _ = terminal_details(db, job_id)
            # Older read-only journals have no continuation table.
            paused = (not active and not terminal and
                      db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='continuations'").fetchone()
                      and db.execute("SELECT payload FROM continuations WHERE job=?", (job_id,)).fetchone())
            state = waiting_status(db, path, job_id)
            if terminal:
                state = dict(state="sealed")
            elif paused:
                reason = decode(paused[0]).get("pause", "admission_limit")
                require(reason in monitor.PAUSES, "invalid_pause")
                state = dict(state="paused", pause=reason)
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_budgets'").fetchone():
                budget = db.execute("SELECT cap FROM task_budgets WHERE job=?", (job_id,)).fetchone()
                if budget and budget[0] is not None:
                    state["task_limit"] = budget[0]
            docs = decode(documents)
            project = docs.get("project")
            if project and project[0] > 1 and "supplements" in project[1]:
                state.update(project_version=project[0], supplements=fingerprint(project[1]["supplements"]))
            if "diagnostic" in details.get("stop", {}):
                state["stop"] = details["stop"]
            state.update(dialogue.report(details.get("steps", []), docs))
            state.update(monitor.report(db, job_id, details.get("steps", []), state, terminal, active))
            phases = [{key: step[key] for key in ("role", "sequence", "outcome", "delivery", "phase",
                                                  "elapsed_ms", "reason", "tools", "usage", "http_status", "diagnostic",
                                                  "request_bytes", "reserved_at_ms")
                       if key in step and step[key] is not None}
                      for step in details.get("steps", [])]
            return dict(revision=revision, attempts=sum(by_role.values()), by_role=by_role,
                        terminal=terminal, steps=phases, admissions=[
                            dict(allowance=limit, reserved=count, active=key == active and not terminal,
                                 **({"token_pause": thresholds[key]} if key in thresholds else {}))
                            for key, limit, count in history], **state)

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

    def read_brief(self, receipt_id: str, build) -> dict:
        require(type(receipt_id) is str and re.fullmatch("[a-f0-9]{64}", receipt_id), "invalid_receipt")
        record, docs, origin = self._read(receipt_id=receipt_id)
        require(record["terminal"] in ("brief_ready", "topology_ready", "selected"), "not_published")
        require(origin == fingerprint([build, {"project": original(docs["project"][1])}]), "stale_selection")
        versions = record["versions"]
        brief = docs["brief"][1]
        require(brief["project_version"] == versions["project"]
                and brief["draft_version"] == versions["draft"]
                and all(versions.get(k) == v for k, v in docs["brief"][2].items()), "stale_input")
        return dict(versions=versions, brief=brief)

    def read_selection(self, receipt_id: str, build) -> dict:
        require(type(receipt_id) is str and re.fullmatch("[a-f0-9]{64}", receipt_id), "invalid_receipt")
        record, docs, origin = self._read(receipt_id=receipt_id)
        require(record["terminal"] == "selected", "not_selected")
        require(origin == fingerprint([build, {"project": original(docs["project"][1])}]), "stale_selection")
        result = {key: record[key] for key in ("job_id", "slot", "versions")}
        result.update({key: docs[key][1] for key in ("project", "brief", "topology", "selection")})
        result["candidate"] = docs["layout"][1]["candidates"][record["slot"]]
        return result
