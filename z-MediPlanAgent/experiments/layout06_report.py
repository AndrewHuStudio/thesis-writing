"""Package and remeasure Layout06. No external service calls during replay."""

from argparse import ArgumentParser
from collections import Counter
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

import networkx as nx
from core.workspace import TEMP, prepare_workspace
from experiments.layout_acceptance import load, require
from experiments.layout05_scale import write, run
from experiments.layout05_diagnostics import controls
from tools.layout_tools import generate_study
from experiments.layout06_atlas import sheet
from experiments.layout06_trials import trial
from experiments.layout06_evidence import collect
from experiments.layout06_cases import matrix
from experiments.layout06_reference import reference
from tools.layout_design import Snapshot
from tools.layout_geometry.audit import fingerprint
from tools.layout_quality import measure, assess
from tools.layout_journeys import service, recommend


DOC = Path(__file__).resolve().parents[1] / "../docs/layout/layout06"
TITLES = {
    "T0": ("规则用地 · 共享主廊", "共用走廊缩短两厅距离。诊室可从主廊直达，先候诊的顺序由旅程指定。"),
    "T0b": ("同一委托 · 双区独立支廊", "两个候诊厅分别作为各区入口，分区更清晰，增加了交通占据面积。"),
    "T1": ("窄段连接 · 两翼换向", "公共交通穿过北侧连接段。两个服务区分别在两块可建区内展开。"),
    "T2": ("中央庭院 · 同侧集中", "两组避开固定庭院，在西侧并列。东侧留空，未假定必须用满场地。"),
    "T3": (
        "双入口 · 分区接近",
        "两入口分别服务各区。最长往返缩短 2.83 m，交通占比从 34.5% 增至 51.2%。两区没有共用的患者通行授权。",
    ),
    "hold": ("留出例 · 三区与前室", "南入口经独立前室接公共廊。三组分别候诊，复诊组沿庭院一侧布置。"),
    "design": ("真实委派 · 首版", "实际落位在庭院西侧，全科在南、专科在北。两厅分别旁接区廊，各实排 9 席。"),
    "revise": (
        "真实委派 · 修订",
        "新增全科诊室 08。专科移到庭院东侧，公共廊绕过庭院南侧。两厅各实排 8 席，原 22 个空间中有 21 个改变位置或形状。",
    ),
}


def connectivity(report, journey):
    """Compress unprogrammed degree-two transport, retaining functional interfaces."""
    graph = nx.Graph()
    for r in report["audit"]["spaces"]:
        graph.add_node(r["id"], kind=r["type"] if r["room_id"] or r["type"] == "entrance" else "transport")
    graph.add_edges_from(
        (d["from_id"], d["to_id"])
        for d in report["audit"]["openings"]
        if d["status"] == "valid" and d["to_id"]
    )
    for k, attr in list(graph.nodes(data=True)):
        if attr["kind"] == "transport" and graph.degree(k) == 2:
            a, b = graph[k]
            graph.remove_node(k)
            graph.add_edge(a, b)
    required = 0
    for rec in journey["records"]:
        if "start" not in rec:
            continue
        no_hall = nx.restricted_view(graph, [rec["hall"]], [])
        required += not nx.has_path(no_hall, rec["start"], rec["clinic"])
    return dict(
        articulation_services=required,
        circulation_degrees=sorted(
            graph.degree(k) for k, v in graph.nodes(data=True) if v["kind"] == "transport"
        ),
        independent_cycles=len(nx.cycle_basis(graph)),
    )


def synopsis(label, q, report, study, baseline):
    selected = q["selected"]
    chosen = study["alternatives"][selected - 1]
    method = chosen["details"].get("organization", chosen["options"]["strategy"])
    if method == "local":
        method = study["alternatives"][0]["details"]["attempts"][-1]["strategy"] + " + local"
    publication = q["publication"]
    base = baseline.get("assessment")
    old = baseline["details"]
    current = q["service"]
    info = connectivity(report, current)
    charge = q.get("tokens", {})
    areas = report["audit"]["spaces"]

    def n(v):
        return round(v, 3) if isinstance(v, float) else v

    def pair(values):
        return "/".join(str(x) for x in values)

    return {
        "编号": label,
        "正式发布": publication["eligible"],
        "现状": "已被修订取代" if label == "court-design" else "该库当前有效",
        "plan_delivery": q.get("plan_delivery", "固定输入未调用"),
        "任务书/拓扑/平面": pair(
            [
                publication["sources"]["design_brief"],
                publication["sources"]["spatial_topology"],
                publication.get("revision") or publication["artifact"]["revision"],
            ]
        ),
        "功能/交通含入口": pair(
            [sum(bool(v["room_id"]) for v in areas), sum(not v["room_id"] for v in areas)]
        ),
        "旧构造": ("通过" if base["summary"]["eligible"] else "未通过") if base else old["status"],
        "旧最长m": n(old.get("service", {}).get("longest_m")),
        "旧交通%": n(100 * old["service"]["traffic_share"]) if "service" in old else "",
        "候选号": selected,
        "构造": method,
        "总实例": len(areas),
        "净㎡": n(q["net_m2"]),
        "占据㎡": n(q["occupied_m2"]),
        "交通%": n(100 * current["traffic_share"]),
        "最大净差㎡": n(q["net_max_delta"]),
        "越界㎡": n(q["outside_m2"]),
        "重叠㎡": n(q["overlap_m2"]),
        "侵占固定㎡": n(q["fixed_m2"]),
        "有效门": pair(q["doors"]),
        "直通": pair(q["direct"]),
        "诊室试摆": pair([sum(q["consultation"].values()), len(q["consultation"])]),
        "库房试摆": pair(
            [sum(v["status"] == "passed" for v in q["equipment"].values()), len(q["equipment"])]
        ),
        "各厅席位/下限": " ".join(pair([i["seats"], i["minimum"]]) for i in q["waiting"].values()),
        "进区必经候诊的诊室数": info["articulation_services"],
        "压缩后交通节点度数": pair(info["circulation_degrees"]),
        "旅程": pair([current["complete"], current["requested"]]),
        "中位m": n(current["median_m"]),
        "最长m": n(current["longest_m"]),
        "跨厅最长往返m": n(current["cross_hall_roundtrip_m"]),
        "室外接近合计m": n(current["exterior_approach_m"]),
        "求解秒": n(q["solve_s"]),
        "候选评价秒": n(q["assessment_s"]),
        "总秒": n(q["elapsed_s"]),
        "返回模型秒": n(q.get("model_s")),
        "有用量调用": q.get("model_calls"),
        "无用量失败": q.get("model_failures"),
        "输入Token": charge.get("input_tokens"),
        "输出Token": charge.get("output_tokens"),
        "评估SHA256": publication["assessment_sha256"],
    }


def folder_name(label):
    if "-" in label:
        family, phase = label.split("-")
        return family + "/" + phase
    return ("reserved/" if label == "hold" else "after/") + label


def previous(study):
    return [row for row in study["alternatives"] if row["options"]["strategy"] in ("balanced", "local")][-1]


def all_labels(root):
    yield from matrix()
    yield "hold"
    for family in ("live", "court"):
        for phase in ("design", "revise"):
            if (root / family / phase / "result.json").exists():
                yield family + "-" + phase


def results(root, out):
    rows = []
    for label in all_labels(root):
        folder = root / folder_name(label)
        if not (folder / "result.json").exists():
            continue
        q = load(folder / "result.json")
        if not q["selected"]:
            raise ValueError("No delivery for " + label)
        study = load(folder / "study.json")
        report = load(folder / "assessment.json")
        floor = load(folder / "floor_layout.json")
        live = "-" in label
        project = load(folder / "project.json") if live else load(folder / "input.json")["project"]
        base = load(folder / "baseline.json") if live else previous(study)
        if label in TITLES or live:
            title, note = TITLES[label.split("-")[-1]]
            svg = sheet(label, title, floor, report, project, q["service"], base, note)
            (out / (label + ".svg")).write_text(svg, encoding="utf8", newline="\n")
        rows.append(synopsis(label, q, report, study, base))
    for family in ("live", "court"):
        if not (root / family / "execution.json").exists():
            continue
        log = load(root / family / "execution.json")
        if (root / family / "design/result.json").exists():
            continue
        runs = list(log["runs"].values())
        cost = Counter()
        for run in runs:
            cost.update(run["usage"])
        rows.append(
            {
                "编号": family + "-design",
                "正式发布": False,
                "现状": "未交付",
                "plan_delivery": runs[-1]["status"],
                "总秒": round(sum(v["seconds"] for v in runs), 2),
                "返回模型秒": round(sum(v["model_return_s"] for v in runs), 2),
                "有用量调用": sum(v["model_calls"] for v in runs),
                "无用量失败": sum(sum(v["unmetered_failures"].values()) for v in runs),
                "求解秒": round(sum(v["solve_s"] for v in log["studies"]), 3),
                "候选评价秒": round(sum(v["assessment_s"] for v in log["studies"]), 3),
                "输入Token": cost["input_tokens"],
                "输出Token": cost["output_tokens"],
            }
        )
    with (out / "结果表.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def package(root, out, live=True):
    out.mkdir(parents=True, exist_ok=True)
    # Export only allowlisted artifacts. Local SQLite state and event streams stay in workspace.
    if live:
        with TemporaryDirectory(dir=TEMP) as tmp:
            export = Path(tmp)
            for family in ("live", "court"):
                collect(root / family, export / family)
            write(export / "court/freeze.json", load(root / "court/freeze.json"))
            extracted = {p.relative_to(export): p.read_bytes() for p in export.rglob("*.json")}
    for name in ("after", "reserved"):
        for p in (root / name).iterdir():
            if not p.is_dir():
                continue
            ref = reference(p.name, load(p / "input.json"), load(p / "spatial_topology.json"))
            require(ref["checks"]["eligible"], p.name + " reference")
            write(p / "reference.json", ref)
    with ZipFile(out / "evidence.zip", "w", ZIP_DEFLATED, compresslevel=9) as archive:
        for filename in ["origin.json", "site06.json", "history/summary.json"]:
            archive.write(root / filename, filename)
        for name in ("before", "after", "reserved", "regression"):
            for p in sorted((root / name).rglob("*.json")):
                archive.write(p, p.relative_to(root))
        if live:
            for p, value in extracted.items():
                archive.writestr(p.as_posix(), value)
    with TemporaryDirectory(dir=TEMP) as tmp:
        read_bundle(out / "evidence.zip", Path(tmp))
        results(Path(tmp), out)


def read_bundle(path, dest):
    with ZipFile(path) as archive:
        for key in archive.namelist():
            target = (dest / key).resolve()
            require(
                target.is_relative_to(dest.resolve()) and target.suffix == ".json",
                "Unexpected archive member",
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(key))


def check_controls(root, rerun):
    folder = root / "regression"
    reference_checks = load(folder / "controls.json")
    diagnostics = controls()
    require(not diagnostics["P1"]["eligible"] and diagnostics["P2"]["eligible"], "Text or transit gate")
    require(fingerprint(diagnostics) == fingerprint(reference_checks["controls"]), "Controls changed")
    with ZipFile(DOC.parent / "layout05/evidence.zip") as archive:
        previous = json.loads(archive.read("history/summary.json"))
        new = load(root / "history/summary.json")

        def without_timing(rows):
            return [{k: v for k, v in row.items() if k != "seconds"} for row in rows]

        require(without_timing(previous) == without_timing(new), "Survey regression changed")
        for label in ("S20B", "S20_two_units"):
            case = json.loads(archive.read(f"opt05/{label}/input.json"))
            require(fingerprint(case) == fingerprint(load(folder / label / "input.json")), label + " source")
            floor = json.loads(archive.read(f"opt05/{label}/floor_layout.json"))
            expected = floor["delivery"]["assessment_sha256"]
            require(
                load(folder / label / "floor_layout.json")["delivery"]["assessment_sha256"] == expected, label
            )
            if rerun:
                outcome = run(rerun / "regression" / label, case, "balanced")
                require(outcome["publication"]["assessment_sha256"] == expected, label + " regression")
        data = json.loads(archive.read("controls2/conflict/original/input.json"))
    data["layout_study"] = (0, None)
    request = dict(
        project_revision=data["project"][0],
        brief_revision=data["design_brief"][0],
        topology_revision=data["spatial_topology"][0],
        expected_revision=0,
        decision="Check original non-planar contact requirements",
        strategy="organize",
    )
    study = generate_study(request, lambda keys: {k: data[k] for k in keys})
    failure = study["alternatives"][0]["details"]
    require(
        failure == reference_checks["K33"]
        and failure["status"] == "topology_conflict"
        and len(failure["witness"]["edges"]) == 9,
        "Missing K3,3 obstruction",
    )


def verify(root, rerun):
    manifest = load(root / "site06.json")
    key = manifest.pop("sha256")
    require(fingerprint(manifest) == key, "Changed manifest")
    require(manifest["hashes"] == load(root / "origin.json")["hashes"], "Fixture change")
    require(manifest["policy"] == load(root / "origin.json")["policy"], "Criteria change")
    require(fingerprint(load(root / "live/input.json")) == manifest["live"], "First trial input changed")
    check_controls(root, rerun)
    transport = {}
    for label in all_labels(root):
        p = root / folder_name(label)
        live = "-" in label
        data = load(p / "result.json")
        floor = load(p / "floor_layout.json")
        topo = load(p / "spatial_topology.json")
        study = load(p / "study.json")
        proof = data["publication"]
        if live:
            project = load(p / "project.json")
            brief = load(p / "design_brief.json")
            log = load(p.parent / "execution.json")
            family, phase = label.split("-")
            if phase == "revise":
                require(log["floors_stale"] == [True, False], "Previous geometry not stale")
            expected = manifest["live"]
            if family == "court":
                freeze = load(p.parent / "freeze.json")
                require(freeze["source"] == key, "Changed production tools")
                expected = freeze["input_sha256"]
            require(fingerprint(load(p.parent / "input.json")) == expected, "Commission changed")
            receipts = [c for tag, run in log["runs"].items() if tag.startswith(phase) for c in run["calls"]]
            require(
                {
                    c["role"]
                    for c in receipts
                    if c["tool"] == "measure_floor_layout"
                    and c["ok"]
                    and c.get("assessment_sha256") == proof["assessment_sha256"]
                    and c["measured"]["service_sha256"] == fingerprint(data["service"])
                    and c["measured"]["sources"] == proof["sources"]
                    and c["measured"]["revision"] == proof["artifact"]["revision"]
                }
                == {"lead", "layout"},
                "Missing receipt",
            )
        else:
            case = load(p / "input.json")
            require(fingerprint(case) == manifest["hashes"][label], label + " input")
            project, brief = case["project"], case["brief"]
        values = dict(project=project, design_brief=brief, spatial_topology=topo)
        snapshot = Snapshot(lambda keys: {k: (proof["sources"][k], values[k]) for k in keys})
        report = measure(snapshot, floor)
        require(
            fingerprint(report) == fingerprint(load(p / "assessment.json")) == proof["assessment_sha256"],
            label + " assessment",
        )
        chosen = study["alternatives"][floor["delivery"]["candidate"] - 1]
        require(
            fingerprint(chosen["assessment"]) == fingerprint(report)
            and fingerprint(chosen["layout"]) == floor["delivery"]["geometry_sha256"],
            label + " candidate",
        )
        if not live:
            ref = load(p / "reference.json")["reference"]
            ref_result = assess(snapshot, ref, [])
            reference_routes = service(ref, ref_result, project)
            require(
                ref_result["summary"]["eligible"]
                and reference_routes["complete"] == reference_routes["requested"],
                label + " reference",
            )
            require(recommend(study["alternatives"])[0] == data["selected"], label + " choice")
        journey = service(floor, report, project)
        require(
            fingerprint(journey) == fingerprint(data["service"])
            and journey["complete"] == journey["requested"],
            label + " service",
        )
        require(
            not data["transit_failed"] and all(x["status"] == "passed" for x in data["equipment"].values()),
            label + " equipment or transit",
        )
        rooms = {x["id"] for x in report["audit"]["spaces"] if x["room_id"]}
        for record in journey["records"]:
            for leg in record["legs"]:
                require(
                    rooms.intersection(leg["route"][1:-1]) <= {record["hall"]}, label + " non-public transit"
                )
        transport[label] = connectivity(report, journey)
        print(label, len(floor["spaces"]), journey["complete"], round(journey["longest_m"], 2), flush=True)
        if not live and rerun:
            current = trial(rerun / label, case)
            require(
                current["publication"]["assessment_sha256"] == proof["assessment_sha256"],
                label + " regenerated",
            )
    require(
        transport["T0"]["articulation_services"] == 0 and transport["T0b"]["articulation_services"] == 12,
        "Service interfaces did not change",
    )
    require(
        load(root / "after/T2/floor_layout.json")["delivery"]["geometry_sha256"]
        == load(root / "after/reordered/floor_layout.json")["delivery"]["geometry_sha256"],
        "Input order regression",
    )
    require(any((root / f / "revise/result.json").exists() for f in ("live", "court")), "Missing live change")
    require(
        load(root / "after/T0/input.json")["brief"] == load(root / "after/T0b/input.json")["brief"],
        "Different brief",
    )
    require(
        load(root / "after/T0/input.json")["project"] == load(root / "after/T0b/input.json")["project"],
        "Different site",
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path)
    parser.add_argument("--rerun", type=Path)
    args = parser.parse_args()
    prepare_workspace()
    if args.collect:
        package(args.collect, DOC)
    with TemporaryDirectory(dir=TEMP) as temp:
        root = Path(temp)
        read_bundle(DOC / "evidence.zip", root)
        verify(root, args.rerun)


if __name__ == "__main__":
    main()
