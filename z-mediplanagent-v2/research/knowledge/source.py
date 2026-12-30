"""Stable source identity and local, versioned PDF snapshots."""

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile

import pymupdf


CLAUSE_ID = re.compile(r"^\s*((?:\d{1,2}\s*[.·]\s*){2,4}\d{1,3}[A-Z]?)(?=\s|[\u3400-\u9fff(]|$)")


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, data: object) -> None:
    atomic_write(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


@dataclass(frozen=True)
class Source:
    relative_path: str
    sha256: str
    pages: int
    size: int
    profile: str
    tier: str
    pdf_metadata: dict

    @property
    def document_id(self) -> str:
        return hashlib.sha256(self.relative_path.encode()).hexdigest()[:20]

    def record(self) -> dict:
        return {"document_id": self.document_id, **asdict(self)}


def snapshot(path: Path, root: Path, cache: Path) -> tuple[Source, Path]:
    relative = path.relative_to(root).as_posix()
    digest = sha256(path)
    frozen = cache / digest / "source.pdf"
    if not frozen.exists():
        frozen.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=frozen.parent, delete=False) as stream:
            temporary = Path(stream.name)
        try:
            shutil.copyfile(path, temporary)
            if sha256(temporary) != digest:
                raise ValueError("source changed while copying")
            temporary.replace(frozen)
        finally:
            temporary.unlink(missing_ok=True)
    elif sha256(frozen) != digest:
        raise ValueError("cached source SHA-256 mismatch")
    if sha256(path) != digest:
        raise ValueError("source changed during scan")
    with pymupdf.open(frozen) as pdf:
        if pdf.needs_pass or not len(pdf):
            raise ValueError("encrypted or empty PDF")
        pages = len(pdf)
        metadata = pdf.metadata
    category = Path(relative).parts[0]
    profile = "clause" if category in {"standards", "guidelines"} else "document"
    if category == "books":
        profile = "room" if "房间详图" in path.stem else "illustrated"
    tier = "advanced" if profile in {"room", "illustrated"} else "standard"
    return Source(relative, digest, pages, frozen.stat().st_size, profile, tier, metadata), frozen
