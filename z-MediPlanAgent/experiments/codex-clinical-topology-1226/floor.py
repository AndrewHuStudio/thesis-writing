"""One offline registered Layout run per arm. Refuse to overwrite a previous result."""
from collections import Counter
import json
from time import perf_counter
import sys

from cases import HERE, OUT, runtime, replay, inputs
from routes import audit
from core.store import Store
from jsonschema import validate


def floor(n, arm, label):
    frozen, args = replay.source(n)
    data = json.loads((HERE/"inputs"/f"{n}-{arm}.json").read_bytes())
    assert replay.digest([frozen,args]) == data["source_hash"]
    frozen["ground_organization"] = (1, data["organization"])
    assert replay.digest([frozen,args]) == data["input_sha256"]
    evidence = OUT / label / arm
    evidence.mkdir(parents=True, exist_ok=True)
    db = evidence / f"{n}.sqlite3"
    raw = evidence / f"{n}.json"
    outcome = HERE / "checkpoints" / f"{label}-{n}-{arm}.json"
    if any(p.exists() for p in (db, raw, outcome)):
        raise FileExistsError(label)
    store = Store(db)
    store.seed({k:v for k, (_,v) in frozen.items()})
    assert store.read(frozen) == frozen
    rt = runtime(n,store)
    assert "study_ground_floor" in rt.agents["layout"].tools
    tool = rt.tools["study_ground_floor"]
    validate(args, tool.parameters)
    print("registered", n, arm, data["input_sha256"], args, flush=True)
    start = perf_counter()
    study = tool.run(args, store.read)
    elapsed = round(perf_counter()-start,3)
    assert replay.digest([store.read(frozen),args]) == data["input_sha256"]
    trial = study["geometry_trial"] if n == 193 else study["trials"][0]
    prior = json.loads((replay.ACCEPTANCE/"codex-cleanup-1226"/"08"/"registered"/f"{n}.json").read_bytes())
    baseline = prior["study"]["geometry_trial"] if n == 193 else prior["study"]["trials"][0]
    assert trial["control"] == baseline["control"]
    searches = [trial["search"]] if n == 193 else [s["solver"] for s in study["search"]]
    turns = []
    blocked = []
    for index, search in enumerate(searches):
        blocked.append(search.get("receiver_conflicts",{}))
        for event in search.get("events",[]):
            pos = event["position"]
            cap = pos.get("partition",{}).get("joint_macro",{}).get("capacity_refinement",{})
            j = cap.get("joint_receivers",{})
            turns.append(dict(organization_variant=index, turn=event["turn"], status=pos["status"],
                              errors=event["errors"], joint_pair=j.get("service_pair"),
                              joint_nodes=j.get("nodes"), partial_status=j.get("witness",{}).get("status"),
                              repair=cap.get("repair_scope",{}).get("conflicts",[])[:3]))
    metadata = dict(n=n, arm=arm, input_sha256=data["input_sha256"], original=data["source_hash"],
                    topology=data["organization"]["intent"]["binding"], graph=data["variants"],
                    model=frozen["design_brief"][1]["prediction"]["model"],
                    seed=trial["control"]["seed"], control=trial["control"], seconds=elapsed,
                    errors=trial["errors"], floor_errors=study["trials"][0]["errors"],
                    plan="plan" in trial, status=Counter(t["status"] for t in turns))
    replay.save(raw,dict(metadata=metadata, study=study))
    actual = None
    if "plan" in trial:
        p,d = inputs(n, revised=arm=="new")
        if n != 193:
            d = study["intent"]
        actual = audit(p,d,trial["plan"])
    replay.save(outcome, dict(**metadata, receipt=str(raw.relative_to(replay.ACCEPTANCE)),
                              rounds=turns, blocked=blocked, measured=actual,
                              unresolved=study["report"] if actual is None or n==193 else actual["review_errors"]))
    print(n, arm, elapsed, metadata["status"], metadata["errors"], "plan", metadata["plan"], flush=True)


if __name__ == "__main__":
    floor(int(sys.argv[1]), sys.argv[2], sys.argv[3])
