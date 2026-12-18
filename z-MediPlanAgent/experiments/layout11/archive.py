"""Assemble the review copies from the preserved runs. No private traces or databases."""

import json
import re
from hashlib import sha256
from zipfile import ZIP_DEFLATED, ZipFile

from experiments.layout10.bench import get
from tools.layout_geometry.audit import fingerprint

from . import DOC, OUT, ROOT
from .bench import folder, sources


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def source_package():
    frozen = get(OUT / "historic/freeze.json")["files"]
    runtime = get(OUT / "live/frozen/run.json")["sources"]
    if frozen != sources() or any(checksum(ROOT / k) != h for k, h in runtime.items()):
        raise ValueError("Source changed since the run")
    extra = {
        p.relative_to(ROOT).as_posix()
        for pattern in (
            "experiments/layout11/*.py",
            "agents/*.py",
            "prompts/*.md",
            "requirements.txt",
            "knowledge/requirements-retrieval.txt",
        )
        for p in ROOT.glob(pattern)
    }
    with ZipFile(DOC / "source.zip", "w", ZIP_DEFLATED) as z:
        for name in sorted(set(frozen) | set(runtime) | extra):
            z.write(ROOT / name, name)
        z.write(OUT / "historic/freeze.json", "freeze.json")


def dump(archive, name, obj):
    archive.writestr(name, json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False))


def synthetic_runs(z):
    previous = []
    for name in ("pilot", "frozen", "continuation"):
        root = OUT / "live" / name
        for file in (
            "input.json",
            "task.json",
            "issued.json",
            "audit.json",
            "comparison.json",
            "history-audit.json",
            "fact-check.json",
            "source-check.json",
            "replay.json",
            "comparison.png",
            "study-1.png",
            "study-2.png",
        ):
            p = root / file
            if p.is_file():
                z.write(p, p.relative_to(OUT))
        config = get(root / "run.json")
        result = get(root / "result.json")
        meta = {k: config[k] for k in ("model", "provider", "model_seed", "role_steps", "started")}
        meta.update(
            {
                k: result[k]
                for k in ("tokens", "status", "stop_reason", "calls", "model_errors", "elapsed_s")
            }
        )
        meta["files"] = config["sources"]
        dump(z, f"live/{name}/summary.json", meta)
        actions = get(root / "decisions.json")
        if name == "continuation":
            if actions[: len(previous)] != previous:
                raise ValueError("Different parent decisions")
            actions = actions[len(previous) :]
        previous = actions
        rows = []
        for action in actions:
            row = {k: action[k] for k in ("tool", "agent", "arguments")}
            row["accepted"] = action["receipt"]["ok"]
            rows.append(row)
        dump(z, f"live/{name}/decisions.json", rows)


def evidence_package():
    replay = get(OUT / "recheck.json")
    if replay["source"] != fingerprint(sources()) or replay["matched"] != 188:
        raise ValueError("Replay incomplete")
    with ZipFile(DOC / "evidence.zip", "w", ZIP_DEFLATED) as z:
        for batch in ("historic", "heldout"):
            z.write(OUT / batch / "source.zip", f"{batch}/source.zip")
        for case in get(OUT / "historic/inputs.json"):
            key = case["id"]
            path = folder(key)
            expected = get(OUT / "historic" / key / "result.json")["baseline"]["digest"]
            if get(path / "r01.json")["digest"] != expected:
                raise ValueError("Baseline has changed " + key)
            for file in ("input.json", "r01.json"):
                z.write(path / file, f"baseline/{key}/{file}")
        for name in (
            "historic",
            "heldout",
            "controls",
            "coordinate",
            "scalecheck",
            "sensitivity",
            "survey",
        ):
            for p in sorted((OUT / name).rglob("*")):
                if p.suffix in (".json", ".csv") and p.is_file():
                    z.write(p, p.relative_to(OUT))
        for name in (
            "baseline.json",
            "comparison.json",
            "pages.json",
            "drawing-audit.json",
            "recheck.json",
        ):
            z.write(OUT / name, name)
        log = (OUT / "regression.log").read_bytes()
        encoding = "utf-16" if log.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        z.writestr("regression.log", log.decode(encoding))
        for p in sorted(DOC.glob("*.csv")):
            z.write(p, "tables/" + p.name)
        synthetic_runs(z)


def verify():
    for name in ("source.zip", "evidence.zip", "CAD.zip"):
        with ZipFile(DOC / name) as z:
            if z.testzip() is not None or len(set(z.namelist())) != len(z.namelist()):
                raise ValueError("Damaged or duplicate member in " + name)
            if name == "evidence.zip":
                for p in z.namelist():
                    if p.endswith((".csv", ".json", ".log")) and re.search(
                        rb"trace_url|https?://smith\.|sk-[\w-]{24,}|api_key|project\.sqlite3",
                        z.read(p),
                        re.IGNORECASE,
                    ):
                        raise ValueError("Private metadata in " + p)
            if name == "CAD.zip":
                pages = get(OUT / "pages.json")
                for row, record in zip(pages, get(OUT / "drawing-audit.json"), strict=True):
                    plan = get(OUT / row["file"])
                    if (
                        plan["digest"] != record["digest"]
                        or sha256(z.read(record["file"])).hexdigest() != record["sha256"]
                    ):
                        raise ValueError("Drawing mismatch " + record["file"])
            print(name, len(z.namelist()), (DOC / name).stat().st_size)
    files = [p for p in sorted(DOC.iterdir()) if p.is_file() and p.name != "SHA256SUMS"]
    content = "".join(f"{checksum(p)}  {p.name}\n" for p in files)
    (DOC / "SHA256SUMS").write_text(content, encoding="utf8")


if __name__ == "__main__":
    source_package()
    evidence_package()
    verify()
