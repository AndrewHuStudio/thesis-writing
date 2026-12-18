"""Create review bundles without databases, private trace addresses or external image files."""

import json
import re
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from tools.layout_geometry.audit import fingerprint

from . import DOC, OUT, ROOT
from .bench import freeze, get
from .clearance import clear
from .issue import csv, designs
from .refine import DEST
from .resurvey import barriers, scan


def assemble():
    index = []
    prior = get(OUT / "clearance.json")
    source = {r["sheet"]: r for r in get(OUT / "drawings/register.json")}
    with ZipFile(DOC / "refined.zip", "w", ZIP_DEFLATED) as z:
        for code, path in designs():
            parent = get(path)
            update = bool(prior[code + "/90"])
            folder = DEST / code if update else OUT / "drawings"
            planfile = folder / "plan.json" if update else path
            routefile = folder / "paths.json" if update else folder / (code + ".paths.json")
            plan = get(planfile)
            if update:
                assert get(folder / "review.json")["ok"] and plan["parent"] == parent["digest"]
                assert plan["rooms"] == parent["rooms"] and plan["furniture"] == parent["furniture"]
                z.write(folder / "review.json", "checks/" + code + ".json")
            assert plan["digest"] == fingerprint({k: v for k, v in plan.items() if k != "digest"})
            assert not plan["issues"] and not clear(plan, 0.6) and not clear(plan, 0.9)
            routes = get(routefile)
            assert not scan(barriers(plan), routes)
            offset = plan.get("refinement", {}).get("offsets", [])
            dxf = folder / (code + ".dxf")
            detail = plan["metrics"] if update else {k: source[code][k] for k in plan["metrics"]}
            index.append(
                {
                    "sheet": code,
                    "original": parent["digest"],
                    "reviewed": plan["digest"],
                    "moved": len(offset),
                    "changes": json.dumps(offset, separators=(",", ":")),
                    "sha256_dxf": sha256(dxf.read_bytes()).hexdigest(),
                    "paths": sum(map(len, routes.values())),
                    "affected110": len({e[0] for e in clear(plan, 1.1)}),
                    **detail,
                }
            )
            z.write(dxf, code + ".dxf")
            z.write(planfile, "geometry/" + code + ".json")
            z.write(routefile, "routes/" + code + ".json")
        assert len(index) == 73 and sum(q["moved"] for q in index) == 66
        csv(DOC / "coordinated.csv", index)
        z.write(DOC / "coordinated.csv", "coordinated.csv")
    print(
        "Coordinated",
        len(index),
        "paths",
        sum(q["paths"] for q in index),
        "1.10",
        sum(q["affected110"] for q in index),
    )


def safe(name, data):
    if name.endswith(".zip"):
        with ZipFile(BytesIO(data)) as archive:
            for entry in archive.namelist():
                safe(entry, archive.read(entry))
    else:
        assert name.endswith((".py", ".md", ".csv", ".log", ".json", ".jsonl")), name
        assert not re.search(rb"\b(?:sk-|lsv2_|ghp_)[a-zA-Z0-9_-]{18,}|Bearer [A-Za-z0-9._-]{16,}", data), (
            name
        )
        assert b"smith.langchain.com/" not in data or name.endswith(".py"), name


def evidence():
    for name in ("runs.csv", "deliveries.csv"):
        (DOC / name).write_bytes((OUT / "live" / name).read_bytes())
    with ZipFile(DOC / "evidence.zip", "w", ZIP_DEFLATED) as z:
        for folder in [
            "history",
            "blind",
            "known",
            "repair",
            "fresh",
            "live",
            "confirm",
            "strategies",
            "resurvey101",
            "resurveyEdits",
            "refined",
            "refined2",
        ]:
            for f in sorted((OUT / folder).rglob("*")):
                if f.suffix not in {".json", ".jsonl", ".csv", ".zip", ".py"} or f.name == "refined.zip":
                    continue
                data = f.read_bytes()
                if f.name == "result.json" and folder in ("live", "confirm"):
                    r = get(f)
                    r["trace_recorded"] = bool(r.pop("trace_url", None))
                    data = json.dumps(r, ensure_ascii=False).encode("utf8")
                key = f.relative_to(OUT).as_posix()
                safe(key, data)
                z.writestr(key, data)
        for name in [
            "survey.json",
            "clearance.json",
            "regression.log",
            "regression_final.log",
            "regression_release.log",
        ]:
            z.write(OUT / name, name)
        for f in [
            *sorted((ROOT / "experiments/layout10").glob("*.py")),
            ROOT / "tests/test_clearance_study.py",
        ]:
            z.write(f, "reporting/" + f.relative_to(ROOT).as_posix())
        for f in sorted(DOC.glob("*.csv")):
            z.write(f, "tables/" + f.name)
    assert freeze() == get(OUT / "fresh/lock.json")["files"]
    print("Verified final source")


def verify():
    for name, count in (("CAD.zip", 73), ("refined.zip", 73), ("evidence.zip", 0)):
        with ZipFile(DOC / name) as z:
            assert not z.testzip()
            assert len(z.namelist()) == len(set(z.namelist()))
            assert sum(k.endswith(".dxf") for k in z.namelist()) == count
            print(name, len(z.namelist()))
    records = []
    for f in sorted(DOC.iterdir()):
        if f.is_file() and f.name != "SHA256SUMS":
            records.append(sha256(f.read_bytes()).hexdigest() + "  " + f.name)
    (DOC / "SHA256SUMS").write_text("\n".join(records) + "\n", encoding="utf8")


if __name__ == "__main__":
    assemble()
    evidence()
    verify()
