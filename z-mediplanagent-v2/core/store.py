"""One SQLite transaction domain for revisions, exclusive use, and physical attempts."""

from contextlib import contextmanager
from dataclasses import dataclass, field
import sqlite3

from . import attempts
from .contracts import ROLES
from .data import Denied, decode, encode, fingerprint, require
from .engine import ReadState
from .receipts import ReadOnlyJournal, seal

MAX_REQUESTS = 32
TERMINALS = ("selected", "returned", "blocked", "limit_reached")


@dataclass(frozen=True)
class Snapshot:
    decision: str
    data: dict
    versions: dict[str, int]
    writes: tuple[str, ...]
    dependencies: dict[str, int]
    history: dict[str, int]


class Journal(ReadOnlyJournal):
    def __init__(self, path):
        super().__init__(path)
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
            db.execute("""CREATE TABLE IF NOT EXISTS terminal_receipts(
                job TEXT PRIMARY KEY, decision TEXT UNIQUE, slot INTEGER, receipt_id TEXT UNIQUE)""")
            db.execute("""CREATE TABLE IF NOT EXISTS debits(
                job TEXT, sequence INTEGER, decision TEXT, role TEXT, attempt TEXT, body TEXT,
                PRIMARY KEY(job, sequence), UNIQUE(job, attempt))""")
            attempts.initialize(db)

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

    def begin(self, job, decision, action, revision, initial, limit, *, build=None):
        require(type(limit) is int and 0 < limit <= MAX_REQUESTS, "invalid_limit")
        require(type(revision) is int and initial and job and decision, "invalid_admission")
        origin = fingerprint([build, initial])
        project = fingerprint(initial)
        with self.transaction() as db:
            require(not db.execute("SELECT 1 FROM jobs WHERE active IS NOT NULL").fetchone(),
                    "another_active_job")
            require(not db.execute("""SELECT 1 FROM jobs j LEFT JOIN terminal_receipts r ON j.job=r.job
                WHERE j.job=? AND (j.terminal IS NOT NULL OR r.job IS NOT NULL)""", (job,)).fetchone(),
                    "task_finished")
            db.execute("INSERT INTO admissions VALUES(?,?,?)", (decision, job, limit))
            if action == "run" and revision == 0:
                require(not db.execute("SELECT 1 FROM jobs WHERE project=?", (project,)).fetchone(),
                        "project_already_started")
                documents = {k: [1, value, {}, True, {}] for k, value in initial.items()}
                db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,NULL)",
                           (job, origin, 1, decision, encode(documents), project))
            else:
                require(action == "resume", "invalid_start")
                count, = db.execute("SELECT COUNT(*) FROM debits WHERE job=?", (job,)).fetchone()
                require(count < MAX_REQUESTS, "limit_reached")
                update = db.execute("""UPDATE jobs SET active=?
                    WHERE job=? AND active IS NULL AND origin=? AND revision=?""",
                                    (decision, job, origin, revision))
                require(update.rowcount == 1, "wrong_or_active_revision")
        return Session(self, job, decision)


@dataclass(frozen=True)
class Session:
    journal: Journal
    job: str
    decision: str
    reads: ReadState = field(default_factory=ReadState, compare=False, repr=False)
    _scopes: dict = field(default_factory=dict, compare=False, repr=False)

    def _active(self, db, *, inspect=False):
        row = db.execute("""SELECT j.revision,j.documents,a.allowance,j.terminal
            FROM jobs j JOIN admissions a ON a.decision=j.active AND a.job=j.job
            WHERE j.job=? AND j.active=?""", (self.job, self.decision)).fetchone()
        require(row is not None, "inactive_session")
        if inspect:
            return row
        require(row[3] is None, "task_finished")
        return row[:3]

    def check_budget(self):
        with self.journal.transaction() as db:
            _, _, limit = self._active(db)
            self._budget(db, limit)

    def _budget(self, db, limit):
        total, used = db.execute("""SELECT COUNT(*),COUNT(CASE WHEN decision=? THEN 1 END)
                                  FROM debits WHERE job=?""", (self.decision, self.job)).fetchone()
        require(total < MAX_REQUESTS and used < limit, "limit_reached")
        return total

    def close(self):
        with self.journal.transaction() as db:
            db.execute("UPDATE jobs SET active=NULL WHERE job=? AND active=?", (self.job, self.decision))

    def reserve(self, role, attempt, body_digest, *, scope=None):
        require(role in ROLES and attempt and body_digest, "invalid_attempt")
        require(scope is None or scope.role == role, "invalid_scope")
        with self.journal.transaction() as db:
            _, raw, limit = self._active(db)
            total = self._budget(db, limit)
            values = self.job, total + 1, self.decision, role, attempt, body_digest
            admitted = scope is None or attempts.admit(db, self.job, total + 1, scope, raw)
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

    def status(self):
        with self.journal.transaction() as db:
            revision, raw, _, terminal = self._active(db, inspect=True)
            count, = db.execute("SELECT COUNT(*) FROM debits WHERE job=?", (self.job,)).fetchone()
        return {"revision": revision, "attempts": count,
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
            if observation is not None:
                sequence, role, name, error = observation
                outcome = terminal or ("correction" if error else "published" if changes else "read_only")
                reason = attempts.fixed_reason(error, "tool_failed") if error else None
                if terminal == "blocked" and not reason:
                    reason = "reported_blocked"
                attempts.update(db, self.job, sequence, self._scopes.get(sequence), outcome=outcome,
                                reason=reason, executed=(role, name))
            if "selection" in changes:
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
