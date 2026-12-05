"""Publish immutable UI/backend pairs and atomically select one."""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from runtime.server import VERSION, health

ROOT = Path(__file__).resolve().parent


def digest(folder):
    h = hashlib.sha256()
    for name in ("index.html", "api.py"):
        h.update(hashlib.sha256((folder / name).read_bytes()).digest())
    for path in sorted((folder / "kernel").glob("*.py")):
        h.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()[:16]


def activate(dist, version=None):
    releases = dist / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dist) as temp:
        stage = Path(temp) / "candidate"
        if version is None:
            stage.mkdir()
            shutil.copyfile(ROOT / "frontend/index.html", stage / "index.html")
            shutil.copyfile(ROOT / "backend/api.py", stage / "api.py")
            (stage / "kernel").mkdir()
            for path in (ROOT / "backend/kernel").glob("*.py"):
                shutil.copyfile(path, stage / "kernel" / path.name)
            subprocess.run([sys.executable, "-B", "-m", "kernel", "--help"], cwd=stage,
                           check=True, stdout=subprocess.DEVNULL, timeout=10)
            version = digest(stage)
            health(stage)
            target = releases / version
            if not target.exists():
                try:
                    stage.rename(target)
                except FileExistsError:
                    pass
        if not re.fullmatch(VERSION, version):
            raise ValueError("Invalid release")
        target = releases / version
        if digest(target) != version:
            raise ValueError("Release checksum mismatch")
        if "<!doctype html>" not in (target / "index.html").read_text(encoding="utf-8").lower():
            raise ValueError("Missing HTML entry point")
        health(target)
        pointer = Path(temp) / "active"
        pointer.write_text(version, encoding="ascii")
        os.replace(pointer, dist / "active")
    return version


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--use", help="Activate a previous release")
    args = parser.parse_args()
    print(activate(ROOT / "dist", args.use))
