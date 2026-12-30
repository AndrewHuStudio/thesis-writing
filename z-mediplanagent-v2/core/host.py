"""Deployment-owned trust, independent of stdin, working directory and environment."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re

from .data import Denied, decode, require

MODEL = "deepseek-v4.1-flash-1214/bd3"
SERVICE = "tokease.cn"
# Only a reviewed V2 release may pin the exact bytes of its public host manifest.
HOST_SHA256: str | None = None
MANIFEST = Path(__file__).resolve().with_name("host.json")


def deployment_status():
    """Report installation prerequisites without reading untrusted manifest contents."""
    return dict(manifest_present=MANIFEST.is_file(), digest_pinned=HOST_SHA256 is not None)


@dataclass(frozen=True)
class Host:
    publisher: bytes
    subject: str
    endpoint: str
    model: str
    root: Path


def service(endpoint, model):
    # No inferred path, redirect, alternate authority, query, escaping or user info.
    require(model == MODEL and type(endpoint) is str and
            re.fullmatch(r"https://" + re.escape(SERVICE) + r"(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)+", endpoint),
            "wrong_service")


def state_root(value):
    require(type(value) is str and value and not value.startswith(("\\", "//")) and "\0" not in value,
            "wrong_state_root")
    root = Path(value)
    require(root.is_absolute() and ".." not in root.parts and root.parent != root and
            root.resolve() == root and root.is_dir(), "wrong_state_root")
    return root


def journal_path(host, action):
    path = host.root / "state" / "v2.sqlite3"
    require(path.resolve() == path and (not path.parent.exists() or path.parent.is_dir())
            and (not path.exists() or (path.is_file() and path.stat().st_nlink == 1)),
            "unsafe_journal")
    require(action == "run" or path.is_file(), "missing_journal")
    return path


def trusted_host():
    require(HOST_SHA256 is not None, "untrusted_host")
    try:
        require(MANIFEST.is_file() and MANIFEST.resolve() == MANIFEST and
                MANIFEST.stat().st_nlink == 1 and MANIFEST.stat().st_size <= 8192, "unsafe_host")
        raw = MANIFEST.read_bytes()
        require(sha256(raw).hexdigest() == HOST_SHA256, "host_changed")
        data = decode(raw)
        require(type(data) is dict and set(data) == {
            "publisher", "subject", "endpoint", "model", "state_root"}, "invalid_host")
        subject, publisher = data["subject"], data["publisher"]
        require(type(subject) is str and subject.isprintable() and subject.strip() == subject
                and 0 < len(subject) <= 256, "invalid_subject")
        require(type(publisher) is str and re.fullmatch("[a-fA-F0-9]{64}", publisher)
                and len(set(bytes.fromhex(publisher))) > 1, "invalid_publisher")
        service(data["endpoint"], data["model"])
        return Host(bytes.fromhex(publisher), subject, data["endpoint"], data["model"],
                    state_root(data["state_root"]))
    except (OSError, RuntimeError, ValueError) as exc:
        raise Denied("unsafe_host") from exc
