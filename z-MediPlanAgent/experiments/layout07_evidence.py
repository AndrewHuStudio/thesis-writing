"""Archive selected evidence without copying project databases, credentials or raw model conversations."""

from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
from itertools import combinations
from statistics import median
from importlib.metadata import version
import csv
import json
import sys
from shapely import affinity, union_all
from core.workspace import ROOT as SOURCE
from experiments.layout07_trials import get, ROOT, write
from tools.layout_design import polygon
from tools.layout_geometry.audit import fingerprint
from tools.layout07.units import PRIOR

OUT = SOURCE / "../docs/layout/layout07A"


def run_record(folder, tag):
    folder = ROOT / folder
    events = [
        json.loads(s)
        for s in (folder / (tag + ".events")).read_text("utf8").splitlines()
        if s.startswith("{")
    ]
    data = get(folder / (tag + ".out"))
    steps = [
        dict(
            agent=a["agent"],
            tool=a["receipt"].get("tool"),
            ok=a["receipt"]["ok"],
            error=a["receipt"].get("error", {}).get("code"),
        )
        for a in events
        if a["kind"] == "tool_result"
    ]
    failures = [a["message"] for a in events if a["kind"] == "model_failed"]
    return dict(
        folder=folder.name,
        run=tag,
        tool_evidence=steps,
        failures=failures,
        **{k: data[k] for k in ("status", "model", "budget", "stop_reason")},
    )


def silhouette(rows):
    shapes = []
    for r in rows:
        g = union_all([polygon(v) for v in r["spaces"]])
        shapes.append(affinity.translate(g, -g.centroid.x, -g.centroid.y))

    def overlap(a, b):
        return (a & b).area / (a | b).area

    def variants(s):
        for angle in range(0, 360, 90):
            r = affinity.rotate(s, angle, origin=(0, 0))
            yield r
            yield affinity.scale(r, -1, 1, origin=(0, 0))

    sim = [[max(overlap(a, v) for v in variants(b)) for b in shapes] for a in shapes]

    def median_iou(ids):
        return round(median(sim[a][b] for a, b in combinations(ids, 2)), 4)

    selected = [0]
    while len(selected) < 5:
        selected.append(
            min(
                (i for i in range(len(rows)) if i not in selected),
                key=lambda i: max(sim[i][s] for s in selected),
            )
        )
    return dict(
        centered=round(median(overlap(a, b) for a, b in combinations(shapes, 2)), 4),
        dihedral=median_iou(range(len(rows))),
        spread_indices=selected,
        spread=median_iou(selected),
    )


def equal_sample(k):
    controls = []
    for mode, rows in get(ROOT / "joint" / (k + "06.json")).items():
        study = get(ROOT / "baseline" / k / mode / "study.json")
        controls.extend(study["alternatives"][r["candidate"] - 1]["layout"] for r in rows if "cost" in r)
    assert len(controls) == 5
    folder = ROOT / "joint" / k
    log = get(folder / "log.json")[:-1]
    all07 = [
        get(folder / f"r{r['revision']:02}.json")["floor"]
        for r in sorted(log, key=lambda r: r["candidate"])
    ]
    return dict(
        all5_06=silhouette(controls),
        all07_by_cost=silhouette([get(folder / f"r{r['revision']:02}.json")["floor"] for r in log]),
        first5_07=silhouette(all07[:5]),
        best5_07=silhouette([get(folder / f"r{v:02}.json")["floor"] for v in range(1, 6)]),
    )


def table(verified):
    with (OUT / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as file:
        w = csv.writer(file)
        w.writerow(
            [
                "场地",
                "方案",
                "普通往返中位米",
                "普通最长米",
                "含挂号取药中位米",
                "含挂号取药最长米",
                "室外接近米",
                "交通占比",
                "占地平方米",
                "外轮廓米",
                "占地除以外包矩形",
                "围院平方米",
                "临外诊室",
                "诊室试摆通过",
                "诊室数",
                "设备检查",
                "设备未通过",
                "候诊试排A",
                "候诊试排B",
                "候诊试排C",
                "直开候诊厅诊室",
                "接公共厅服务房数",
                "药房与取药区共墙米",
                "穿其他候诊厅的行程",
                "通行图独立环数",
                "清洁间与污物暂存共墙对数",
                "试验代价",
            ]
        )
        for k, data in verified.items():
            for name, m in data["rows"].items():
                w.writerow(
                    [
                        k,
                        name,
                        m["median_m"],
                        m["longest_m"],
                        m["extended"]["median_m"],
                        m["extended"]["longest_m"],
                        m["exterior_approach_m"],
                        m["traffic_share"],
                        m["occupied"],
                        m["perimeter"],
                        m["fill"],
                        m.get("court_m2", 0),
                        m["external_clinics"],
                        m["fit"],
                        m["clinics"],
                        m["equipment"],
                        m["equipment_failed"],
                        *m["seats"],
                        m["clinic_on_hall"],
                        m["public_on_hub"],
                        m["pharmacy_wall"],
                        m["via_other_hall"],
                        m["cycles"],
                        m["clean_waste_touch"],
                        m["cost"],
                    ]
                )


def package():
    verified = get(ROOT / "verified.json")
    table(verified)
    runs = [
        run_record(d, t)
        for d, t in [
            ("live1", "design"),
            ("live2", "design"),
            ("live2", "restart"),
            ("live3", "design"),
            ("live4", "design"),
        ]
    ]
    files = sorted(
        set(
            p
            for pat in [
                "experiments/layout07*.py",
                "tools/layout07/*.*",
                "agents/*.py",
                "mediplan.py",
                "tests/test_layout07*.py",
                "tests/test_layout_contract.py",
                "prompts/*.md",
            ]
            for p in SOURCE.glob(pat)
        )
    )
    manifest = dict(
        priors=PRIOR,
        tests=(ROOT / "regression3.txt").read_text("utf-16").strip().splitlines()[-1],
        models=runs,
        python=sys.version,
        versions={n: version(n) for n in ("shapely", "networkx", "ortools", "PyMuPDF")},
        files={p.relative_to(SOURCE).as_posix(): sha256(p.read_bytes()).hexdigest() for p in files},
        overlap={k: equal_sample(k) for k in "MN"},
    )
    write(ROOT / "review.json", manifest)
    trials = get(ROOT / "joint/M/options.json")["alternatives"]
    for n in (4, 5, 10):
        patch = get(ROOT / f"transfer/{n}/input.json")["patch"]
        assert trials[n - 1]["patch"] == {k: v for k, v in patch.items() if k != "instance_plan"}
    archive = OUT / "evidence.zip"
    patterns = [
        "baseline/*/*/*.json",
        "transfer/*/*.json",
        "joint/*.json",
        "joint/*/*.json",
        "pilot*/*.json",
        "series1/H/options.json",
        "series1/pre_H.json",
        "live2/recovery.json",
        "freeze.json",
        "verified.json",
        "review.json",
        "final/H/log.json",
        "*ring*.json",
    ]
    with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=8) as z:
        for p in sorted(set(p for pattern in patterns for p in ROOT.glob(pattern))):
            raw = p.read_text("utf8")
            assert "Authorization: Bearer" not in raw
            z.writestr(p.relative_to(ROOT).as_posix(), json.dumps(json.loads(raw), ensure_ascii=False))
    with ZipFile(archive) as z:
        assert z.testzip() is None
        for name in z.namelist():
            assert fingerprint(json.loads(z.read(name))) == fingerprint(get(ROOT / name))
        print(len(z.namelist()), archive.stat().st_size, manifest["overlap"], manifest["tests"])


if __name__ == "__main__":
    package()
