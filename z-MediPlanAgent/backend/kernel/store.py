"""Persist a project and its receipts in one atomic revision."""

import json
import sqlite3
from contextlib import closing


class ProjectConflict(RuntimeError):
    pass


class ProjectStore:
    def __init__(self, path):
        self.path = path

    def load(self):
        if not self.path.exists():
            return 0, None
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT revision, snapshot FROM project WHERE id = 1").fetchone()
        if row is None:
            raise ValueError("项目文件缺少设计快照")
        return row[0], json.loads(row[1])

    def save(self, revision, snapshot):
        payload = json.dumps(snapshot, ensure_ascii=False, allow_nan=False)
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS project (
                id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL, snapshot TEXT NOT NULL
            )""")
            if revision == 0:
                write = db.execute("INSERT OR IGNORE INTO project VALUES (1, 1, ?)", (payload,))
            else:
                write = db.execute(
                    "UPDATE project SET revision = revision + 1, snapshot = ? WHERE id = 1 AND revision = ?",
                    (payload, revision),
                )
            if not write.rowcount:
                raise ProjectConflict("另一个运行已保存项目，请重新读取项目后继续")
            db.commit()
        return revision + 1
