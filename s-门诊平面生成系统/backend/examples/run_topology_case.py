"""Replay the eight input combinations and a signed design-to-geometry handoff through the real pipe."""

import argparse
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys


BACKEND = Path(__file__).resolve().parents[1]
EXAMPLE = Path(__file__).with_name("outpatient_topology.json")
PACKET = BACKEND.parent / "contracts/examples/topology-v1.json"


def pipe(mode, request):
    completed = subprocess.run([sys.executable, "-X", "utf8", str(BACKEND/"run.py"), mode, "--pipe"],
                               input=json.dumps(request, ensure_ascii=False), capture_output=True, encoding="utf-8",
                               cwd=BACKEND, timeout=120)
    events = [json.loads(line) for line in completed.stdout.splitlines() if line.strip()]
    if completed.returncode or not events or events[-1]["kind"] != "result":
        raise RuntimeError(f"{mode} failed ({completed.returncode}): {events[-1:] or completed.stderr}")
    return events[-1].get("topology") or events[-1].get("report"), events[:-1]


def summary(graph):
    return dict(scenario=graph["scenario"], status=graph["status"], nodes=len(graph["nodes"]),
                edges=len(graph["edges"]), selected=graph["selected"], strategy=graph["strategy_note"],
                candidates=[dict(id=c["id"], nodes=len(c["nodes"]), edges=len(c["edges"]), score=c["score"],
                                 eligible=c["eligible"], metrics=c["metrics"]) for c in graph["alternatives"]],
                questions=graph["questions"], template_count=len(graph["templates"]))


def run():
    example = json.loads(EXAMPLE.read_text(encoding="utf-8"))["input"]
    combinations = ["site brief cases", "site brief", "site cases", "brief cases", "site", "brief", "cases", ""]
    matrix = {}
    for fields in combinations:
        subset = {k: example[k] for k in fields.split()}
        subset["provenance"] = {k: v for k, v in example["provenance"].items() if k in subset}
        g, _ = pipe("topology", {"input": subset, "use_gcn": False})
        matrix[g["scenario"]] = summary(g)
    first, events = pipe("topology", {"input": example, "use_gcn": False})
    selected, _ = pipe("topology", {"previous": first, "select": "central"})
    source = dict(**example["site"], program=example["brief"], topology=selected, confirmed_topology=selected["checksum"])
    plan, geometry_events = pipe("run", source)
    revised, _ = pipe("topology", dict(previous=first, feedback="希望分诊室与处置室靠近"))
    conflict = {"pair":["C01","S01"], "relation":"direct", "priority":"hard", "source":"冲突验收条件"}
    blocked, _ = pipe("topology", dict(previous=first, input={"rules":[conflict]}))
    packet = json.loads(PACKET.read_text(encoding="utf-8"))
    floor, _ = pipe("topology", {"packet": packet, "use_gcn": False})
    comparison = {k: example[k] for k in ("site", "brief")}
    off, _ = pipe("topology", dict(input=comparison, select="central", use_gcn=False))
    with_model, _ = pipe("topology", dict(input=comparison, select="central"))
    assisted_plan, _ = pipe("run", dict(**comparison["site"], program=comparison["brief"], topology=with_model,
                                        confirmed_topology=with_model["checksum"]))
    assisted_floor, _ = pipe("topology", {"packet": packet})
    floor_model = assisted_floor["model"]["access_gcn"]
    return dict(input_file=EXAMPLE.name, python=sys.version.split()[0], langgraph=version("langgraph"),
                topology_randomness="deterministic; no sampling", external_api_used=False, scenarios=matrix,
                example=dict(events=events, top_choice=summary(first), selected=selected["selected"],
                             selected_checksum=selected["checksum"], nodes=selected["nodes"], edges=selected["edges"],
                             predictions=selected["predictions"], constraints=selected["constraints"],
                             review_items=plan["topology"]["review_items"], generation_status=plan["status"],
                             geometry_events=[(e["stage"], e["status"]) for e in geometry_events if e["kind"]=="stage"],
                             rooms=plan["layout"]["rooms"], doors=plan["layout"]["doors"], attempts=plan["attempts"],
                             models=plan["prediction"]["models"], feedback=dict(reuse=revised["reuse"], rules=revised["constraints"]),
                             conflict=dict(status=blocked["status"], first_finding=blocked["checks"][0])),
                floor=dict(packet_checksum=packet["checksum"], **summary(floor), checks=floor["checks"]),
                optional_gcn=dict(status=with_model["model_status"], model=with_model["model"], rows=with_model["candidates"],
                                  rules_only_edges=off["edges"], assisted_edges=with_model["edges"],
                                  generation=assisted_plan["status"], doors=assisted_plan["layout"]["doors"],
                                  evidence=assisted_plan["topology"]["access_gcn"]),
                floor_gcn=dict(checkpoint=floor_model["sha256"], mapped=floor_model["types_by_id"],
                               unmapped=floor_model["unmapped_ids"], pairs=len(assisted_floor["candidates"]),
                               nominated=[r for r in assisted_floor["candidates"] if r["nominated"]],
                               selected=assisted_floor["selected"], selected_edges=[
                                   e for e in assisted_floor["edges"] if e.get("model_evidence")]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write results to a new UTF-8 file")
    out = parser.parse_args().out
    text = json.dumps(run(), ensure_ascii=False, allow_nan=False, indent=2)
    if out:
        with out.open("x", encoding="utf-8") as target:
            target.write(text + "\n")
        print(out)
    else:
        print(text)
