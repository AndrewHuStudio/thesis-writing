"""Versioned project artifacts shared by graph threads in one project."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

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
            if version not in (0, 2):
                raise ValueError(f"Unsupported project database schema {version}; use a new V2 project database")
            db.execute("""CREATE TABLE IF NOT EXISTS project_state (
                key TEXT PRIMARY KEY, revision INTEGER NOT NULL, value TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS state_writes (
                operation_id TEXT PRIMARY KEY, request TEXT NOT NULL, revision INTEGER NOT NULL)""")
            db.execute("PRAGMA user_version = 2")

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
                self._write(db, key, 0, lambda _: value)

    def read(self, keys):
        with self.connection() as db:
            return self.read_values(db, keys)

    @staticmethod
    def read_values(db, keys):
        values = {}
        for key in keys:
            row = db.execute("SELECT revision, value FROM project_state WHERE key = ?", (key,)).fetchone()
            values[key] = (row[0], decode(row[1])) if row else (0, None)
        return values

    @staticmethod
    def _write(db, key, expected, produce, *, validate=None):
        row = db.execute("SELECT revision FROM project_state WHERE key = ?", (key,)).fetchone()
        actual = row[0] if row else 0
        if actual != expected:
            raise StaleState(key, actual)

        def read(keys):
            return Store.read_values(db, keys)

        value = produce(read)
        if validate is not None:
            validate(value, read)
        db.execute("""INSERT INTO project_state VALUES (?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET revision = excluded.revision, value = excluded.value""",
                   (key, actual + 1, encode(value)))
        return actual + 1

    def commit(self, operation_id, *, key, expected_revision, value, validate=None):
        return self._commit(operation_id, key, expected_revision, encode([key, expected_revision, value]),
                            lambda _: value, validate)

    def publish(self, operation_id, *, key, expected_revision, request, produce, validate):
        # Include the publishing tool's request in its durable identity without storing a copy of the output.
        fingerprint = encode(["publication", key, expected_revision, request])
        return self._commit(operation_id, key, expected_revision, fingerprint, produce, validate)

    def _commit(self, operation_id, key, expected_revision, request, produce, validate):
        with self.connection(write=True) as db:
            row = db.execute("SELECT request, revision FROM state_writes WHERE operation_id = ?",
                             (operation_id,)).fetchone()
            if row:
                if request != row[0]:
                    raise ValueError("A durable operation ID cannot be reused with different arguments")
                return {"key": key, "revision": row[1]}
            revision = self._write(db, key, expected_revision, produce, validate=validate)
            db.execute("INSERT INTO state_writes VALUES (?, ?, ?)", (operation_id, request, revision))
            return {"key": key, "revision": revision}
