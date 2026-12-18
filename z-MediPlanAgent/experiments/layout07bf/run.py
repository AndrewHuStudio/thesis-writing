"""Publish through actual tools. Keep every eligible trial and each independently measured issue."""

from functools import partial
import json
from time import perf_counter
from core.artifacts import validate_value
from core.store import Store
from tools.design_brief import DESIGN_BRIEF
from tools.layout07 import EXPLORE, OPTIONS, ADOPT, REALIZE
from tools.layout07.network import flow_review
from tools.layout07.proposal import quality
from tools.layout_embedding import formal_graph
from tools.layout_geometry.audit import fingerprint
from tools.layout_tools import STUDY, FLOOR_LAYOUT, PUBLISH, inspect, verify_current
from tools.layout_units import service_project
from tools.spatial_topology import SPATIAL_TOPOLOGY
from experiments.layout05_scale import call, write
from . import ROOT
from .cases import job


def get(path):
    return json.loads(path.read_text("utf8"))


def design(store, folder, case, rev, log):
    if rev == 1:
        store.seed(dict(project=case["project"]))
    else:
        store.commit(f"project{rev}", key="project", expected_revision=rev - 1, value=case["project"])
    store.commit(
        f"brief{rev}",
        key="design_brief",
        expected_revision=rev - 1,
        value=case["brief"],
        validate=partial(validate_value, "design_brief", DESIGN_BRIEF),
        dependencies=DESIGN_BRIEF.dependencies,
    )
    write(folder / "input.json", case)
    call(
        store,
        EXPLORE,
        OPTIONS,
        dict(
            expected_revision=rev - 1,
            project_revision=rev,
            brief_revision=rev,
            decision="分区、交通与使用质量联合比选",
        ),
        log,
    )
    options = store.read(["layout_options"])["layout_options"][1]
    write(folder / "options.json", options)
    return options


def issue(store, folder, case, pins, rev, choice, log):
    number = choice["candidate"]
    common = dict(expected_revision=rev - 1, options_revision=pins, candidate=number, brief_revision=pins)
    call(
        store,
        ADOPT,
        SPATIAL_TOPOLOGY,
        dict(**common, decision=f"方案{number}，按权限和就诊路径审核，工具复验第{rev}次"),
        log,
    )
    if rev > 1:
        assert store.describe(["floor_layout"])["floor_layout"][2]
    call(
        store,
        REALIZE,
        STUDY,
        dict(**common, project_revision=pins, topology_revision=rev, decision="按选案重建开口"),
        log,
    )
    check = inspect(store, dict(study_revision=rev))
    log.append(dict(tool="inspect_layout", result=check))
    assert check["recommended"] == 1
    call(
        store,
        PUBLISH,
        FLOOR_LAYOUT,
        dict(
            expected_revision=rev - 1,
            study_revision=rev,
            candidate=1,
            decision="核对来源、面积、席位、开口与行程后发布",
        ),
        log,
    )
    proof = verify_current(store, dict(revision=rev))
    log.append(dict(tool="measure_floor_layout", result=proof))
    state = store.read(["spatial_topology", "layout_study", "floor_layout"])
    row = state["layout_study"][1]["alternatives"][0]
    top = state["spatial_topology"][1]
    floor = state["floor_layout"][1]
    report = row["assessment"]
    service = row["details"]["service"]
    assert proof["eligible"] and proof["assessment_sha256"] == fingerprint(report)
    assert all(i["status"] == "passed" for i in report.get("interfaces", []))
    assert (
        proof["service_sha256"] == fingerprint(service)
        and proof["service"]["complete"] == choice["clinics"]
    )
    project = service_project(case["project"], case["brief"])
    metrics = quality(floor, report, service, formal_graph(top), project)
    flows, paths = flow_review(floor, report, service, project)
    assert all(v == choice[k] for k, v in (metrics | flows).items())
    record = dict(
        topology=top,
        floor=floor,
        proof=proof,
        metrics=choice,
        revision=rev,
        flow_sha256=fingerprint(paths),
    )
    write(folder / f"r{rev:02}.json", record)
    write(folder / "calls.json", log)
    print(folder.name, rev, number, choice["instances"], choice["longest_m"], flush=True)
    return record


def experiment(folder, case, all_candidates=True):
    started = perf_counter()
    folder.mkdir(parents=True, exist_ok=False)
    store = Store(folder / "project.sqlite3")
    log = []
    options = design(store, folder, case, 1, log)
    assert not store.read(["floor_layout"])["floor_layout"][0]
    records = []
    for rev, m in enumerate(options["comparison"], 1):
        record = issue(store, folder, case, 1, rev, m, log)
        records.append(
            dict(revision=rev, candidate=m["candidate"], geometry=record["proof"]["geometry_sha256"])
        )
        write(folder / "issued.json", records)
        if not all_candidates:
            break
    result = dict(issues=records, elapsed_s=perf_counter() - started, source=options["source_sha256"])
    write(folder / "result.json", result)
    return result


def commission(label):
    case = job(label)
    if label not in ("M", "N", "H"):
        p = case["project"]
        p["joint_program"]["hall_minima"] = {u["hall"]: u["minimum_seats"] for u in p.pop("waiting_units")}
    return case


def batch(args):
    series, label = args
    return experiment(ROOT / series / label, commission(label))


if __name__ == "__main__":
    import sys
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max_workers=5) as pool:
        for result in pool.map(batch, [(sys.argv[1], label) for label in sys.argv[2:]]):
            print(len(result["issues"]), round(result["elapsed_s"], 1))
