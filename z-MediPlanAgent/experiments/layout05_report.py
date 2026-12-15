"""Portable Layout05 verification. With --rerun NEW_DIR, also regenerate the fixed optimized batch."""

from argparse import ArgumentParser
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from core.workspace import TEMP, prepare_workspace
from experiments.layout_acceptance import load, require, verify
from experiments.layout05_diagnostics import ARCHIVE, controls
from experiments.layout05_evidence import live, verify_live
from experiments.layout05_scale import run
from tools.layout_design import Snapshot, generate, project_input
from tools.layout_geometry.audit import fingerprint
from tools.layout_quality import assess, measure

DOC = ARCHIVE.parent / "layout05"
BATCHES = ("base05", "opt05", "transfer-original", "transfer-base", "transfer-opt")
SIZES = ("10", "20", "35")


def portable_files(root):
    for name in ("base05", "opt05"):
        yield root / (name + ".json")
        yield root / (name + ".patch")
    for batch in (*BATCHES, "controls2"):
        for path in sorted((root / batch).rglob("*")):
            if path.suffix in (".json", ".svg"):
                yield path
    yield root / "history/summary.json"


def pair(data):
    return "/".join(map(str, data or []))


def number(x):
    return "" if x is None else round(x, 5)


def summary(batch, q, *, stage="", journal=None):
    proof = q.get("publication", {})
    versions = proof.get("sources", {})
    flows = q.get("flows", {})
    reach = q.get("assignments", {})
    waits = q.get("waiting", {})
    consultations = q.get("consultation", {})
    equipment = Counter(v["status"] for v in q.get("equipment", {}).values())
    journey = q.get("journey", {}).get("lengths_m", {})
    paths = q.get("paths_m", {})
    cases = [v for k, v in journal["runs"].items() if k.startswith(stage)] if journal else []
    cost = sum((Counter(v["usage"]) for v in cases), Counter())
    times = {k: q.get(k) for k in ("solve_s", "assessment_s")}
    if journal:
        current = proof.get("study", {}).get("revision", 0)
        initial = max(
            (
                v["completion"]["study"]["revision"]
                for k, v in journal["runs"].items()
                if k.startswith("design") and v["completion"]
            ),
            default=0,
        )
        for k in times:
            times[k] = sum(
                v[k]
                for v in journal["studies"]
                if (initial if stage == "revise" else 0) < v["revision"] <= current
            )
    return {
        "批次": batch,
        "输入": q.get("case", stage),
        "总实例": q.get("instances"),
        "结果": q["status"],
        "eligible": q.get("eligible"),
        "plan_delivery": q.get("plan_delivery"),
        "任务书/拓扑/平面": (
            pair(
                [
                    versions["design_brief"],
                    versions["spatial_topology"],
                    proof.get("revision") or proof["artifact"]["revision"],
                ]
            )
            if proof
            else ""
        ),
        "几何": q.get("geometry"),
        "净面积㎡": number(q.get("net_m2")),
        "占据㎡": number(q.get("occupied_m2")),
        "最大净差㎡": number(q.get("net_max_delta")),
        "越界㎡": number(q.get("outside_m2")),
        "重叠㎡": number(q.get("overlap_m2")),
        "侵占固定㎡": number(q.get("fixed_m2")),
        "有效门/全部": pair(q.get("doors")),
        "直通/需求": pair(q.get("direct")),
        "外门数": len(reach["valid_exterior_entrance_ids"]) if reach else None,
        "未达数": len(reach["missing_ids"]) if reach else None,
        "中转阻断": len(q["transit_failed"]) if reach else None,
        "患者/职工/后勤已实现": (
            pair(flows.get(k, {}).get("realized", "—") for k in ("patient", "staff", "soiled_material"))
            if flows
            else ""
        ),
        "诊室试摆": pair((sum(consultations.values()), len(consultations))) if consultations else "",
        "各厅席位/最低": " · ".join(pair([v["seats"], v["minimum"]]) for v in waits.values()),
        "设备通过/失败/未测": (
            pair(equipment[k] for k in ("passed", "failed", "not_evaluated")) if equipment else ""
        ),
        "交通占比": number(q.get("traffic_share")),
        "长宽比最大": number(q.get("aspect_max")),
        "占据连片数": q.get("components"),
        "路径中位m": number(paths.get("median")),
        "路径最长m": number(paths.get("longest")),
        "就诊见证": journey.get("n"),
        "往返中位m": number(journey.get("median")),
        "往返最长m": number(journey.get("longest")),
        "生成秒": number(times["solve_s"]),
        "评价秒": number(times["assessment_s"]),
        "工具试验或CLI秒": number(sum(v["seconds"] for v in cases) if cases else q.get("total_s")),
        "已返回模型秒": number(sum(v["model_return_s"] for v in cases)) if cases else None,
        "有用量调用": sum(v["model_calls"] for v in cases) if cases else None,
        "未报用量失败": sum(sum(v["unmetered_failures"].values()) for v in cases) if cases else None,
        "输入Token": cost.get("input_tokens"),
        "输出Token": cost.get("output_tokens"),
        "调用结局": " → ".join(v["status"] for v in cases),
        "评估SHA256": proof.get("assessment_sha256"),
    }


def collect(root, tmp):
    rows = []
    for batch in BATCHES:
        for q in load(root / batch / "results.json"):
            rows.append(summary(batch, q))
    for label in ("64", "55"):
        rows.append(summary("清单转译", load(root / "controls2" / label / "result.json")))
    rows.append(summary("原标注", dict(case="72", status="normalized_only")))
    for stage in ("original", "revised"):
        folder = root / "controls2/conflict" / stage
        data = load(folder / "input.json")
        q = load(folder / "outcome.json")
        rows.append(
            summary("K3,3", q | dict(case=stage, instances=len(data["spatial_topology"][1]["instances"])))
        )
    for n in SIZES:
        label = "live" + n
        journal, stages = live(root / label, tmp / label)
        for phase in ("design", "revise"):
            q = stages.get(phase, {"status": "no_completion"})
            rows.append(summary(label, q, stage=phase, journal=journal))
    paths = list(portable_files(root))
    with ZipFile(tmp / "evidence.zip", "w", ZIP_DEFLATED, compresslevel=9) as bundle:
        for p in paths:
            bundle.write(p, p.relative_to(root))
        for p in sorted(tmp.glob("live*/*")) + sorted(tmp.glob("live*/*/*")):
            if p.is_file():
                bundle.write(p, p.relative_to(tmp))
    with (tmp / "结果表.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), "rows", sha256((tmp / "evidence.zip").read_bytes()).hexdigest())


def check_pair(get, path):
    inputs, q = get("input"), get("result")
    require(fingerprint(inputs) == q["input_sha256"], path + " changed inputs")
    state = dict(
        project=inputs["project"], design_brief=inputs["brief"], spatial_topology=get("spatial_topology")
    )
    snapshot = Snapshot(lambda keys: {k: (1, state[k]) for k in keys})
    alt = get("study")["alternatives"][-1]
    if not alt["layout"]:
        require(q["status"] == alt["details"]["status"], path + " failure lost")
    else:
        report = assess(snapshot, alt["layout"], alt["options"]["criteria"])
        require(fingerprint(report) == fingerprint(get("assessment")), path + " changed assessment")
        require(q["eligible"] == report["summary"]["eligible"], path + " eligibility")
        if q["status"] == "published":
            issued = measure(snapshot, get("floor_layout"))
            require(fingerprint(issued) == q["publication"]["assessment_sha256"], path + " binding")
        else:
            require(not q["eligible"] and alt["layout"] == get("candidate"), path + " blocked")
    return inputs, q


def replay(path, rerun):
    if rerun:
        rerun.mkdir(parents=True, exist_ok=False)
    with ZipFile(path) as bundle:

        def read(name):
            return json.loads(bundle.read(name + ".json"))

        def get(name):
            return read(folder + "/" + name)

        frozen = read("opt05")
        for batch in (*BATCHES, "controls2"):
            labels = ("64", "55") if batch == "controls2" else [v["case"] for v in read(batch + "/results")]
            for label in labels:
                folder = batch + "/" + label
                inputs, q = check_pair(get, folder)
                if batch != "controls2":
                    require(fingerprint(inputs) == frozen["cases"][label], folder + " freeze")
                if rerun and batch in ("opt05", "transfer-opt", "controls2"):
                    current = run(rerun / folder, inputs, q["strategy"])
                    require(current["status"] == q["status"], folder + " status changed")
                    if q.get("publication"):
                        require(
                            current["publication"]["assessment_sha256"]
                            == q["publication"]["assessment_sha256"],
                            folder + " measurement changed",
                        )
        for stage in ("original", "revised"):
            folder = "controls2/conflict/" + stage
            data = get("input")
            src = Snapshot(lambda keys: data)
            versions = dict(
                project_revision=data["project"][0],
                brief_revision=data["design_brief"][0],
                topology_revision=data["spatial_topology"][0],
            )
            request, handoff, _ = project_input(src, versions)
            _, details = generate(src, request, handoff, get("study")["alternatives"][0]["options"])
            expected = get("outcome")["details"]
            require(
                details["status"] == expected["status"] == "topology_conflict"
                and details["attempts"][-1]["witness"] == expected["attempts"][-1]["witness"],
                stage + " conflict not reproduced",
            )
        for size in SIZES:
            folder = "live" + size
            log = get("execution")
            require(fingerprint(get("input")) == frozen["commissions"][size], folder + " input changed")
            require(log["floors_stale"] == [True, False], folder + " revision history changed")
            require(len({r["task_id"] for r in log["runs"].values()}) == 1, "Different CLI threads")
            for phase in ("design", "revise"):
                group = [v for k, v in log["runs"].items() if k.startswith(phase)]
                completed = [v for v in group if v["completion"]]
                require(len(completed) == 1, folder + " missing or ambiguous " + phase + " completion")
                receipt = completed[-1]
                proof = receipt["completion"]
                actors = {
                    c["role"]
                    for v in group
                    for c in v["calls"]
                    if c["tool"] == "measure_floor_layout"
                    and c["ok"]
                    and c.get("assessment_sha256") == proof["assessment_sha256"]
                    and c.get("revision") == proof["artifact"]["revision"]
                }
                require(actors == {"layout", "lead"}, "Missing independent receipts")
                versions = proof["sources"] | dict(
                    layout_study=proof["study"]["revision"], floor_layout=proof["artifact"]["revision"]
                )
                state = {k: (v, get(phase + "/" + k), False) for k, v in versions.items()}
                report = verify_live(state, receipt)
                require(fingerprint(report) == fingerprint(get(phase + "/assessment")), folder + " replay")
                print(folder, phase, proof["instances"], proof["assessment_sha256"])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path, help="Internal export from a completed local workspace")
    parser.add_argument("--rerun", type=Path, help="New output directory for fixed optimization cases")
    args = parser.parse_args()
    prepare_workspace()
    verify(ARCHIVE)
    diagnostics = controls()
    expected = load(DOC / "after.json")
    for key, item in diagnostics.items():
        require(item == expected[key], "Diagnostic changed: " + key)
    require(diagnostics["control"]["eligible"] and not diagnostics["P1"]["eligible"], "P1")
    require(diagnostics["P2"]["eligible"], "P2")
    if args.collect:
        with TemporaryDirectory(dir=TEMP) as temp:
            output = Path(temp)
            collect(args.collect, output)
            replay(output / "evidence.zip", args.rerun)
            for key in ("evidence.zip", "结果表.csv"):
                (DOC / key).write_bytes((output / key).read_bytes())
    else:
        replay(DOC / "evidence.zip", args.rerun)


if __name__ == "__main__":
    main()
