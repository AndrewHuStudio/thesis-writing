"""Recheck the Layout18 handoff without executing archived code or calling an online model."""

import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from hashlib import sha256
from zipfile import ZipFile

from core.workspace import ACCEPTANCE, ROOT
from tools.layout17.agents import reassess
from tools.reviewer import compare_scenes, scene

ARCHIVE = ROOT / "../docs/layout/layout18/evidence.zip"
EXAMPLE = ROOT / "contracts/examples/review.json"
ORIGINAL = "study-Medium-1"
SELECTED = "study-Medium"
ROTATED = "study-Diagonal"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
                    encoding="utf8")


def source(key):
    with ZipFile(ARCHIVE) as z:
        checks = json.loads(z.read("sha256.json"))

        def get(path):
            name = "layout18/" + path
            raw = z.read(name)
            if sha256(raw).hexdigest() != checks[name]:
                raise ValueError("Changed source: " + name)
            return json.loads(raw)

        record = get("handoff.json")["cases"][SELECTED if key == ORIGINAL else key]
        path = "showcase/candidates/" + key + ".json" if key == ORIGINAL else record["source"]["json"]
        data = get(path)
        run = get(record["input"])
        if data["request"] != run["request"] or not data["ok"]:
            raise ValueError("Different or failed request: " + key)
        return data, run, path, checks["layout18/" + path]


def replay(key, folder):
    result, run, path, digest = source(key)
    approved = run["approved"]
    case, plan, org = (result[k] for k in ("case", "plan", "organization"))
    errors, metrics, _ = reassess(approved, case, plan, org)
    if errors:
        raise ValueError((key, errors))
    view = scene(approved, case, plan, org, metrics, candidate=result.get("index") or 1, sources={"handoff": 1})
    if view["metrics"] != result["objectives"]:
        raise ValueError((key, "measurement drift", view["metrics"], result["objectives"]))
    save(folder / (key + ".json"), view)
    return dict(source=path, sha256=digest, config=run["config"], seed=plan["params"].get("seed"),
                planId=view["planId"], sceneId=view["sceneId"], issues=len(view["issues"]),
                routes=len(view["routes"]), metrics=view["metrics"])


def main():
    folder = ACCEPTANCE / "reviewer" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    print(folder, flush=True)
    with ZipFile(ARCHIVE) as z:
        cases = json.loads(z.read("layout18/handoff.json"))["cases"]
    keys = [ORIGINAL, SELECTED, ROTATED] if "--sample" in sys.argv else [ORIGINAL, *cases]
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = {pool.submit(replay, k, folder): k for k in keys}
        records = {}
        for task in as_completed(jobs):
            key = jobs[task]
            records[key] = task.result()
            print(key, records[key]["routes"], flush=True)
    pair = compare_scenes(*(read(folder / (k + ".json")) for k in (ORIGINAL, SELECTED)))
    save(folder / "comparison.json", pair)
    save(folder / "manifest.json", dict(archive="../docs/layout/layout18/evidence.zip",
         archiveSha256=sha256(ARCHIVE.read_bytes()).hexdigest(), records=dict(sorted(records.items()))))
    if "--publish" in sys.argv:
        save(EXAMPLE, pair)


if __name__ == "__main__":
    main()
