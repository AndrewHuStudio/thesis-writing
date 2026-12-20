"""Data provenance and controlled programme transfers. No source plan coordinates enter the solver."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import networkx as nx
from shapely import Polygon, union_all

from tools.medigraph import DATASETS, REPO
from core.store import Store
from core.workspace import ACCEPTANCE
from experiments.layout05_cases import program, instance_plan
from experiments.layout05_scale import call, evaluate, run, write
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.spatial_topology import SPATIAL_TOPOLOGY


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def survey(source):
    files = source["files"]
    for record in files.values():
        if sha256((REPO / record["path"]).read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError("Manifest digest mismatch: " + record["path"])
    doc = read(REPO / files["annotation"]["path"])
    key = source["sample_id"]
    spaces = doc["spaces"]
    graph = nx.Graph()
    rooms = [r for r in spaces if r["type"] != "courtyard"]
    graph.add_nodes_from(r["id"] for r in rooms)
    graph.add_edges_from(
        (r["source"], r["target"])
        for r in doc["relations"]
        if r["type"] == "access" and r.get("openings") and r["source"] in graph and r["target"] in graph
    )
    entrances = {r["id"]: r["target"] for r in doc["relations"] if r["type"] == "entrance"}
    reachable = set().union(
        *(nx.node_connected_component(graph, k) for k in entrances.values() if k in graph)
    )
    scale = {"55": 25.4 * 200 / 266.0904, "64": 5000 / 466, "72": None}[key]
    record = dict(
        sample=key,
        name=source["project"],
        files=files,
        floor_index=source["floor"],
        counts=source["annotation_counts"],
        types=dict(Counter(r["type"] for r in spaces)),
        courtyards=[r["id"] for r in spaces if r["type"] == "courtyard"],
        cores=[r["id"] for r in spaces if r["type"] == "vertical_core"],
        programme=[{k: r.get(k) for k in ("id", "name", "type", "level", "area_ratio")} for r in rooms],
        entrances=entrances,
        from_any_opening_graph=len(reachable),
        estimated_mm_px=scale,
        not_located=[r["id"] for r in doc["relations"] if r["type"] == "access" and not r.get("openings")],
        services=[r["id"] for r in doc["relations"] if r["type"] == "service"],
        prior_use="no match by name in Layout reports, exposure unknown",
        metric_delivery=False,
    )
    # Evaluate the quality of annotation coverage separately. Never pass the union or interior vertices downstream.
    polygons = [Polygon(r["polygon_px"]) for r in rooms]
    footprint = union_all(polygons)
    record.update(
        annotation_components=len(getattr(footprint, "geoms", [footprint])),
        overlap_px2=sum(g.area for g in polygons) - footprint.area,
    )
    if scale:
        record["estimated_total_m2"] = sum(g.area for g in polygons) * scale**2 / 1e6
    return record


def transfer(record):
    """A synthetic single-entry topology using the surveyed functional inventory and area shares only."""
    items = [s for s in record["programme"] if s["type"] not in {"vertical_core", "corridor", "vestibule"}]
    case = program(len(items) + 2, "A")
    case.update(source=f"survey-derived {record['sample']}", factor="functional inventory only")
    patch = case["patch"]
    prototype = deepcopy(patch["nodes"][2])
    patch["nodes"] = patch["nodes"][:2]
    template = case["brief"]["rooms"][0]
    case["brief"]["rooms"] = []
    patch["relations"] = patch["relations"][:1]
    patch["circulation"] = []
    patch["entrance_assignments"][0]["target_node_ids"] = []
    case["project"]["minimum_waiting_seats"] = 0
    site = case["project"]["layout_site"]
    site["boundary"]["origin"] = dict(kind="test_assumption", reference="Constructed comparison site")
    case["brief"]["summary"] = "原功能清单概念转译，估计尺度和构造场地，保留未定房名。"
    for s in items:
        key = s["id"]
        name = s["name"] or "名称未核"
        target = max(0.5, round(record["estimated_total_m2"] * s["area_ratio"] * 2) / 2)
        room = deepcopy(template)
        room.update(
            id=key,
            name=name,
            count=dict(value=1, status="project_record", basis="单个标注功能记录"),
            unit_net_m2=dict(
                value=target, status="assumption", basis="面积占比乘图面估算合计，取最近0.5平方米，仅试排"
            ),
        )
        case["brief"]["rooms"].append(room)
        node = deepcopy(prototype)
        node.update(id=key, name=name, room_id=key, quantity=1)
        node["semantics"].update(type=s["type"], level="open_space" if s["type"] == "hall" else "room")
        patch["nodes"].append(node)
        patch["relations"].append(
            dict(id="L" + key, from_id="spine", to_id=key, kind="access", via_ids=[], basis_ids=["task"])
        )
        patch["entrance_assignments"][0]["target_node_ids"].append(key)
        if s["type"] in ("consultation", "treatment", "hall"):
            patch["circulation"].append(
                dict(
                    id="flow" + key,
                    kind="patient",
                    route=["west", "spine", key],
                    basis_ids=["task"],
                    description="试排单入口诊疗与厅室路径",
                )
            )
    patch["instance_plan"] = instance_plan(patch)
    return case


def revision(t):
    """Keep dirty transport separate. Replace three direct openings by a dedicated branch and via paths."""
    new = deepcopy(t)
    branch = "soiled_branch"
    spine = "dirty_spine"
    node = next(r for r in t["nodes"] if r["id"] == spine)
    new["nodes"].append(node | dict(id=branch, name="污物侧收集支廊", basis_ids=["transfer"]))
    new["basis"].append(
        dict(
            id="transfer",
            kind="design_judgment",
            reference=None,
            statement="A33–35 为设计推导。按 brief_flow 及 C_work、C_dirty 保留污物独立出口与后场分隔，改经独立支廊收集。",
        )
    )
    for row in new["relations"]:
        if row["id"] in ("A33", "A34", "A35"):
            row.update(kind="via", via_ids=[branch], basis_ids=["transfer"])
    for key in (spine, "treatment", "observation", "sample"):
        new["relations"].append(
            dict(
                id="branch_" + key,
                kind="access",
                from_id=branch,
                to_id=key,
                via_ids=[],
                basis_ids=["transfer"],
            )
        )
    for row in new["circulation"]:
        if row["kind"] == "soiled_material" and row["route"][0] in ("sample", "treatment", "observation"):
            row["route"].insert(1, branch)
            row["basis_ids"].append("transfer")
    for row in new["entrance_assignments"]:
        if row["id"] == "E_dirty":
            row["transit_node_ids"].append(branch)
    patch = {k: new[k] for k in ("nodes", "relations", "basis", "circulation", "entrance_assignments")}
    patch["instance_plan"] = instance_plan(new, t)
    return patch


def conflict(dest):
    dest.mkdir(parents=True)
    row = next(r for r in read(ACCEPTANCE / "layout01-20261211/joint-inputs.json") if r["case"] == "change")
    db = dest / "control.sqlite3"
    with closing(
        sqlite3.connect((ACCEPTANCE / row["database"]).resolve().as_uri() + "?mode=ro", uri=True)
    ) as src:
        with closing(sqlite3.connect(db)) as copy:
            src.backup(copy)
    store = Store(db)
    store.seed({"project": {"layout_site": row["site"]}})
    calls = []
    for stage in ("original", "revised"):
        folder = dest / stage
        folder.mkdir()
        state = store.read(["project", "design_brief", "spatial_topology"])
        write(folder / "input.json", state)
        outcome = evaluate(store, folder, "auto", calls)
        write(folder / "outcome.json", outcome)
        print(stage, outcome["status"])
        if stage == "original":
            n, top = state["spatial_topology"]
            args = dict(expected_revision=n, brief_revision=row["brief_revision"], patch=revision(top))
            call(store, PUBLISH_TOPOLOGY, SPATIAL_TOPOLOGY, args, calls)
            write(dest / "calls.json", calls)
    write(dest / "calls.json", calls)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    dest = args.directory
    dest.mkdir(parents=True, exist_ok=False)
    conflict(dest / "conflict")
    samples = read(DATASETS / "manifest.json")["samples"]
    for case in ("64", "55", "72"):
        row = survey(next(r for r in samples if r["sample_id"] == case))
        write(dest / (case + ".json"), row)
        if row["estimated_mm_px"]:
            result = run(dest / case, transfer(row), "balanced")
            print(case, result["instances"])


if __name__ == "__main__":
    main()
