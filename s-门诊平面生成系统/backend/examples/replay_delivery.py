"""Replay signed generation and model ablations through the production JSON pipe."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent


def pipe(runtime, mode, request, *, reject=False):
    proc = subprocess.run([sys.executable, "-X", "utf8", str(runtime / "run.py"), mode, "--pipe"],
                          input=json.dumps(request, ensure_ascii=False), capture_output=True, encoding="utf-8",
                          env=dict(os.environ, MEDIPLAN_RESOURCE_ROOT=str(BACKEND.parents[1]), PYTHONDONTWRITEBYTECODE="1"),
                          timeout=240)
    rows = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    if not rows:
        raise RuntimeError(proc.stderr)
    last = rows[-1]
    if reject:
        assert proc.returncode and last.get("kind") == "error", last.get("status")
        return last
    if proc.returncode or last.get("kind") != "result":
        raise RuntimeError(last.get("message") or last.get("error") or str(last)[:600])
    return last


def signed_zone(runtime, example, enabled):
    graph = pipe(runtime, "topology", dict(input=example, generation_target="single_zone", use_gcn=enabled))["topology"]
    for item in (graph.get("requirements_review") or {}).get("items", []):
        graph = pipe(runtime, "topology", dict(previous=graph, base_checksum=graph["checksum"],
                     review_requirement=dict(item_id=item["id"], choice="adopt")))["topology"]
    request = dict(**example["site"], program=example["brief"], topology=graph, confirmed_topology=graph["checksum"])
    report = pipe(runtime, "run", request)["report"]
    assert report["topology"]["selected_design"]["checksum"] == graph["checksum"]
    assert report["status"] == "completed" and len(report["layout"]["rooms"]) == 4
    pipe(runtime, "run", dict(request, confirmed_topology="stale"), reject=True)
    return {tuple(sorted(d["pair"])) for d in report["layout"]["doors"]}, report["prediction"]


def run(runtime):
    os.environ.setdefault("MEDIPLAN_RESOURCE_ROOT", str(HERE.parents[2]))
    sys.path.insert(0, str(runtime))
    from orchestration.concept_generation import concept_basis
    from integrations.resources import LAYOUT_WEIGHTS, RELATION_WEIGHTS, VOCABULARY
    from hashlib import sha256
    fixture = json.loads((HERE / "community_concept.json").read_text(encoding="utf-8"))
    example = json.loads((HERE / "outpatient_topology.json").read_text(encoding="utf-8"))["input"]
    baseline = {k: example[k] for k in ("site", "brief")}
    off, _ = signed_zone(runtime, baseline, False)
    on, prediction = signed_zone(runtime, baseline, True)
    assert on - off == {("P01", "S01")} and len(off) == 4 and len(on) == 5
    graphs = [pipe(runtime, "topology", dict(floor_draft=fixture["floor"], research=fixture["research"],
                                            use_gcn=flag))["topology"] for flag in (False, True)]
    def access(g):
        return {c["id"]: sorted(e["pair"] for e in c["edges"] if e["kind"] == "access" and
                                all(not x.startswith("@") for x in e["pair"])) for c in g["alternatives"]}
    graph = graphs[1]
    model = graph["model"]["access_gcn"]
    assert len(access(graph)) == 4 and access(graphs[0]) == access(graph)
    assert len(model["types_by_id"]) == 4 and len(graph["candidates"]) == 6
    assert not any(c["nominated"] for c in graph["candidates"]) and graph["selected"] == "separated"
    proof = concept_basis(fixture["floor"], graph, "central")
    request = dict(floor=fixture["floor"], topology=graph, concept_authorization=proof)
    report = pipe(runtime, "run", request)["report"]
    verification = report["verification"]
    assert report["status"] == "completed" and len(report["layout"]["rooms"]) == 14
    assert verification["geometry"] and verification["standards"] == "pending" and verification["entry"]["source"] == "marked"
    assert verification["candidate_id"] == report["topology"]["selected_design"]["selected"] == "central"
    assert verification["relations"] and verification["routes"]
    for invalid in [dict(proof, candidate_id="separated"), dict(proof, floor_revision="expired"),
                    {"action": "generate_concept", "version": graph["checksum"]}]:
        pipe(runtime, "run", dict(request, concept_authorization=invalid), reject=True)
    # A 0.23 client may replay a graph-only authorization if the selected graph itself is feasible.
    from orchestration.concept_generation import revise_concept_candidate
    revised = revise_concept_candidate(fixture["floor"], graph, dict(base_checksum=graph["checksum"],
                                       candidate_id="central", reason="兼容性回放"))
    legacy = dict(action="generate_concept", version=revised["checksum"])
    compatible = pipe(runtime, "run", dict(request, topology=revised, concept_authorization=legacy))["report"]
    assert compatible["verification"]["candidate_id"] == revised["selected"]
    return dict(legacy_selected=compatible["verification"]["candidate_id"], four_rooms=dict(off=len(off), on=len(on), added=sorted(on-off)),
                fourteen_rooms=dict(mapped=len(model["types_by_id"]), pairs=len(graph["candidates"]), nominated=0,
                                    alternatives=len(access(graph)), preferred=graph["selected"], built=verification["candidate_id"],
                                    floor_revision=proof["floor_revision"], topology_checksum=proof["version"],
                                    checked_relations=len(verification["relations"]), rooms=len(report["layout"]["rooms"])),
                models={p.name + ":" + p.parent.name: sha256(p.read_bytes()).hexdigest()
                        for p in (RELATION_WEIGHTS, LAYOUT_WEIGHTS, VOCABULARY)},
                geometry_selection=prediction.get("candidate_selection"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=BACKEND)
    args = parser.parse_args()
    print(json.dumps(run(args.runtime.resolve()), ensure_ascii=False, indent=2))
