"""Read-only digests for the 2.0 originals."""
from hashlib import sha256
from core.workspace import ACCEPTANCE

HOME = ACCEPTANCE / "phase20"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def frozen(name):
    base = HOME / name
    return {
        k: digest(base / k)
        for k in ("original.sqlite3", "original.json", "events.jsonl", "result.json", "usage.jsonl")
    }
