"""Recompute dataset counts, candidate coverage, event totals and as-built audits."""

from collections import Counter
from hashlib import sha256
import json
from core.store import Store
from layout_engine.validation import fingerprint, measure
from layout_engine.use import inspect, compare_arrivals
from tools.group_design import handoff
from tools.group_brief import STUDY, BRIEF, ORG, FLOOR
from tools.spatial_advice import audit, predict, pairs
from tools.medigraph import DATASETS
from .sites import ROOT, frozen


def read(path):
    return json.loads(path.read_bytes())


def training():
    split = read(DATASETS / "splits.json")
    train = set(split["partitions"]["train"])

    def items(file):
        raw = (DATASETS / file).read_bytes()
        if sha256(raw).hexdigest() != split["assets_sha256"][file]:
            raise ValueError("training asset mismatch: " + file)
        for row in map(json.loads, raw.splitlines()):
            if row["sample_id"] in train:
                yield row

    nodes = {(v["sample_id"], v["space_id"]): v for v in items("space_semantics.jsonl")}
    clinic = {
        k
        for k, v in nodes.items()
        if v["type"] == "consultation" and v["scope"] == "outpatient" and v["level"] == "room"
    }
    hosted = {
        (r["sample_id"], a)
        for r in items("access_review/direct_access.jsonl")
        for link in r["access"]
        for a, b in [link, link[::-1]]
        if (r["sample_id"], a) in clinic and nodes[r["sample_id"], b]["type"] in ("hall", "corridor")
    }
    priors = read(DATASETS.parents[1] / "z-MediPlanAgent/docs/layout12/priors.json")
    if set(priors["ids"]) != train:
        raise ValueError("training plan ids changed")
    samples = read(DATASETS / "manifest.json")["samples"]
    checked = []
    for sample in samples:
        if sample["sample_id"] in train:
            ref = sample["files"]["annotation"]
            path = DATASETS.parents[1] / ref["path"]
            if sha256(path.read_bytes()).hexdigest() != ref["sha256"]:
                raise ValueError("annotation changed " + sample["sample_id"])
            checked.append(sample["sample_id"])
    return dict(
        train=len(train),
        checked=checked,
        clinic=len(clinic),
        direct=len(hosted),
        main=priors["arrival"]["main"],
        seed=split["seed"],
    )


def coverage(size):
    p = frozen(size)
    ids = {k for k, r in p["rooms"].items() if r["kind"] == "consultation"}
    out = {}
    for name in ["Frequency", "MLP", "GCN"]:
        values = []
        for public in [0, 1]:
            file = ROOT / f"{size}-{name}-{public}.json"
            if not file.exists():
                file.write_text(json.dumps(predict(p["rooms"], name, public)), "utf8")
            raw = read(file)
            values.append(
                dict(
                    pairs=len(pairs(raw)),
                    clinics=len({k for e in pairs(raw) for k in e} & ids),
                    frozen=raw["freeze_run_sha256"],
                    model=raw["checkpoint_sha256"],
                )
            )
        out[name] = values
    return out


def checked(size, t):
    p = frozen(size)
    plan = t["plan"]
    result = measure(p, t["intent"], plan)
    usage, routes = inspect(p, t["intent"], plan, historical="journey_scope" not in t["usage"])
    if (
        result["errors"]
        or usage["errors"]
        or usage != t["usage"]
        or result["plan_id"] != t["metrics"]["plan_id"]
    ):
        raise ValueError("mismatched floor or measurement")
    return dict(p=p, plan=plan, org=t["intent"], usage=usage, check=result, routes=routes)


def history(label, size):
    base = ROOT / label
    store = Store(base / (size + ".sqlite3"))
    n = store.read([STUDY])[STUDY][0]
    for i in range(1, n + 1):
        s = store.read_revision(STUDY, i)[0]
        for j, t in enumerate(s["trials"], 1):
            if not t.get("retained"):
                yield i, j, t | dict(intent=s["intent"])


def selected(label, size):
    folder = ROOT / label
    store = Store(folder / (size + ".sqlite3"))
    project = store.read(["project"])["project"][1]
    assert project == frozen(size) | dict(spatial=True)
    scene = handoff(store)
    floor = scene["floor"]
    d = floor["delivery"]
    r = d["study_revision"]
    i = d["candidate"]
    trial = store.read_revision(STUDY, r)[0]["trials"][i - 1]
    return checked(size, trial | dict(intent=floor["intent"])) | dict(
        choice=[r, i], source=trial.get("retained", [r, i])
    )


def summary(label, size):
    folder = ROOT / label
    events = [
        json.loads(line)
        for line in (folder / (size + ".events")).read_text("utf8").splitlines()
        if line.startswith("{")
    ]
    state = read(folder / (size + ".result"))
    store = Store(folder / (size + ".sqlite3"))
    trials = list(history(label, size))
    evidence = dict(
        model=state["model"],
        status=state["status"],
        budget=state["budget"],
        requests=Counter(e["agent"] for e in events if e["kind"] == "model_request"),
        tools=Counter(e["receipt"]["tool"] for e in events if "receipt" in e),
        trial_count=len(trials),
        valid=sum(not t["errors"] for _, _, t in trials),
        solves=sum(len(t["trace"]) for _, _, t in trials),
        solver_seconds=round(sum(b["seconds"] for _, _, t in trials for b in t["trace"]), 3),
        revisions=store.read([ORG])[ORG][0],
        failures=[t["errors"][0] for _, _, t in trials if t["errors"]],
    )
    if store.read([FLOOR])[FLOOR][0]:
        info = selected(label, size)
        pred = store.read([BRIEF])[BRIEF][1]["prediction"]
        historical = "journey_scope" not in info["usage"]
        evidence["entry_probe"] = compare_arrivals(
            info["p"], info["org"], info["plan"], info["routes"], historical=historical
        )
        alternative, _ = inspect(
            info["p"], info["org"] | dict(entries={}), info["plan"], historical=historical
        )
        evidence["main_only"] = alternative["journeys"]["patient"]
        evidence.update(
            choice=info["choice"],
            source=info["source"],
            usage=info["usage"],
            plan_id=info["check"]["plan_id"],
            graph_audit=audit(pred, info["org"], info["plan"]),
            graph_input=pred["input_sha256"] if pred else None,
            site_sha256=fingerprint(frozen(size)),
        )
    return evidence


if __name__ == "__main__":
    report = dict(training=training(), coverage={size: coverage(size) for size in "SML"})
    for folder in sorted(ROOT.glob("live*")):
        report[folder.name] = {
            path.stem: summary(folder.name, path.stem)
            for path in folder.glob("*.result")
            if path.stat().st_size
        }
    (ROOT / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf8")
