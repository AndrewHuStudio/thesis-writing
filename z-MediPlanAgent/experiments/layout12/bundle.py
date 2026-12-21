"""Whitelist research evidence. Never recurse over live traces or the user's project tree."""

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "../docs/layout/layout12"
HOME = ROOT / "workspace/acceptance/layout12"
BATCHES = ("open", "off", "historic", "heldout", "model", "blind")
DANGER = re.compile(
    rb"(?i)(?:sk-[a-z0-9_-]{28,}|Bearer +[a-z0-9._-]{19,}|-----BEGIN [A-Z ]*PRIVATE KEY|(?:api_key|password|access_token)[\x22\x27 ]*[:=]\s*[\x22\x27][^\x22\x27\s]{12,})"
)


def sha(contents):
    return hashlib.sha256(contents).hexdigest()


def inventory():
    for p in (HOME / "locked").glob("*"):
        yield p
    for name in ["regression.log", "regression-final.log"]:
        yield HOME / name
    for key in (
        "survey",
        "prediction",
        "review",
        "blind",
        "measure",
        "retry",
        "workstudy",
        "local",
        "pilot01",
        "pilot02",
        "pilot03",
        "pilot09",
        "return01",
        "return02",
        "return03",
        "return04",
        "plates",
    ):
        for p in sorted((HOME / key).rglob("*")):
            if not p.is_file() or p.suffix.lower() not in {".csv", ".md", ".json", ".zip", ".py"}:
                continue
            if (
                key == "plates"
                and p.parent.name not in ("plates", "calibration")
                and "extract" not in p.parts
            ):
                continue
            yield p
    for name in ("issued.json", "audit.json"):
        yield HOME / "live/pilot" / name
    for p in sorted((HOME / "runs").rglob("*.json")):
        directory = p.relative_to(HOME / "runs").parts[0]
        if directory in BATCHES:
            if p.name in {"r02.json", "r03.json", "review02.json", "review03.json"}:
                continue
        elif p.name not in {
            "input.json",
            "request.json",
            "freeze.json",
            "results.json",
            "journal.json",
            "result.json",
            "requests.json",
        }:
            continue
        yield p
    for directory in ("historic", "heldout"):
        for p in sorted((HOME.parent / "layout11" / directory).glob("*/r01.json")):
            yield p
            yield p.parent / "input.json"
    for p in sorted((ROOT / "experiments/layout12").glob("*.py")):
        yield p
    for p in sorted((ROOT / "tests").glob("test_layout12*.py")):
        yield p
    for name in ("metrics.csv", "supplement.csv", "priors.json"):
        yield DOC / name


def package():
    manifest = {}
    with zipfile.ZipFile(DOC / "evidence.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in inventory():
            key = p.relative_to(ROOT).as_posix()
            data = p.read_bytes()
            if key in manifest or DANGER.search(data):
                raise ValueError("Unexpected or repeated input: " + key)
            if p.suffix == ".zip":
                with zipfile.ZipFile(p) as source:
                    for member in source.namelist():
                        if (
                            DANGER.search(source.read(member))
                            or member.startswith("/")
                            or ".." in member.split("/")
                        ):
                            raise ValueError("Unsafe nested member in " + key)
            manifest[key] = sha(data)
            z.writestr(key, data)
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    print(len(manifest), (DOC / "evidence.zip").stat().st_size)


def check():
    with zipfile.ZipFile(DOC / "evidence.zip") as z:
        manifest = json.loads(z.read("manifest.json"))
        if set(z.namelist()) != set(manifest) | {"manifest.json"} or z.testzip():
            raise ValueError("Broken archive")
        for k, digest in manifest.items():
            if sha(z.read(k)) != digest:
                raise ValueError("Bad member " + k)
        print("Verified", len(manifest), "members")


def materialize():
    """Only under a new extraction root. Recover records for places 2 and 3 from the full trial receipts."""
    for key in BATCHES:
        for result in (HOME / "runs" / key).glob("*/result.json"):
            d = result.parent
            choices = json.loads(result.read_bytes()).get("selected", [])
            attempts = json.loads((d / "journal.json").read_bytes())
            for n, gid in enumerate(choices, 1):
                i = next(j for j, row in enumerate(attempts, 1) if row["digest"] == gid)
                data = json.loads((d / f"trial{i:02}.json").read_bytes())
                for field, prefix in (("plan", "r"), ("report", "review")):
                    f = d / f"{prefix}{n:02}.json"
                    content = json.dumps(data[field], ensure_ascii=False, separators=(",", ":")).encode()
                    if f.exists():
                        if content != f.read_bytes():
                            raise ValueError("Refusing to replace an existing result " + str(f))
                    else:
                        with f.open("xb") as out:
                            out.write(content)


if __name__ == "__main__":
    {"check": check, "pack": package, "restore": materialize}[sys.argv[1]]()
