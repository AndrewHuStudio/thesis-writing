"""One SQLite transaction domain for revisions, exclusive use, and physical attempts."""

from contextlib import contextmanager
from dataclasses import dataclass, field
import sqlite3
from time import time

from . import attempts, diagnostics, dialogue, monitor
from .budget import PauseRequested, check_usage, validate_limits
from .contracts import ROLES
from .data import Denied, decode, encode, fingerprint, require
from .handoff import ReadState
from .receipts import ReadOnlyJournal, evidence as receipt_evidence, seal, waiting_status
from .supplements import current, original, validate_history
from .validation import validate_call

TERMINALS = ("selected", "returned", "blocked", "limit_reached", "brief_ready", "topology_ready")


@dataclass(frozen=True)
class Snapshot:
    decision: str
    data: dict
    versions: dict[str, int]
    writes: tuple[str, ...]
    dependencies: dict[str, int]
    history: dict[str, int]


class Journal(ReadOnlyJournal):
    def __init__(self, path, *, pause_file=None):
        super().__init__(path)
        self.pause_file = pause_file
        require(path.resolve() == path and (not path.exists() or path.stat().st_nlink == 1),
                "unsafe_journal")
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                job TEXT PRIMARY KEY, origin TEXT, revision INTEGER, active TEXT, documents BLOB,
                project TEXT NOT NULL UNIQUE, terminal TEXT)""")
            require({"terminal", "project"} <= {row[1] for row in db.execute("PRAGMA table_info(jobs)")},
                    "incompatible_journal")
            db.execute("""CREATE TABLE IF NOT EXISTS admissions(
                decision TEXT PRIMARY KEY, job TEXT, allowance INTEGER)""")
            db.execute("CREATE TABLE IF NOT EXISTS task_budgets(job TEXT PRIMARY KEY, cap INTEGER)")
            # Older installations insert three columns into admissions without a column list.
            db.execute("CREATE TABLE IF NOT EXISTS token_budgets(decision TEXT PRIMARY KEY, threshold INTEGER NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS terminal_receipts(
                job TEXT PRIMARY KEY, decision TEXT UNIQUE, slot INTEGER, receipt_id TEXT UNIQUE)""")
            db.execute("""CREATE TABLE IF NOT EXISTS debits(
                job TEXT, sequence INTEGER, decision TEXT, role TEXT, attempt TEXT, body TEXT,
                PRIMARY KEY(job, sequence), UNIQUE(job, attempt))""")
            db.execute("""CREATE TABLE IF NOT EXISTS continuations(
                job TEXT PRIMARY KEY, revision INTEGER, attempts INTEGER, grant_key TEXT,
                payload BLOB, digest TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS user_waits(
                job TEXT PRIMARY KEY, decision TEXT UNIQUE, digest TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS planning_feedback(
                job TEXT, sequence INTEGER, payload BLOB, PRIMARY KEY(job, sequence))""")
            attempts.initialize(db)
            monitor.initialize(db)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except sqlite3.IntegrityError as error:
            raise Denied("already_recorded") from error
        finally:
            db.close()

    def begin(self, job, decision, action, revision, initial, limit, *, build=None,
              supplements=None, permissions=None, guard=None, task_limit=None, token_pause=None):
        autonomous = permissions.autonomous if permissions else False
        validate_limits(limit, task_limit, token_pause, autonomous=autonomous)
        require(not autonomous or not permissions.parallel, "invalid_scope")
        require(type(revision) is int and initial and job and decision, "invalid_admission")
        if "project" in initial:
            require("supplements" not in initial["project"], "invalid_project")
        if supplements is not None:
            require(action == "resume" and permissions and permissions.supplements == validate_history(supplements),
                    "wrong_supplements")
        origin = fingerprint([build, initial])
        project = fingerprint(initial)
        with self.transaction() as db:
            require(not db.execute("SELECT 1 FROM jobs WHERE active IS NOT NULL").fetchone(),
                    "another_active_job")
            require(not db.execute("""SELECT 1 FROM jobs j LEFT JOIN terminal_receipts r ON j.job=r.job
                WHERE j.job=? AND (j.terminal IS NOT NULL OR r.job IS NOT NULL)""", (job,)).fetchone(),
                    "task_finished")
            db.execute("INSERT INTO admissions VALUES(?,?,?)", (decision, job, limit))
            if token_pause is not None:
                db.execute("INSERT INTO token_budgets VALUES(?,?)", (decision, token_pause))
            if action == "run" and revision == 0:
                require(not db.execute("SELECT 1 FROM jobs WHERE project=?", (project,)).fetchone(),
                        "project_already_started")
                documents = {k: [1, value, {}, True, {}] for k, value in initial.items()}
                db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,NULL)",
                           (job, origin, 1, decision, encode(documents), project))
                db.execute("INSERT INTO task_budgets VALUES(?,?)", (job, task_limit))
            else:
                require(action == "resume", "invalid_start")
                update = db.execute("""UPDATE jobs SET active=?
                    WHERE job=? AND active IS NULL AND origin=? AND revision=?""",
                                    (decision, job, origin, revision))
                require(update.rowcount == 1, "wrong_or_active_revision")
                stored = db.execute("SELECT cap FROM task_budgets WHERE job=?", (job,)).fetchone()
                require(stored is not None, "missing_task_budget")
                require(task_limit is None or task_limit == stored[0], "task_limit_changed")
                task_limit = stored[0]
                count, = db.execute("SELECT COUNT(*) FROM debits WHERE job=?", (job,)).fetchone()
                require(task_limit is None or count < task_limit, "limit_reached")
                self._resume_inputs(db, job, initial, supplements, permissions)
            monitor.bind(db, job, action, autonomous)
            if guard:
                guard()
            if permissions and permissions.expires is not None:
                require(time() < permissions.expires, "expired")
        return Session(self, job, decision, task_limit, token_pause, autonomous)

    def _resume_inputs(self, db, job, initial, supplements, permissions):
        waiting = waiting_status(db, self.path, job)
        if "project" not in initial:
            require(not waiting and supplements is None, "wrong_supplements")
            return
        raw, = db.execute("SELECT documents FROM jobs WHERE job=?", (job,)).fetchone()
        docs = decode(raw)
        version, stored, _, fixed, _ = docs["project"]
        prior = stored.get("supplements", [])
        require(fixed and version == 1 + len(prior) and encode(original(stored)) == encode(initial["project"]),
                "wrong_or_active_revision")
        if not waiting:
            require((supplements or []) == prior, "wrong_supplements")
            return
        require(supplements is not None, "waiting_user")
        require(len(supplements) == version and supplements[:-1] == prior, "stale_supplements")
        if waiting["feedback"].get("confirmed_by") == "Lead":
            from .project_view import verified_view
            permissions.check("Lead", ["wait_for_supplement"])
            require(permissions.project_view is not None, "invalid_permissions")
            verified_view(current(initial["project"], supplements), permissions.project_view)
        permissions.check("Lead", ["delegate"])
        permissions.check("Analyst", [])
        require({"read_commission", "audit_program"}.intersection(permissions.tools["Analyst"]),
                "invalid_permissions")
        require(not db.execute("SELECT 1 FROM continuations WHERE job=?", (job,)).fetchone(),
                "stale_continuation")
        # All active dependency sets include transitive parents. Retain historical
        # versions as write counters while snapshots hide their outdated values.
        docs["project"] = [version + 1, current(initial["project"], supplements), {}, True, {"project": version}]
        db.execute("UPDATE jobs SET revision=revision+1,documents=? WHERE job=?", (encode(docs), job))
        db.execute("DELETE FROM user_waits WHERE job=?", (job,))


@dataclass(frozen=True)
class Session:
    journal: Journal
    job: str
    decision: str
    task_limit: int | None = None
    token_pause: int | None = None
    autonomous: bool = False
    reads: ReadState = field(default_factory=ReadState, compare=False, repr=False)
    _scopes: dict = field(default_factory=dict, compare=False, repr=False)
    _prior_evidence: list = field(default_factory=list, compare=False, repr=False)

    def _active(self, db, *, inspect=False):
        row = db.execute("""SELECT j.revision,j.documents,a.allowance,j.terminal
            FROM jobs j JOIN admissions a ON a.decision=j.active AND a.job=j.job
            WHERE j.job=? AND j.active=?""", (self.job, self.decision)).fetchone()
        require(row is not None, "inactive_session")
        if inspect:
            return row
        require(row[3] is None, "task_finished")
        require(not db.execute("SELECT 1 FROM user_waits WHERE job=?", (self.job,)).fetchone(), "waiting_user")
        return row[:3]

    def check_budget(self):
        with self.journal.transaction() as db:
            _, _, limit = self._active(db)
            self._budget(db, limit)

    def _counts(self, db):
        return db.execute("""SELECT COUNT(*),COUNT(CASE WHEN decision=? THEN 1 END)
                            FROM debits WHERE job=?""", (self.decision, self.job)).fetchone()

    def exhausted(self, count):
        return self.task_limit is not None and count >= self.task_limit

    def _budget(self, db, limit):
        total, used = self._counts(db)
        require(not self.exhausted(total), "limit_reached")
        if limit is not None and used >= limit:
            raise PauseRequested("admission_limit")
        if self.journal.pause_file and self.journal.pause_file.exists():
            raise PauseRequested("user_pause")
        check_usage(db, self.decision, self.token_pause)
        return total

    def close(self):
        with self.journal.transaction() as db:
            db.execute("UPDATE jobs SET active=NULL WHERE job=? AND active=?", (self.job, self.decision))

    def pause(self, grant_key, payload, permissions, reason):
        """Persist work only at a clean boundary, never to retry an uncertain delivery."""
        payload["pause"] = reason
        if permissions.gap_stage:
            payload["evidence"] = list(self._evidence_steps(permissions))
        with self.journal.transaction() as db:
            revision, _, limit = self._active(db)
            total, used = self._counts(db)
            require(not self.exhausted(total) and (reason != "admission_limit" or used == limit), "invalid_pause")
            if "trigger" in payload:
                monitor.record_break(db, self.job, self.decision, total, payload["trigger"])
            digest = fingerprint([self.job, revision, total, grant_key, payload])
            saved = db.execute("""INSERT INTO continuations VALUES(?,?,?,?,?,?) ON CONFLICT(job) DO UPDATE
                                  SET payload=excluded.payload,digest=excluded.digest
                                  WHERE revision=excluded.revision AND attempts=excluded.attempts
                                  AND grant_key=excluded.grant_key""",
                               (self.job, revision, total, grant_key, encode(payload), digest))
            require(saved.rowcount == 1, "stale_continuation")

    def continuation(self, grant_key):
        with self.journal.transaction() as db:
            row = db.execute("SELECT revision,attempts,grant_key,payload,digest FROM continuations WHERE job=?",
                             (self.job,)).fetchone()
            if not row:
                return None
            revision, _, _ = self._active(db)
            total, _ = self._counts(db)
            require((revision, total) == row[:2], "stale_continuation")
            require(grant_key == row[2], "resume_scope_changed")
            payload = decode(row[3])
            require(fingerprint([self.job, revision, total, grant_key, payload]) == row[4],
                    "invalid_continuation")
            self._prior_evidence[:] = payload.get("evidence", [])
            return payload

    def reserve(self, role, attempt, body_digest, *, scope=None):
        require(role in ROLES and attempt and body_digest, "invalid_attempt")
        require(scope is None or scope.role == role, "invalid_scope")
        with self.journal.transaction() as db:
            _, raw, limit = self._active(db)
            total = self._budget(db, limit)
            values = self.job, total + 1, self.decision, role, attempt, body_digest
            require(not self.autonomous or scope is not None, "invalid_scope")
            admitted = scope is None or attempts.admit(
                db, self.job, total + 1, scope, raw, monitored_decision=self.decision if self.autonomous else None)
            # A denied grant or a failed preflight must leave the pending work intact.
            db.execute("DELETE FROM continuations WHERE job=?", (self.job,))
            if admitted:
                db.execute("INSERT INTO debits VALUES(?,?,?,?,?,?)", values)
            else:
                db.execute("UPDATE jobs SET terminal='blocked' WHERE job=?", (self.job,))
                seal(db, self.journal.path, self.job, self.decision)
        require(admitted, "no_progress")
        with self.journal.transaction() as db:
            self._active(db)
            row = db.execute("SELECT * FROM debits WHERE job=? AND sequence=?", values[:2]).fetchone()
            require(row == values, "unconfirmed_debit")
        if scope is not None:
            self._scopes[total + 1] = scope
        return total + 1

    def record(self, sequence, **changes):
        with self.journal.transaction() as db:
            self._active(db)
            attempts.update(db, self.job, sequence, self._scopes.get(sequence), **changes)

    def refuse_before_send(self, role, reason):
        """A rejected outbound turn has no debit and must not overwrite an earlier step."""
        require(role in ROLES and diagnostics.before_request(reason), "invalid_diagnostic")
        with self.journal.transaction() as db:
            self._active(db)
            db.execute("INSERT INTO pre_send_refusals VALUES(?,?,?)", (self.job, role, reason))
            db.execute("UPDATE jobs SET terminal='blocked' WHERE job=?", (self.job,))
            seal(db, self.journal.path, self.job, self.decision)

    def safe_service_pause(self, sequence):
        with self.journal.transaction() as db:
            self._active(db)
            row = db.execute("SELECT summary FROM attempt_steps WHERE job=? AND sequence=?",
                             (self.job, sequence)).fetchone()
            step = decode(row[0])
        return monitor.service_interrupted(step)

    def discussion(self, role, task, permissions):
        if not dialogue.participants(permissions.tools):
            return []
        with self.journal.transaction() as db:
            _, raw, _ = self._active(db)
            details, _ = attempts.terminal_details(db, self.job)
        messages = dialogue.visible(details.get("steps", ()), decode(raw), role, permissions.tools)
        self.reads.inbox(role, task, messages, permissions)
        return messages

    def discuss(self, frame, sequence, args, permissions):
        permissions.check(frame.role, ["discuss"])
        self.reads.check_sender(frame, permissions)
        validate_call(dialogue.schema(frame.role, permissions.tools), args)
        scope = self._scopes.get(sequence)
        require(scope and scope.versions == frame.turn.versions and (scope.task, scope.role) == (frame.task_id, frame.role)
                and "discuss" in scope.approved and not permissions.parallel, "invalid_discussion")
        with self.journal.transaction() as db:
            revision, raw, _ = self._active(db)
            details, _ = attempts.terminal_details(db, self.job)
            steps = details["steps"]
            docs = decode(raw)
            require(steps[-1]["sequence"] == sequence and frame.turn.decision == self.decision
                    and attempts.versions_match(docs, scope.versions), "stale_turn")
            messages = dialogue.visible(steps, docs, frame.role, permissions.tools)
            require(self.reads.confirms_inbox(frame.role, frame.task_id, messages), "stale_turn")
            dialogue.check_message(args, frame, messages)
            require(permissions.expires is None or time() < permissions.expires, "expired")
            attempts.update(db, self.job, sequence, scope, outcome="discussed",
                            discussion=dict(args, revision=revision))

    def wait_for_supplement(self, frame, sequence, permissions):
        """Record the Lead decision and its exact Analyst feedback in one transaction."""
        permissions.check("Lead", ["wait_for_supplement"])
        scope = self._scopes.get(sequence)
        require(permissions.project_view and not permissions.parallel and frame.role == "Lead"
                and frame.parent_id is None and scope and scope.role == frame.role
                and scope.task == frame.task_id and scope.versions == frame.turn.versions
                and "wait_for_supplement" in scope.approved, "invalid_gap_receipt")
        records = decode(frame.messages[1]["content"]).get("receipts", ())
        source = self.reads.confirmed_gap(frame.task_id, records, scope.versions)
        require(source is not None, "invalid_gap_receipt")
        with self.journal.transaction() as db:
            _, raw, _ = self._active(db)
            require(frame.turn.decision == self.decision and self._counts(db)[0] == sequence
                    and attempts.versions_match(decode(raw), scope.versions), "stale_turn")
            require(permissions.expires is None or time() < permissions.expires, "expired")
            attempts.update(db, self.job, sequence, scope, outcome="gaps_reported", confirmed_gap=source)
            self._store_gap(db, not self.exhausted(sequence), expected=records[0]["result"]["gaps"])

    def _evidence_steps(self, permissions):
        """Keep ordered evidence references separate from writable, current-admission attempts."""
        evidence = sorted(permissions.evidence)
        yield from self._prior_evidence
        for n, item in sorted(self._scopes.items()):
            if item.role == "Lead" and "delegate" in item.approved:
                yield dict(sequence=n, parent=item.task)
            elif item.role == "Analyst" and (item.hits or item.excerpts):
                yield dict(sequence=n, task=item.task, versions=item.versions,
                           hits=sorted(evidence.index(k) for k in item.hits),
                           excerpts=sorted(evidence.index(k) for k in item.excerpts))

    def finish_gap_report(self, lead, parent, receipt, sequence, permissions, guard):
        """Persist verified feedback and its debit together, without publishing a document."""
        from shared.knowledge import read_many

        scope = self._scopes.get(sequence)
        steps = list(self._evidence_steps(permissions))
        require(scope and scope.role == "Analyst" and permissions.gap_stage
                and any(step["sequence"] < sequence and step.get("parent") == parent for step in steps)
                and lead.decision == self.decision and receipt["task"] == scope.task
                and receipt["status"] == "no_publication" and not receipt["published"]
                and self.reads.confirms(parent, receipt, lead.versions), "invalid_gap_receipt")
        # A read must have followed a matching search and reached a serialized
        # request in this child task, with these versions and the same evidence grant.
        found, verified = set(), set()
        evidence = sorted(permissions.evidence)
        for step in steps:
            if (step["sequence"] <= sequence and step.get("task") == scope.task
                    and step["versions"] == scope.versions):
                verified.update(evidence[i] for i in found.intersection(step["excerpts"]))
                found.update(step["hits"])
        verified.intersection_update(self.reads.consulted(scope.role, scope.task))
        require(verified and verified.issubset(permissions.evidence), "evidence_unread")
        rows = read_many(verified)
        planning = scope.planning
        if "plan_demand" in permissions.tools["Analyst"]:
            require(planning and planning["project_version"] == scope.versions["project"]
                    and set(receipt["gaps"]) <= set(planning["open_categories"]), "invalid_gap_receipt")
            # Keep the traceable local evidence separate from the limited provider projection.
            planning = planning | {"evidence": [
                dict(slot=evidence.index(key), id=key, version=rows[key]["version"],
                     page=rows[key]["page"], offset=rows[key]["offset"], scope=rows[key]["scope"])
                for key in sorted(verified)]}
        else:
            require(planning is None, "invalid_gap_receipt")
        guard()
        with self.journal.transaction() as db:
            _, raw, _ = self._active(db)
            # The authorization can expire while SQLite waits for its write lock.
            require(permissions.expires is None or time() < permissions.expires, "expired")
            docs = decode(raw)
            latest, = db.execute("SELECT MAX(sequence) FROM debits WHERE job=?", (self.job,)).fetchone()
            require(sequence == latest and attempts.versions_match(docs, lead.versions)
                    and attempts.versions_match(docs, scope.versions) and docs["project"][1] == lead.data["project"],
                    "stale_turn")
            attempts.update(db, self.job, sequence, scope, outcome="gaps_reported", gaps=receipt["gaps"])
            if planning:
                prior = db.execute("SELECT summary FROM attempt_steps WHERE job=? AND sequence=?",
                                   (self.job, sequence - 1)).fetchone()
                require(prior and decode(prior[0])["tools"] == ["plan_demand"], "invalid_gap_receipt")
                db.execute("INSERT INTO planning_feedback VALUES(?,?,?)", (self.job, sequence, encode(planning)))
            self._store_gap(db, permissions.stop_after == "wait_for_user" and not self.exhausted(sequence))

    def _store_gap(self, db, wait, *, expected=None):
        if wait or expected is not None:
            record, _, _ = receipt_evidence(db, self.journal.path, self.job, self.decision, waiting=True)
            require(expected is None or record["feedback"]["gaps"] == expected, "invalid_gap_receipt")
        if wait:
            db.execute("INSERT INTO user_waits VALUES(?,?,?)", (self.job, self.decision, record["receipt_id"]))
        else:
            db.execute("UPDATE jobs SET terminal='gaps_reported' WHERE job=?", (self.job,))
            seal(db, self.journal.path, self.job, self.decision)

    def status(self):
        with self.journal.transaction() as db:
            revision, raw, _, terminal = self._active(db, inspect=True)
            waiting = waiting_status(db, self.journal.path, self.job)
            count, = db.execute("SELECT COUNT(*) FROM debits WHERE job=?", (self.job,)).fetchone()
        return {"revision": revision, "attempts": count, **waiting,
                **({"terminal": terminal} if terminal else {}),
                "versions": {key: entry[0] for key, entry in decode(raw).items()}}

    def provenance(self, key):
        with self.journal.transaction() as db:
            _, raw, _ = self._active(db)
        entry = decode(raw)[key]
        return {"dependencies": entry[2], "history": entry[4]}

    def snapshot(self, reads, writes, *, history=()):
        with self.journal.transaction() as db:
            _, raw, _ = self._active(db)
        docs = decode(raw)
        keys = set(reads) | set(history)
        require(not set(reads).intersection(history), "ambiguous_dependencies")
        versions = {key: docs[key][0] if key in docs else 0 for key in keys | set(writes)}
        data, links, evidence = {}, {}, {}
        for key in keys:
            if key not in docs:
                continue
            version, value, parents, _, _ = docs[key]
            if attempts.versions_match(docs, parents):
                data[key] = value
                sources = evidence if key in history else links
                sources[key] = version
                sources.update(parents)
        return Snapshot(self.decision, data, versions, writes, links, evidence)

    def publish(self, view, changes, *, terminal=None, observation=None):
        revision, _ = self._commit(view, changes, terminal, observation, tool=False)
        return revision

    def publish_tool(self, view, changes, *, terminal, observation):
        """Report only versions actually committed by this native operation."""
        return self._commit(view, changes, terminal, observation, tool=True)

    def _commit(self, view, changes, terminal, observation, *, tool):
        require(terminal is None or terminal in TERMINALS, "invalid_terminal")
        require(view.decision == self.decision and changes.keys() <= set(view.writes), "write_refused")
        with self.journal.transaction() as db:
            revision, raw, _ = self._active(db)
            docs = decode(raw)
            expected = view.history | view.dependencies | view.versions
            require(attempts.versions_match(docs, expected), "stale_input")
            require(terminal not in ("selected", "returned") or "selection" in changes, "invalid_terminal")
            if terminal in ("brief_ready", "topology_ready"):
                require(tool and set(changes) == {terminal.removesuffix("_ready")}, "invalid_terminal")
            links = {k: v for k, v in view.dependencies.items() if k not in changes}
            # An identical tool submission on the same evidence is a read. A fresh
            # revision or different upstream version remains a new publication.
            if tool and not terminal and len(changes) == 1:
                key, value = next(iter(changes.items()))
                if key in docs:
                    _, prior, parents, fixed, history = docs[key]
                    if (not fixed and links == parents and encode(value) == encode(prior)
                            and {k: v for k, v in history.items() if k != key}
                            == {k: v for k, v in view.history.items() if k != key}):
                        changes = {}
            ruling = None
            if isinstance(changes.get("revision"), dict) and "arbitration" in changes["revision"]:
                require(tool and observation is not None and observation[1:3] == ("Lead", "request_revision"),
                        "invalid_arbitration")
                details, _ = attempts.terminal_details(db, self.job)
                messages = dialogue.current(details.get("steps", ()), docs)
                ruling = dialogue.check_ruling(messages, docs, changes["revision"])
            if observation is not None:
                sequence, role, name, error, issues = observation
                outcome = terminal or ("correction" if error else "published" if changes else "read_only")
                reason = attempts.fixed_reason(error, "tool_failed") if error else None
                if terminal == "blocked" and not reason:
                    reason = "reported_blocked"
                attempts.update(db, self.job, sequence, self._scopes.get(sequence), outcome=outcome,
                                reason=reason, executed=(role, name), issues=issues, ruling=ruling)
                if self.autonomous and changes:
                    monitor.publication(db, self.job, sequence, changes, links, docs)
            if "selection" in changes:
                if terminal == "selected":
                    details, _ = attempts.terminal_details(db, self.job)
                    messages = dialogue.current(details.get("steps", ()), docs)
                    require(not dialogue.blocks_selection(messages), "discussion_pending")
                choice = changes["selection"]
                require(type(choice) is dict, "invalid_terminal")
                status = choice.get("status")
                expected_state = {"selected": "selected", "pending_review": "selected",
                                  "blocked": "blocked", "returned": "returned"}.get(status)
                require(terminal == expected_state and (not terminal or choice.get("completed") is False),
                        "invalid_terminal")
            if terminal:
                db.execute("UPDATE jobs SET terminal=? WHERE job=?", (terminal, self.job))
            if not changes:
                if terminal:
                    seal(db, self.journal.path, self.job, self.decision)
                return revision, {}
            require(not any(changes.keys() & docs[k][2].keys() for k in links), "cyclic_dependency")
            evidence = view.history | {k: view.versions[k] for k in changes if view.versions[k]}
            for key, value in changes.items():
                require(key not in docs or not docs[key][3], "fixed_input")
                docs[key] = [view.versions[key] + 1, value, links, False, evidence]
            db.execute("UPDATE jobs SET revision=?,documents=? WHERE job=?",
                       (revision + 1, encode(docs), self.job))
            if terminal:
                seal(db, self.journal.path, self.job, self.decision)
            return revision + 1, {key: docs[key][0] for key in changes}
