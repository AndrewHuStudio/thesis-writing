"""Versioned project artifacts shared by graph threads in one project."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from . import dependencies as lineage
from .model import decode, encode


class StaleState(ValueError):
    def __init__(self, key, actual, message=None):
        super().__init__(message or f"State {key!r} has revision {actual}; read it again before updating")
        self.actual = actual


class Store:
    def __init__(self, path: Path):
        self.path = path
        with self.connection(write=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 2, 3):
                raise ValueError(f"Unsupported project database schema {version}; use a new V2 project database")
            db.execute("""CREATE TABLE IF NOT EXISTS project_state (
                key TEXT PRIMARY KEY, revision INTEGER NOT NULL, value TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS state_writes (
                operation_id TEXT PRIMARY KEY, request TEXT NOT NULL, revision INTEGER NOT NULL)""")
            if version < 3:
                lineage.create_tables(db)
                db.execute("PRAGMA user_version = 3")

    @contextmanager
    def connection(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def seed(self, values):
        if not isinstance(values, dict):
            raise ValueError("The initial project context must be a JSON object")
        with self.connection(write=True) as db:
            for key, value in values.items():
                if key.startswith("_core_execution:"):
                    raise ValueError("Project data cannot use reserved Core execution keys")
                self._write(db, key, 0, lambda _: value)

    def execution_record(self, work_id, change=None):
        """Read or atomically update private Core state in the existing project database."""
        key = "_core_execution:" + work_id
        with self.connection(write=change is not None) as db:
            row = db.execute("SELECT value FROM project_state WHERE key = ?", (key,)).fetchone()
            current = decode(row[0]) if row is not None else None
            if change is None:
                return current
            updated, result = change(current)
            if updated != current:
                db.execute("""INSERT INTO project_state VALUES (?, 1, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value""", (key, encode(updated)))
            return result

    def read(self, keys):
        with self.connection() as db:
            return self.read_values(db, keys)

    def describe(self, keys):
        with self.connection() as db:
            return {key: (revision, value, lineage.stale(db, key, revision))
                    for key, (revision, value) in self.read_values(db, keys).items()}

    def read_revision(self, key, revision):
        with self.connection() as db:
            row = db.execute("SELECT value, stale FROM artifact_revisions WHERE key = ? AND revision = ?",
                             (key, revision)).fetchone()
            if row is None:
                return None
            return decode(row[0]), bool(row[1]), lineage.references(db, key, revision)

    def published_history(self, key, source, before):
        with self.connection() as db:
            rows = db.execute("""WITH latest AS (
                SELECT MAX(d.revision) AS revision, d.source_revision FROM artifact_dependencies AS d
                WHERE d.key = ? AND d.source_key = ? AND d.source_revision < ?
                    AND EXISTS (SELECT 1 FROM state_writes AS w WHERE w.revision = d.revision
                        AND json_extract(w.request, '$[0]') = 'publication' AND json_extract(w.request, '$[1]') = d.key)
                GROUP BY d.source_revision ORDER BY d.source_revision DESC LIMIT 2
            )
            SELECT r.revision, r.value FROM latest JOIN artifact_revisions AS r ON r.revision = latest.revision
            WHERE r.key = ? ORDER BY latest.source_revision DESC""", (key, source, before, key))
            return [(revision, decode(value)) for revision, value in rows]

    def backfill_dependencies(self, extractors):
        if not extractors:
            return
        with self.connection(write=True) as db:
            for key, (revision, value) in self.read_values(db, extractors).items():
                if revision and not lineage.references(db, key, revision):
                    lineage.record(db, key, revision, extractors[key](value), backfill=True)

    @staticmethod
    def read_values(db, keys):
        values = {}
        for key in keys:
            row = db.execute("SELECT revision, value FROM project_state WHERE key = ?", (key,)).fetchone()
            values[key] = (row[0], decode(row[1])) if row else (0, None)
        return values

    @staticmethod
    def _write(db, key, expected, produce, *, validate=None, dependencies=None):
        row = db.execute("SELECT revision FROM project_state WHERE key = ?", (key,)).fetchone()
        actual = row[0] if row else 0
        if actual != expected:
            raise StaleState(key, actual)

        def read(keys):
            return Store.read_values(db, keys)

        value = produce(read)
        if validate is not None:
            validate(value, read)
        payload = encode(value)
        db.execute("INSERT INTO artifact_revisions (key, revision, value) VALUES (?, ?, ?)", (key, actual + 1, payload))
        if dependencies is not None:
            lineage.record(db, key, actual + 1, dependencies(value))
        db.execute("""INSERT INTO project_state VALUES (?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET revision = excluded.revision, value = excluded.value""",
                   (key, actual + 1, payload))
        if actual:
            lineage.invalidate(db, key, actual)
        return actual + 1

    def commit(self, operation_id, *, key, expected_revision, value, validate=None, dependencies=None):
        return self._commit(operation_id, key, expected_revision, encode([key, expected_revision, value]),
                            lambda _: value, validate, dependencies)

    def publish(self, operation_id, *, key, expected_revision, request, produce, validate, dependencies=None):
        # Include the publishing tool's request in its durable identity without storing a copy of the output.
        fingerprint = encode(["publication", key, expected_revision, request])
        return self._commit(operation_id, key, expected_revision, fingerprint, produce, validate, dependencies)

    def _commit(self, operation_id, key, expected_revision, request, produce, validate, dependencies):
        with self.connection(write=True) as db:
            row = db.execute("SELECT request, revision FROM state_writes WHERE operation_id = ?",
                             (operation_id,)).fetchone()
            if row:
                if request != row[0]:
                    raise ValueError("A durable operation ID cannot be reused with different arguments")
                return {"key": key, "revision": row[1]}
            revision = self._write(db, key, expected_revision, produce, validate=validate, dependencies=dependencies)
            db.execute("INSERT INTO state_writes VALUES (?, ?, ?)", (operation_id, request, revision))
            return {"key": key, "revision": revision}
