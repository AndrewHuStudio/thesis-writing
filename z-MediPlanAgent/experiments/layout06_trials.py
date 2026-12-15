"""Formal fixed inputs. Publish the lowest eligible measured service journey in one snapshot."""

from argparse import ArgumentParser
from pathlib import Path
from time import perf_counter

from core.store import Store
from experiments.layout05_scale import call, install, write
from experiments.layout06_cases import matrix, reserve
from experiments.layout05_metrics import qualities
from tools.layout_geometry.audit import fingerprint
from tools.layout_tools import GENERATE, STUDY, PUBLISH, REPAIR, FLOOR_LAYOUT, inspect, verify_current


def trial(dest, case):
    dest.mkdir(parents=True, exist_ok=False)
    write(dest / "input.json", case)
    started = perf_counter()
    store = Store(dest / "project.sqlite3")
    calls = []
    topology = install(store, case, calls)
    assert topology["geometry_readiness"]["status"] == "ready"
    write(dest / "spatial_topology.json", topology)
    rev = 0

    def choices():
        result = inspect(store, dict(study_revision=rev))
        calls.append(dict(tool="inspect_layout", revision=rev, result=result))
        return result

    def snapshot():
        return store.read(["layout_study"])["layout_study"][1]

    def issue(tool, **kw):
        return call(store, tool, STUDY, dict(expected_revision=rev, **kw), calls)

    pin = dict(project_revision=1, brief_revision=1, topology_revision=1)
    rev = issue(
        GENERATE,
        **pin,
        strategy="balanced",
        depth_mm=5000,
        decision="对照同一拓扑的主廊或原支廊构造，检验两组候诊与入区距离"
    )
    receipt = choices()
    if receipt["alternatives"][-1].get("available_local_offsets"):
        rev = issue(REPAIR, candidate=1, decision="仅调共墙门位，保持原对照几何")
        receipt = choices()
    extra = [s for s in topology["instances"] if s["semantics"]["type"] == "corridor"]
    if len(extra) > 1:
        rev = issue(
            GENERATE,
            **pin,
            strategy="organize",
            decision="按入口和可建范围分配各区服务带，尝试相对朝向和实际公共连接"
        )
        receipt = choices()
    study = snapshot()
    write(dest / "study.json", study)
    selected = receipt.get("recommended")
    row = dict(
        instances=len(topology["instances"]),
        case=dest.name,
        source=fingerprint(case),
        study_revision=rev,
        selected=selected,
        status="not_published",
        candidates=receipt,
        solve_s=sum(d["details"].get("solve_s", 0) for d in study["alternatives"]),
        assessment_s=sum(d["details"].get("assessment_s", 0) for d in study["alternatives"]),
    )
    if selected:
        version = call(
            store,
            PUBLISH,
            FLOOR_LAYOUT,
            dict(
                expected_revision=0,
                study_revision=rev,
                candidate=selected,
                decision="逐项通过交付与服务门槛，按冻结顺序优选患者往返与交通效率",
            ),
            calls,
        )
        t = perf_counter()
        proof = verify_current(store, dict(revision=version))
        calls.append(dict(tool="measure_floor_layout", result=proof, seconds=perf_counter() - t))
        floor = store.read(["floor_layout"])["floor_layout"][1]
        chosen = study["alternatives"][selected - 1]
        result = chosen["assessment"]
        assert proof["assessment_sha256"] == fingerprint(result)
        assert proof["service_sha256"] == fingerprint(chosen["details"]["service"])
        for name, data in [("floor_layout", floor), ("assessment", result)]:
            write(dest / (name + ".json"), data)
        q = qualities(floor, result, case["project"])
        # Replace legacy fewest-hop diagnostics with the measured portal itineraries.
        q.pop("journey")
        row.update(q, status="published", service=chosen["details"]["service"], publication=proof)
    row["elapsed_s"] = perf_counter() - started
    write(dest / "calls.json", calls)
    write(dest / "result.json", row)
    print(
        dest.name,
        row["status"],
        selected,
        [
            (
                c.get("organization", c["strategy"]),
                c.get("eligible"),
                round(c.get("service", {}).get("longest_m") or 0, 1),
            )
            for c in receipt["alternatives"]
        ],
        flush=True,
    )
    return row


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    cases = {"hold": reserve()} if args.holdout else matrix()
    args.directory.mkdir(parents=True, exist_ok=False)
    for name, case in cases.items():
        trial(args.directory / name, case)
