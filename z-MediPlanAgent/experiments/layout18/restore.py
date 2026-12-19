"""Recover the archived study in an empty directory using only the standard library."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile


def restore(archive, baseline, folder):
    root = folder.resolve()

    def materialize(rel, data, expected):
        p = (root / rel).resolve()
        if not p.is_relative_to(root) or sha256(data).hexdigest() != expected:
            raise ValueError(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("xb") as out:
            out.write(data)

    with ZipFile(archive) as z:
        checks = json.loads(z.read("sha256.json"))
        config = json.loads(z.read("environment.json"))
        mapping = config["map"]
        old = baseline.read_bytes()
        previous = "docs/layout17/evidence.zip"
        expected = config["external"][previous]
        if sha256(old).hexdigest() != expected:
            raise ValueError("Wrong Layout17 archive")
        root.mkdir(parents=True, exist_ok=False)
        materialize(Path(mapping["src"]) / previous, old, expected)
        for name, code in checks.items():
            head, _, tail = name.partition("/")
            key = Path(mapping[head]) / tail if head in mapping else name
            materialize(key, z.read(name), code)
        aliases = json.loads(z.read("duplicates.json"))
        for name, src in aliases.items():
            head, _, tail = name.partition("/")
            materialize(Path(mapping[head]) / tail, z.read(src), checks[src])
        (root / "z-MediPlanAgent/workspace/temp").mkdir(parents=True, exist_ok=True)
        print(
            "Verified",
            len(checks),
            "members and restored",
            len(aliases),
            "identical candidates",
        )


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(
            "restore.py layout18/evidence.zip layout17/evidence.zip NEW_FOLDER"
        )
    restore(*map(Path, sys.argv[1:]))
