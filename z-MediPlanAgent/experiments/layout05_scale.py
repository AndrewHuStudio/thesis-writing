"""Run fixed programming experiments through production Store publications and readback."""

from argparse import ArgumentParser
from functools import partial
import json
from pathlib import Path
from time import perf_counter

from jsonschema import Draft202012Validator
from core.artifacts import validate_value
from core.store import Store
from core.tools import ToolError
from tools.design_brief import DESIGN_BRIEF
from tools.layout_contract import FLOOR_LAYOUT
from tools.layout_geometry import render_svg
from tools.layout_geometry.audit import fingerprint
from tools.layout_tools import GENERATE, PUBLISH, REPAIR, STUDY, inspect, verify_current
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.spatial_topology import SPATIAL_TOPOLOGY
from experiments.layout05_cases import matrix, holdout
from experiments.layout05_metrics import qualities


def write(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )


def call(store, tool, contract, args, receipts):
    Draft202012Validator(tool.parameters).validate(args)
    t = perf_counter()
    result = store.publish(
        f"{tool.name}:{args['expected_revision']}",
        key=tool.publishes,
        expected_revision=args["expected_revision"],
        request=args,
        produce=partial(tool.run, args),
        validate=partial(validate_value, tool.publishes, contract),
        dependencies=contract.dependencies,
    )
    receipts.append(dict(tool=tool.name, args=args, result=result, seconds=perf_counter() - t))
    return result["revision"]


def install(store, inputs, calls):
    store.seed({"project": inputs["project"]})
    store.commit(
        "formal",
        key="design_brief",
        expected_revision=0,
        value=inputs["brief"],
        validate=partial(validate_value, "design_brief", DESIGN_BRIEF),
        dependencies=DESIGN_BRIEF.dependencies,
    )
    args = dict(expected_revision=0, brief_revision=1, patch=inputs["patch"])
    call(store, PUBLISH_TOPOLOGY, SPATIAL_TOPOLOGY, args, calls)
    return store.read(["spatial_topology"])["spatial_topology"][1]


def sheet(floor, result, project, q, filename):
    audit = result["audit"] | {"layout": {"sha256": fingerprint(floor)}}
    routes = list(dict.fromkeys(r["flow_id"] for r in audit["circulation"]))
    note = (
        "校核范围内可交付"
        if q["eligible"]
        else "待修订 " + " / ".join(dict.fromkeys(b[0] for b in q["blocks"]))[:90]
    )
    note += f" · 交通占比 {q['traffic_share']:.1%} · 最长声明路径 {q['paths_m']['longest'] or 0:.1f} m"
    svg = render_svg(
        floor,
        audit,
        flow_ids=routes,
        fixed=project.get("fixed_objects", []),
        witnesses=result | dict(equipment=q["equipment"], note=note),
        canvas_width=max(1450, 85 * q["instances"]),
    )
    filename.write_text(svg, encoding="utf8")


def evaluate(store, dest, strategy, calls, *, force_depth=5000):
    state = store.read(["project", "design_brief", "spatial_topology", "layout_study", "floor_layout"])
    rev, project = state["project"]
    v, topology = state["spatial_topology"]
    if topology["geometry_readiness"]["status"] != "ready":
        return dict(status="not_ready", reason=topology["geometry_readiness"])
    args = dict(
        expected_revision=state["layout_study"][0],
        project_revision=rev,
        brief_revision=state["design_brief"][0],
        topology_revision=v,
        strategy=strategy,
        decision="Frozen trial of the selected circulation strategy",
        depth_mm=force_depth,
    )
    n = call(store, GENERATE, STUDY, args, calls)

    def inspect_current(n):
        data = inspect(store, dict(study_revision=n))
        calls.append(dict(tool="inspect_layout", study=n, result=data))
        return data["alternatives"][-1]

    first = inspect_current(n)
    if first.get("available_local_offsets", 0):
        n = call(
            store,
            REPAIR,
            STUDY,
            dict(
                expected_revision=n,
                candidate=first["candidate"],
                decision="Keep room polygons. Shift feasible consultation doors.",
            ),
            calls,
        )
        inspect_current(n)
    study = store.read(["layout_study"])["layout_study"][1]
    write(dest / "study.json", study)
    alternative = study["alternatives"][-1]
    result = alternative["assessment"]
    details = alternative["details"]
    timings = {
        k: sum(row["details"].get(k, 0) for row in study["alternatives"]) for k in ("solve_s", "assessment_s")
    }
    if not result:
        return dict(status=details["status"], details=details, **timings)
    layout = alternative["layout"]
    q = qualities(layout, result, project)
    write(dest / "assessment.json", result)
    if q["eligible"]:
        version = call(
            store,
            PUBLISH,
            FLOOR_LAYOUT,
            dict(
                expected_revision=state["floor_layout"][0],
                study_revision=n,
                candidate=len(study["alternatives"]),
                decision="Selected measured eligible alternative",
            ),
            calls,
        )
        start = perf_counter()
        measurement = verify_current(store, {"revision": version})
        calls.append(dict(tool="measure_floor_layout", seconds=perf_counter() - start, result=measurement))
        if measurement["assessment_sha256"] != fingerprint(result):
            raise ValueError("Independent remeasurement mismatch")
        layout = store.read(["floor_layout"])["floor_layout"][1]
        write(dest / "floor_layout.json", layout)
        q["publication"] = measurement
        q["status"] = "published"
    else:
        write(dest / "candidate.json", layout)
        q["status"] = "geometry_failed" if q["geometry"] != "passed" else "checks_blocked"
    sheet(layout, result, project, q, dest / "plan.svg")
    return q | timings


def run(dest, case, strategy):
    dest.mkdir(parents=True, exist_ok=False)
    write(dest / "input.json", case)
    records = []
    store = Store(dest / "case.sqlite3")
    start = perf_counter()
    topo = install(store, case, records)
    write(dest / "spatial_topology.json", topo)
    try:
        row = evaluate(store, dest, strategy, records)
    except ToolError as exc:
        row = dict(status="tool_failure", reason=exc.code, details=str(exc))
    row.update(
        case=dest.name,
        source=case["source"],
        strategy=strategy,
        input_sha256=fingerprint(case),
        instances=len(topo["instances"]),
        ready=topo["geometry_readiness"]["status"],
        plan_delivery="not_run_fixed_input",
        total_s=perf_counter() - start,
    )
    write(dest / "calls.json", records)
    write(dest / "result.json", row)
    print(
        dest.name,
        row["instances"],
        row["status"],
        str(row.get("blocks", row.get("reason", "")))[:70],
        flush=True,
    )
    return row


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--strategy", default="spine")
    parser.add_argument("--transfer", action="store_true")
    parser.add_argument("--only", nargs="+")
    args = parser.parse_args()
    cases = holdout() if args.transfer else matrix()
    args.directory.mkdir(parents=True, exist_ok=False)
    results = []
    for name in args.only or cases:
        results.append(run(args.directory / name, cases[name], args.strategy))
        write(args.directory / "results.json", results)


if __name__ == "__main__":
    main()
