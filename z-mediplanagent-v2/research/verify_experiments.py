"""Verify two historical experiments in isolation. Never publish their results as V2 plans."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
# This is the last tree that still has all three archived outline documents.
REVISION = "7526bf6e0f8aac3fb0ccbfa1ae884a873daa0b80"
GRAPH = "m-MediGraph/experiments/codex-gcn-design-relations-1226"
LAYOUT = "m-MediGraph/experiments/local-pair-propagation-v1"
LEGACY = "z-MediPlanAgent"
METHODS = ("baseline", "Frequency", "MLP", "ResidualGCN", "LocalMLP", "LocalGCN")


def inputs():
    for path in ("b-任务书/片区综合医院建筑设计任务书.docx", "docs/任务书",
                 "m-MediGraph/datasets/taxonomy.json", "m-MediGraph/datasets/manifest.json",
                 "m-MediGraph/experiments/codex-gcn-organization-1226/brief.json",
                 "m-MediGraph/experiments/codex-gcn-organization-1226/brief-evidence.json",
                 f"{GRAPH}/brief_graph.py", f"{GRAPH}/briefs", f"{LAYOUT}/large_layout.py",
                 f"{LAYOUT}/large_task.json", f"{LAYOUT}/large_inference.json"):
        yield path
    for method in METHODS:
        yield f"{LAYOUT}/large_{method}.json"
    for path in ("experiments/campus/inputs", "core/*.py", "tools/*.py", "tools/*.json", "docs/layout12/priors.json",
                 "experiments/layout05*.py", "experiments/layout06_cases.py", "experiments/layout07_cases.py", "experiments/layout07bf/*.py",
                 "experiments/layout09/*.py", "experiments/layout10/*.py"):
        yield f"{LEGACY}/{path}"


def read(path):
    return json.loads(path.read_bytes())


def verify_layout(folder):
    # The legacy tools package lives only in this short-lived Python process.
    legacy = runpy.run_path(str(folder / "large_layout.py"))
    data = read(folder / "large_task.json")
    decisions = read(folder / "large_inference.json")["decisions"]
    case = legacy["G"].prepare(data["request"], central=False)
    fields = ("key", "group", "kind", "name", "count", "minimum_seats")
    schedule = [{k: row[k] for k in fields} for row in case["schedule"]]
    if (case["brief"]["rooms"] != 183 or case["required"] != data["required"]
            or case["departments"] != data["departments"] or schedule != data["schedule"]
            or set(decisions) != set(METHODS)):
        raise ValueError("historical program or methods changed")
    screens = {}
    for name in METHODS:
        output = read(folder / f"large_{name}.json")
        centres = decisions[name]["centres"]
        if output["name"] != name or output["contract"] != centres:
            raise ValueError(f"assignment mismatch: {name}")
        # Recompute the recorded screen from each archived geometry. Do not rerun optimization.
        audit = legacy["audit"](output["result"], output["cap"])
        if audit["actual_centres"] != centres or audit["brief_rooms"] != case["brief"]["rooms"]:
            raise ValueError(f"geometry assignment mismatch: {name}")
        for key in ("actual_spaces", "columns", "doors", "width_checked", "width_fail",
                    "opening_count", "open_below_2_4", "within_cap", "strict_screen"):
            if audit[key] != output["audit"][key]:
                raise ValueError(f"historical audit changed: {name}/{key}")
        screens[name] = {k: audit[k] for k in ("width_fail", "open_below_2_4", "strict_screen")}
    return {"brief_rooms": case["brief"]["rooms"], "historical_screen": screens}


def main():
    repo = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=ROOT,
                                   encoding="utf-8").strip()
    revision = subprocess.run(["git", "--no-replace-objects", "cat-file", "-e", REVISION],
                              cwd=repo, capture_output=True)
    if revision.returncode:
        raise SystemExit(f"需要含 {REVISION[:8]} 的本地 Git 历史才能复核原实验。")
    with tempfile.TemporaryDirectory(prefix="medigraph-replay-") as temp:
        work = Path(temp).resolve()
        archive = work / "inputs.zip"
        subprocess.run(["git", "--no-replace-objects", "archive", "--format=zip",
                        f"--output={archive}", REVISION, "--", *inputs()], cwd=repo, check=True)
        with ZipFile(archive) as z:
            z.extractall(work)
        graph = runpy.run_path(str(work / GRAPH / "brief_graph.py"))["main"](check=True)
        relations = {str(size): item["relation_records"] for size, item in graph.items()}
        if relations != {"116": 36, "290": 113}:
            raise ValueError("historical task graph changed")
        print(json.dumps({"revision": REVISION, "archived_relation_records": relations,
                          **verify_layout(work / LAYOUT)}, indent=2))


if __name__ == "__main__":
    main()
