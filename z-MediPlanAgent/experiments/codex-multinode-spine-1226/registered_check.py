"""Reconstruct only the registered provisional coordinates. Run from z-MediPlanAgent."""
from hashlib import sha256
import json
import sys

from landing import WORK, HERE, read193, inputs, subgraph, replay
sys.path.insert(0, str(HERE))
from verify import _readback, evaluate
from draw import render


def checked_write(path, data):
    if path.exists():
        assert json.loads(path.read_bytes()) == data
    else:
        replay.save(path, data)


def _compare(graph, sizes, witness):
    comparison = WORK / "spread2/0.json"
    diagnostic = json.loads(comparison.read_bytes())
    assert graph == diagnostic["graph"] and sizes == diagnostic["sizes"]
    assert witness["partial_state"] == diagnostic["placement"]["state"]
    same = ("boxes", "gates", "landing_intervals", "chosen", "seed")
    for k in same:
        assert witness[k] == diagnostic["placement"][k]
    return dict(same_as="spread2/0.json", matched=list(same)+["graph", "sizes", "partial_state → state"],
                source_sha256=sha256(comparison.read_bytes()).hexdigest())


def run(tag="projected-distribute-193", name="registered-193", option=""):
    study = WORK / tag / "study.json"
    receipt = json.loads(study.read_bytes())
    p, d, groups = read193(tag)
    old_problem, original = inputs(193)
    assert p == old_problem and d == receipt["compiled"]
    trial = receipt["geometry_trial"]
    ctl = trial["control"]
    first = trial["search"]["events"][0]["position"]
    proposal = first["partition"]["joint_macro"]["capacity_refinement"]["joint_receivers"]
    witness = proposal["witness"]
    network = d["staff_network"]
    placed = set(witness["boxes"])
    assert placed == set(proposal["nodes"])
    graph = subgraph(d["graph"], placed, gates=True)
    sizes = {k: d["sizes"][k] for k in graph["nodes"]}
    checks = _compare(graph, sizes, witness) if not option else dict(
        selected=proposal["selected"], same_problem=True, original_graph=network["source"])
    assert ctl["pitch"] == network["pitch"] and witness["seed"] == ctl["seed"]
    result = evaluate(p, graph, sizes, witness, ctl["pitch"], witness["seed"], network["nodes"],
                      original=original["graph"])
    evidence = _readback(result, d, groups)
    terminals = {group["h"]["work"]: group["h"]["feedback"]["service"]
                 for key, group in groups.items() if key in evidence.get("rigid_after_release", {})}
    assert sorted(terminals) == evidence.get("released_together", [])
    assert sorted(evidence["known"]) == sorted(proposal["selected"])
    result["projected_terminals"] = terminals
    review = WORK / tag / "verified-local.json"
    # Normalize immutable receipt tuples and Counter subclasses before comparison.
    checked_write(review, json.loads(json.dumps(result, allow_nan=False)))
    figure = HERE / (name + ".png")
    render(p, graph, result, figure)
    summary = result["summary"]
    print(summary)
    print("work only", terminals)
    if "diagnostic_grids" in result:
        print("grid", result["diagnostic_grids"][-1]["seed"] if summary["columns"] else "none")
    print("pending full groups", {key: (q["joint"], q["joint_no_overlap"])
                                  for key, q in evidence.get("rigid_after_release", {}).items()})
    report = dict(
        reproduce=f".venv/Scripts/python.exe -B -X utf8 experiments/{HERE.name}/registered_check.py" + option,
        scope="Only the registered first joint_receivers.witness supplies geometry. Independent diagnostic "
              "supports do not undo a failed assembly. All temporary work ends are released together. "
              "Remaining rigid groups get all eight poses per verified offer on the 0.1 m grid, "
              "against frozen other cells and both receivers. This is a necessary condition only.",
        study=tag, study_sha256=sha256(study.read_bytes()).hexdigest(), control=ctl,
        input_checks=checks,
        joint_budget=witness["budget"], used=witness["deterministic"], full_status=first["status"],
        full_plan="plan" in trial, projected_terminals=terminals, summary=summary,
        geometry_receipt=f"{tag}/{review.name}", receipt_sha256=sha256(review.read_bytes()).hexdigest(),
        figure=figure.name, figure_sha256=sha256(figure.read_bytes()).hexdigest(),
        registered=evidence)
    print(name, report["figure_sha256"])
    return report


if __name__ == "__main__":
    if len(sys.argv) == 1:
        target = HERE / "checkpoints/projected-fronts.json"
        checked_write(target, run())
    elif sys.argv[1:] == ["far"]:
        target = HERE / "checkpoints/far-fronts.json"
        checked_write(target, run("far-outreach-193", "registered-far-193", " far"))
    elif sys.argv[1:] == ["sector"]:
        target = HERE / "checkpoints/sector-fronts.json"
        checked_write(target, run("cost-sector-193", "registered-sector-193", " sector"))
    elif sys.argv[1:] == ["counter"]:
        target = HERE / "checkpoints/counter-fronts.json"
        checked_write(target, run("counter-services-193", "registered-counter-193", " counter"))
    else:
        raise ValueError("expected no argument, far, sector or counter")
    print(target.name, sha256(target.read_bytes()).hexdigest())
