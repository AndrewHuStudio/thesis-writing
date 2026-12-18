"""Build measured registers from immutable first choices, retests and actual client acceptances."""

import json
from collections import Counter
from csv import DictReader, DictWriter
from hashlib import sha256
from zipfile import ZIP_DEFLATED, ZipFile

from tools.layout10.review import audit
from tools.layout_geometry.audit import fingerprint

from . import DOC, OUT
from .audit_site import check
from .bench import freeze, get, write
from .cad import write_dxf
from .resurvey import barriers, scan


def live():
    table = OUT / "live/deliveries.csv"
    with table.open(encoding="utf-8-sig") as f:
        for row in DictReader(f):
            if row["client_passed"] == "True":
                yield row["case"] + "-r" + row["revision"], OUT / "live" / row["end"] / row["case"]


def designs():
    for batch, prefix in (("known", ""), ("fresh", ""), ("repair", "replay-")):
        for f in sorted((OUT / batch).glob("*/r01.json")):
            yield prefix + f.parent.name, f
    for k, path in live():
        yield k, path / "issued.json"
    for f in sorted((OUT / "confirm").glob("*/issued.json")):
        yield "new-" + f.parent.name, f


def csv(file, rows):
    with file.open("w", encoding="utf-8-sig", newline="") as f:
        writer = DictWriter(f, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)


def seal(batch):
    folder = OUT / batch
    lock = get(folder / "lock.json")
    seed = get(folder / "seed.json")
    assert fingerprint(lock["files"]) == lock["source"]
    if batch in ("known", "fresh", "repair"):
        assert freeze() == lock["files"]
    with ZipFile(folder / "solver.zip") as z:
        for file, h in lock["files"].items():
            assert sha256(z.read(file)).hexdigest() == h
    cases = get(folder / "inputs.json")
    assert seed["inputs"] == fingerprint(cases)
    for c in cases:
        path = folder / c["id"]
        assert c == get(path / "input.json")
        r = get(path / "result.json")
        for number, option in enumerate(r["options"], 1):
            plan = get(path / f"r{number:02}.json")
            assert (
                fingerprint({k: v for k, v in plan.items() if k != "digest"})
                == plan["digest"]
                == option["digest"]
            )
            assert plan["metrics"] == option["metrics"] and plan["issues"] == option["issues"]
            yield dict(
                batch=batch,
                case=c["id"],
                rank=number,
                first=r["ok"],
                source=c["source"],
                eligible=r["eligible"],
                distinct=r["distinct"],
                topology=option["topology"],
                problems=" ".join(plan["issues"] + option["client"]["issues"]),
                **plan["metrics"],
            )


def supplemental():
    rows = []
    for f in sorted((OUT / "confirm").glob("*/result.json")):
        k = f.parent.name
        r = get(f)
        plan = get(f.parent / "issued.json")
        log = [json.loads(l) for l in (f.parent / "events.jsonl").read_text("utf8").splitlines()]
        actors = Counter(e["agent"] for e in log if e["kind"] == "model_finished")
        finish = {
            e["receipt"]["data"]["agent"]
            for e in log
            if e.get("receipt", {}).get("tool") == "delegate"
            and e["receipt"]["ok"]
            and e["receipt"]["data"]["status"] == "completed"
        }
        assert len(finish) == 4 and len(actors) == 5 and r["client_passed"] and r["status"] == "completed"
        assert get(f.parent / "audit.json")["ok"]
        run = get(f.parent / "run.json")
        lock = get(OUT / "blind/lock.json")["files"]
        assert all(run["sources"][p] == h for p, h in lock.items() if p in run["sources"])
        rows.append(
            dict(
                case=k,
                roles=sorted(finish),
                calls=r["model_calls"],
                tokens=r["tokens"],
                trace=bool(r.get("trace_url")),
                model=run["model"],
                **plan["metrics"],
            )
        )
    assert len(rows) == 4
    csv(DOC / "confirmation.csv", rows)


def issue():
    DOC.mkdir(exist_ok=True, parents=True)
    trials = [row for b in ["history", "blind", "known", "repair", "fresh"] for row in seal(b)]
    csv(DOC / "trials.csv", trials)
    supplemental()
    assert get(OUT / "repair/inputs.json") == get(OUT / "blind/inputs.json")
    assert get(OUT / "known/inputs.json") == get(OUT / "history/inputs.json")
    measurements = []
    evidence = OUT / "drawings"
    evidence.mkdir(exist_ok=True)
    for code, file in designs():
        plan = get(file)
        folder = file.parent
        c = get(folder / "input.json")
        assert fingerprint({k: v for k, v in plan.items() if k != "digest"}) == plan["digest"]
        if file.name == "issued.json":
            artifacts = get(folder / "artifacts.json")
            required = artifacts["organization"][1]["required"]
            assert artifacts["selection"][1]["digest"] == fingerprint(plan)
            c["schedule"] = artifacts["program"][1]["schedule"]
        else:
            required = c["required"]
        client = check(c, plan)
        m, problems, paths = audit(c["project"], plan, required)
        assert not problems and not plan["issues"] and client["ok"], (code, problems, client["issues"])
        collisions = scan(barriers(plan), paths)
        write(evidence / (code + ".paths.json"), paths)
        dxf = write_dxf(plan, evidence / (code + ".dxf"), c["project"])
        assert dxf["metres"]
        row = dict(
            sheet=code,
            version=plan["version"],
            revision=plan["revision"],
            path=file.relative_to(OUT).as_posix(),
            digest=plan["digest"],
            route_contacts=len(collisions),
            **dxf,
        )
        row.update(plan["metrics"])
        row.update(m)
        measurements.append(row)
        print(code, dxf["arcs"], len(collisions), collisions[:1], flush=True)
    csv(DOC / "plans.csv", measurements)
    write(evidence / "register.json", measurements)
    with ZipFile(DOC / "CAD.zip", "w", ZIP_DEFLATED) as z:
        for row in measurements:
            code = row["sheet"]
            z.write(evidence / (code + ".dxf"), code + ".dxf")
            z.write(OUT / row["path"], "geometry/" + code + ".json")
            z.write(evidence / (code + ".paths.json"), "routes/" + code + ".json")
        z.write(DOC / "plans.csv", "plans.csv")
    print(len(measurements), sum(r["arcs"] for r in measurements))


if __name__ == "__main__":
    issue()
