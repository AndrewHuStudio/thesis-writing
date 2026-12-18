"""Deliver the source delta, frozen byte snapshot and a credential-free evidence archive."""

from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED
import re
import json
from . import ROOT, SOURCE, DOC
from .run import get, write
from .replay import check_history
from .report import dataset


def live_records():
    records = {}
    for key in (
        "live_control",
        "live_control2",
        "live_diagnose",
        "live_smallbudget",
        "liveS1",
        "liveD2",
        "liveS3",
        "liveT4",
    ):
        d = ROOT / key
        out = next(d.glob("*.out"))
        status = get(out)
        elapsed = get(out.with_suffix(".time.json"))
        assert status["result"] == "Model service returned HTTP 403"
        record = {k: status[k] for k in ("model", "status", "result", "stop_reason", "budget")}
        record["completed_model_calls"] = len(elapsed["completed_model_seconds"])
        record["elapsed_s"] = elapsed["seconds"]
        if (d / "state.json").exists():
            record["artifacts"] = {k: v[0] for k, v in get(d / "state.json").items()}
            record["output_limit"] = get(d / "commission.json")["limit"]
        records[key] = record
    write(ROOT / "live.json", records)


def files():
    for name in (
        "survey.json",
        "comparisons.json",
        "morphology.json",
        "matched_roles.json",
        "audit.json",
        "live.json",
        "frozen.zip",
        "replay/matches.json",
        "courts/court_v1.py",
    ):
        yield ROOT / name
    for tag in (
        "final",
        "blind",
        "control",
        "paired",
        "relay",
        "courts",
        "courtyard",
        "shared-halls",
        "revision-final-S",
        "revision-final-T",
    ):
        for f in sorted((ROOT / tag).rglob("*.json")):
            if f.name != "calls.json":
                yield f
    for tag in (
        "pilotM",
        "pilotXXL",
        "bM",
        "bXL",
        "cXL",
        "dT",
        "eXL",
        "gXL",
        "gXXL",
        "local1",
        "series/XL",
    ):
        for f in sorted((ROOT / tag).rglob("*.json")):
            if f.name in ("options.json", "input.json", "change.json"):
                yield f


def pack(path, root, paths):
    entries = {}
    with ZipFile(path, "w", compression=ZIP_DEFLATED, compresslevel=6) as out:
        for f in paths:
            data = f.read_bytes()
            key = f.relative_to(root).as_posix()
            assert key not in entries
            if f.suffix == ".json":
                assert not re.search(
                    rb'(?i)"(?:api_key|trace_url|authorization|access_token|password)"\s*:', data
                ), key
                json.loads(data)
            entries[key] = sha256(data).hexdigest()
            out.writestr(key, data)
        out.writestr("manifest.sha256", "\n".join(v + "  " + k for k, v in entries.items()) + "\n")
    with ZipFile(path) as z:
        assert z.testzip() is None and len(z.namelist()) == len(entries) + 1
        for k, v in entries.items():
            assert sha256(z.read(k)).hexdigest() == v
    print(path.name, len(entries), path.stat().st_size)


def source():
    paths = [
        "tools/layout07/" + k + ".py"
        for k in (
            "__init__",
            "proposal",
            "districts",
            "fabric",
            "feedback",
            "fit_site",
            "network",
            "revision",
            "search",
            "section",
        )
    ]
    paths += ["tools/layout_" + k + ".py" for k in ("design", "quality", "tools", "units")]
    paths += ["prompts/" + k + ".md" for k in ("topology", "lead", "layout")]
    paths += ["tests/test_layout07" + k + ".py" for k in ("bf", "_court", "_relay", "_cohesion")]
    return sorted([SOURCE / p for p in paths] + list((SOURCE / "experiments/layout07bf").glob("*.py")))


def assemble():
    check_history()
    data = dataset()
    matches = get(ROOT / "replay/matches.json")
    assert len(matches) == 26 and sum(len(v["receipts"]) for v in matches.values()) == 155
    for key, m in matches.items():
        assert len(m["receipts"]) == len(data[key])
    live_records()
    pack(DOC / "evidence.zip", ROOT, files())
    paths = source()
    sizes = {
        p.relative_to(SOURCE).as_posix(): len(p.read_text("utf8").splitlines())
        for p in paths
        if p.suffix == ".py"
    }
    assert max(sizes.values()) < 600
    print("Source files", len(sizes), "maximum", max(sizes.items(), key=lambda p: p[1]))
    pack(DOC / "source.zip", SOURCE, paths)
    write(ROOT / "lines.json", sizes)
    with (DOC / "SHA256SUMS.txt").open("w", encoding="utf8") as f:
        for path in sorted(DOC.iterdir()):
            if path.name != "SHA256SUMS.txt" and path.is_file():
                f.write(sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n")


if __name__ == "__main__":
    assemble()
