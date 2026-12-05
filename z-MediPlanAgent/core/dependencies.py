"""Record exact artifact dependencies and invalidate their descendants."""

from .tools import ToolError


def create_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS artifact_revisions (
        key TEXT NOT NULL, revision INTEGER NOT NULL, value TEXT NOT NULL,
        stale INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (key, revision))""")
    db.execute("""CREATE TABLE IF NOT EXISTS artifact_dependencies (
        key TEXT NOT NULL, revision INTEGER NOT NULL, source_key TEXT NOT NULL, source_revision INTEGER NOT NULL,
        PRIMARY KEY (key, revision, source_key, source_revision))""")
    db.execute("""CREATE INDEX IF NOT EXISTS artifact_dependents
                  ON artifact_dependencies (source_key, source_revision)""")
    db.execute("""INSERT OR IGNORE INTO artifact_revisions (key, revision, value)
                  SELECT key, revision, value FROM project_state""")


def stale(db, key, revision):
    row = db.execute("SELECT stale FROM artifact_revisions WHERE key = ? AND revision = ?", (key, revision)).fetchone()
    return bool(row and row[0])


def record(db, key, revision, sources, *, backfill=False):
    for source, expected in dict.fromkeys(sources):
        if source == key or type(expected) is not int or expected < 1:
            raise ToolError("invalid_dependency", "A source must be a different artifact with a positive revision")
        if not backfill and depends_on(db, source, expected, key):
            raise ToolError("invalid_dependency", f"A source of {key!r} already depends on a revision of that artifact")
        current = db.execute("SELECT revision FROM project_state WHERE key = ?", (source,)).fetchone()
        if current != (expected,) or stale(db, source, expected):
            if not backfill:
                raise ToolError("stale_dependency", f"Regenerate from a current, valid revision of {source!r}")
            invalidate(db, key, revision, include_source=True)
        db.execute("INSERT OR IGNORE INTO artifact_dependencies VALUES (?, ?, ?, ?)", (key, revision, source, expected))


def depends_on(db, key, revision, ancestor):
    return db.execute("""WITH RECURSIVE ancestors(key, revision) AS (
        VALUES (?, ?)
        UNION
        SELECT d.source_key, d.source_revision FROM artifact_dependencies AS d
        JOIN ancestors AS a ON d.key = a.key AND d.revision = a.revision
    ) SELECT 1 FROM ancestors WHERE key = ? LIMIT 1""", (key, revision, ancestor)).fetchone() is not None


def invalidate(db, key, revision, *, include_source=False):
    db.execute("""WITH RECURSIVE impacted(key, revision) AS (
        VALUES (?, ?)
        UNION
        SELECT d.key, d.revision FROM artifact_dependencies AS d
        JOIN impacted AS i ON d.source_key = i.key AND d.source_revision = i.revision
    )
    UPDATE artifact_revisions SET stale = 1
    WHERE (key, revision) IN (SELECT key, revision FROM impacted)
      AND (? OR key <> ? OR revision <> ?)""", (key, revision, include_source, key, revision))


def references(db, key, revision):
    rows = db.execute("""SELECT source_key, source_revision FROM artifact_dependencies
                         WHERE key = ? AND revision = ? ORDER BY source_key, source_revision""", (key, revision))
    return [{"key": source, "revision": version} for source, version in rows]
