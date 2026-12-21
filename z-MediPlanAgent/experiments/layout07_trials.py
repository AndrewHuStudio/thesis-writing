"""Reproducible batch comparison and revision replay. The separate live run is the design decision."""

from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json
import sys

from experiments.layout05_scale import call, write
from experiments.layout06_trials import trial
from experiments.layout07_cases import commission
from experiments.layout07_live import ROOT, start
from tools.layout07 import ADOPT, REALIZE, EXPLORE, OPTIONS, KEY, value
from tools.layout07.proposal import quality
from tools.layout_embedding import formal_graph
from tools.layout_geometry.audit import fingerprint
from tools.layout_tools import PUBLISH, FLOOR_LAYOUT, STUDY, inspect, verify_current
from tools.spatial_topology import SPATIAL_TOPOLOGY


def get(path):
    return json.loads(path.read_text("utf8"))


def check_frozen(require_lock=True):
    base = Path(__file__).resolve().parents[1]
    with ZipFile(base / "../docs/layout/layout06/evidence.zip") as archive:
        manifest = json.loads(archive.read("site06.json"))
    # Layout06 batch uses only unchanged tools, experiment helpers and Core.
    checks = {}
    for name, digest in manifest["files"].items():
        blob = (base / name).read_bytes()
        match = digest in [sha256(b).hexdigest() for b in (blob, blob.replace(b"\r\n", b"\n"))]
        if not match and not (name.startswith(("agents/", "prompts/")) or name == "mediplan.py"):
            raise ValueError("Changed control " + name)
        checks[name] = match
    if not require_lock:
        return manifest["sha256"]
    assert manifest["sha256"] == get(ROOT / "freeze.json")["baseline"]
    return checks


def baseline(label):
    runs = {}
    for mode in ("shared", "gate", "side"):
        dest = ROOT / "baseline" / label / mode
        if not dest.exists():
            trial(dest, commission(label, mode))
        data = get(dest / "input.json")
        assert fingerprint([data["project"], data["brief"]]) == get(ROOT / "freeze.json")["sources"][label]
        result = get(dest / "result.json")
        topo = get(dest / "spatial_topology.json")
        rows = []
        for i, r in enumerate(get(dest / "study.json")["alternatives"], 1):
            unit = dict(candidate=i, selected=result["selected"] == i)
            s = r["details"].get("service")
            if (
                r["assessment"]
                and r["assessment"]["summary"]["eligible"]
                and s
                and s["complete"] == s["requested"]
            ):
                m = quality(r["layout"], r["assessment"], s, formal_graph(topo), data["project"])
                unit.update(m, cost=value(m))
            else:
                unit["failure"] = r["assessment"]["summary"]["blocks"] if r["assessment"] else r["details"]
            rows.append(unit)
        runs[mode] = rows
    return runs


def functional_digest(topo, floor, service):
    # Retired traffic IDs cannot be reused. Keep all room identities, door interfaces and walking points.
    names = {s["id"]: s["node_id"] for s in topo["instances"] if s["room_id"] is None}

    def canonical(x):
        if isinstance(x, dict):
            return {k: canonical(v) for k, v in x.items()}
        if isinstance(x, list):
            return [canonical(v) for v in x]
        return names.get(x, x) if isinstance(x, str) else x

    walls = sorted(
        (sorted(str(names.get(d[k], d[k])) for k in ("from_id", "to_id")), sorted(d["segment"]))
        for d in floor["openings"]
    )
    return fingerprint([walls, canonical(service)])


def formal(folder, case):
    store = start(folder, case)
    calls = []

    def read(k):
        return store.read([k])[k][1]

    call(
        store,
        EXPLORE,
        OPTIONS,
        dict(
            expected_revision=0,
            project_revision=1,
            brief_revision=1,
            decision="同一任务书，组织和几何联合试排",
        ),
        calls,
    )
    options = read(KEY)
    write(folder / "options.json", options)
    assert read("spatial_topology") is None and read("floor_layout") is None
    rows = options["comparison"]
    if not rows:
        raise ValueError("See logged rejected trials")
    log = []
    sequence = rows + [rows[0]]
    for rev, m in enumerate(sequence):
        n = m["candidate"]
        args = dict(expected_revision=rev, options_revision=1, candidate=n, brief_revision=1)
        verdict = f"条件不变，档案复核第{rev+1}次，测试方案{n}的分厅服务与交通代价，非智能体选案"
        call(store, ADOPT, SPATIAL_TOPOLOGY, args | dict(decision=verdict), calls)
        stale = store.describe(["floor_layout"])["floor_layout"][2]
        if rev:
            assert stale
        call(
            store,
            REALIZE,
            STUDY,
            args | dict(project_revision=1, topology_revision=rev + 1, decision="按采纳版重新生成"),
            calls,
        )
        inspection = inspect(store, dict(study_revision=rev + 1))
        assert inspection["recommended"] == 1
        calls.append(dict(tool="inspect_layout", result=inspection))
        call(
            store,
            PUBLISH,
            FLOOR_LAYOUT,
            dict(
                expected_revision=rev,
                study_revision=rev + 1,
                candidate=1,
                decision="检查同版候诊与全部空间、门洞、通行",
            ),
            calls,
        )
        proof = verify_current(store, dict(revision=rev + 1))
        top, floor, row = (
            read("spatial_topology"),
            read("floor_layout"),
            read("layout_study")["alternatives"][0],
        )
        service = row["details"]["service"]
        actual = quality(floor, row["assessment"], service, formal_graph(top), case["project"])
        assert proof["eligible"] and proof["service_sha256"] == fingerprint(service)
        assert proof["assessment_sha256"] == fingerprint(row["assessment"])
        assert actual == {k: m[k] for k in actual}, (n, actual, m)
        record = dict(topology=top, floor=floor, proof=proof, metrics=m, revision=rev + 1)
        write(folder / f"r{rev+1:02}.json", record)
        log.append(
            dict(
                candidate=n,
                revision=rev + 1,
                invalidated_previous=bool(stale),
                service=fingerprint(service),
                functional=functional_digest(top, floor, service),
                geometry=fingerprint([{k: v for k, v in s.items() if k != "id"} for s in floor["spaces"]]),
            )
        )
        write(folder / "log.json", log)
        write(folder / "calls.json", calls)
        print(folder.name, rev + 1, n, m["cost"], flush=True)
    assert log[0]["functional"] == log[-1]["functional"]
    assert log[0]["geometry"] == log[-1]["geometry"]


def run(folder, label):
    case = commission(label)
    assert get(ROOT / "freeze.json")["sources"][label] == fingerprint([case["project"], case["brief"]])
    checks = check_frozen()
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / "control.json", checks)
    write(folder / (label + "06.json"), baseline(label))
    formal(folder / label, {"project": case["project"], "brief": case["brief"]})


if __name__ == "__main__":
    for key in sys.argv[2:]:
        run(ROOT / sys.argv[1], key)
