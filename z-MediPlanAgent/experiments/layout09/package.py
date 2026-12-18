"""Archive the declared evidence with byte digests. Do not redistribute databases or source drawings."""

from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED
from experiments.layout07bf.run import get
from .bench import files
from . import ROOT, OUT, TMP, DOC


def package():
    locks = [get(OUT / m / "lock.json") for m in ("known", "fresh")]
    assert locks[0]["files"] == locks[1]["files"] == files()
    assets = {}
    for suffix in ("json", "log"):
        for f in OUT.rglob("*." + suffix):
            if "replay" not in f.parts:
                assets[f.relative_to(OUT).as_posix()] = f
    for batch in ("alpha", "beta", "gamma", "delta2", "epsilon"):
        for f in (TMP / batch).glob("*/08/*.json"):
            name = "development/" + batch + "/" + f.parent.parent.name + "/09/" + f.name
            assets[name] = f
    for d in ("experiments/layout09", "tools/layout09"):
        for f in (ROOT / d).glob("*.py"):
            assets["source/" + f.relative_to(ROOT).as_posix()] = f
    for rel in (
        "tools/layout07/__init__.py",
        "tools/layout07/proposal.py",
        "tools/layout_quality.py",
        "tests/test_layout09.py",
        "experiments/layout07bf/audit.py",
        "experiments/layout08/measure.py",
    ):
        assets["source/" + rel] = ROOT / rel
    for name in ("README.md", "progress.md", "pairs.csv"):
        assets[name] = DOC / name
    dest = DOC / "evidence.zip"
    with ZipFile(dest, "w", ZIP_DEFLATED, compresslevel=8) as z:
        lines = []
        for name, f in sorted(assets.items()):
            content = f.read_bytes()
            z.writestr(name, content)
            lines.append(sha256(content).hexdigest() + "  " + name)
        z.writestr("SHA256SUMS", "\n".join(lines) + "\n")
    with ZipFile(dest) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(assets) + 1
        for line in z.read("SHA256SUMS").decode().splitlines():
            digest, name = line.split("  ", 1)
            assert sha256(z.read(name)).hexdigest() == digest
    listed = [
        "Layout09.pdf",
        "F.png",
        "X08.png",
        "README.md",
        "progress.md",
        "pairs.csv",
        "evidence.zip",
    ]
    hashes = [sha256((DOC / n).read_bytes()).hexdigest() + "  " + n for n in listed]
    (DOC / "SHA256SUMS").write_text("\n".join(hashes) + "\n", encoding="utf8", newline="\n")
    print(len(assets), len(hashes))


if __name__ == "__main__":
    package()
