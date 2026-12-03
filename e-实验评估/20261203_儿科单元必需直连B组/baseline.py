"""Replay the accepted 12 m² unit, adding one direct door using the current backend."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CONTROL = HERE.parent / "20261203_儿科单元任务书面积对照" / "12"
PAIR = ("ChildConsult.1", "ChildTreat")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def request(mode, body):
    cmd = [sys.executable, "-B", "-X", "utf8", str(ROOT / "s-门诊平面生成系统/backend/run.py"), mode, "--pipe"]
    proc = subprocess.run(cmd, input=json.dumps(body), capture_output=True, encoding="utf-8", timeout=240)
    events = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    if not events or events[-1].get("kind") != "result":
        raise RuntimeError(str(events[-1:] or proc.stderr))
    response = events[-1]["topology" if mode == "topology" else "report"]
    if proc.returncode and response.get("status") != "no_layout_found":
        raise RuntimeError(f"{mode} returned {proc.returncode}: {response.get('status')}")
    return response


def generate(output):
    output.mkdir(parents=True, exist_ok=False)
    control = read(CONTROL / "input.json")
    assert control["program"]["required_connections"] == []
    assert control["selected"] == "central"
    site = control["site"]
    brief = dict(control["program"], required_connections=[list(PAIR)])
    graph = request("topology", dict(input=dict(site=site, brief=brief), select=control["selected"], use_gcn=True))
    save(output / "input.json", dict(site=site, program=brief, selected=graph["selected"],
                                     selected_edges=graph["edges"], confirmed_topology=graph["checksum"]))
    save(output / "topology.json", graph)
    if not graph.get("handoff") or graph["selected"] != control["selected"]:
        raise RuntimeError(graph.get("handoff_reason") or "Selected topology changed")
    result = request("run", dict(**site, program=brief, topology=graph, confirmed_topology=graph["checksum"]))
    save(output / "report.json", result)
    a = read(CONTROL / "report.json")
    assert result["program"]["required_connections"] == [list(PAIR)]
    assert result["boundary"] == a["boundary"] and result["program"]["rooms"] == a["program"]["rooms"]
    assert result["prediction"]["models"] == a["prediction"]["models"]
    assert result["prediction"]["candidate_selection"] == a["prediction"]["candidate_selection"]
    assert result["prediction"]["layout_boxes_local_m"] == a["prediction"]["layout_boxes_local_m"]
    print(result["status"], json.dumps(result["attempts"], ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New B group directory")
    generate(parser.parse_args().output)
