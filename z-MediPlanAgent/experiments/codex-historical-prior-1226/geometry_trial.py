"""Independent 16-room comparison using the other experiment's unmodified public sampler."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from candidate import HERE, prepare, verify as verify_checkout
from trial import Script, STEPS, task, check, offline, FREE

DEST = HERE/"geometry"
OTHER = FREE.parent
SPEC = json.loads((HERE/"geometry_protocol.json").read_bytes())


def gate():
    verify_checkout()
    path = OTHER/"accepted/comparison.json"
    if sha256(path.read_bytes()).hexdigest() != SPEC["comparison"]:
        raise ValueError("Changed acceptance, inspect before running")
    result = json.loads(path.read_bytes())
    check(SPEC["gate"] and result["passed"] and len(result["pairs"]) == 3 and all(
        not x["isomorphic"]["trunk"] and x["passed"] for x in result["pairs"]), "free design not admitted")
    for file, pin in SPEC["files"].items():
        check(sha256((OTHER/file).read_bytes()).hexdigest() == pin, "Changed upstream "+file)


def load_sampler():
    gate()
    sys.path.append(str(OTHER))
    spec = importlib.util.spec_from_file_location("independent_sampling",OTHER/"trial.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    import verify, compare, polish, portals
    for name in ("embed","polish","portals","relations","compare","verify"):
        check(Path(sys.modules[name].__file__).resolve() == OTHER/(name+".py"), "unexpected import "+name)
    return module.trials, verify


class GeometryScript(Script):
    preference = None

    def flow(self, c, topo):
        for name, args in super().flow(c, topo):
            if name == "organize_ground_floor" and self.arm in "BD":
                args["nodes"] = args["nodes"]+[dict(id="transfer",role="patient")]
                args["public_links"] = [["arrival_main","transfer"],["transfer","arrival_side"],
                                        ["arrival_main","arrival_side"]]
                review = args["history_review"][0]
                review.update(entities=["main","side"], reason="厅廊图有环和无环均有证据，委托有影像独立到达和内科转检回诊。",
                              proposal="本次试验选择同时保留直达与经共享节点的两条公共联系，复核分流代价。")
                args["decision"] = review["proposal"]
            if name == "consult_history" and self.role == "layout" and self.arm in "CD":
                args["queries"][0] = dict(topic="space",label="hall")
            if name == "study_ground_floor" and self.arm in "CD":
                fact = self.facts["layout"][0]
                review = args["history_review"][0]
                review.update(entities=["M05:01","I06:01"], aspect_reference="q1",
                              reason="两处候诊兼有接待联系。取厅类长宽比较低分位测试较均衡的房形，"
                                     "保留委托面积、接待共墙和入口责任。历史厅类并非都用于候诊。",
                              proposal="仅向本轮两处候诊提供柔性形状参考，核对净宽和开口可用性。")
                from history_binding import shape_advice
                self.preference = shape_advice(
                    [review | dict(query=fact["query"],statistic=fact["metrics"]["aspect"])], c["rooms"])
                check(not self.preference["limited"], "preference cannot be represented")
                args["decision"] = review["proposal"]
            yield name, args


class ObservedTypes(dict):
    """Record the sampler's actual history reads without changing the returned values."""
    def __init__(self, payload):
        super().__init__(payload)
        self.calls = []

    def get(self, key, default=None):
        value = super().get(key, default)
        self.calls.append([key,value])
        return value


def save(path, value):
    with path.open("x",encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, separators=(",",":"))


def experiment(arm, seed, archive, runner, verifier, stage):
    from core.store import Store
    from mediplan import mediplan,graph_config
    from tools.access_policy import digest
    from layout_engine.validation import fingerprint
    from agents import commission_design

    check(Path(commission_design.__file__).resolve().is_relative_to(stage), "wrong registration")
    project, c, topo = task(16)
    script = GeometryScript(arm,c,topo)
    directory = DEST/f"{arm}-{seed}"
    directory.mkdir(parents=True,exist_ok=False)
    receipt = {}
    with TemporaryDirectory(dir=HERE) as tmp:
        store = Store(Path(tmp)/"work.sqlite3")
        store.seed({"project":project})
        graph = mediplan(script,store, **({} if arm=="A" else dict(history=(archive,arm))))

        def solve(p, d, ctrl):
            org = store.read(["ground_organization"])["ground_organization"][1]["intent"]
            check(p["source_contract"] == c and ctrl["global"]*ctrl["rounds"] == SPEC["global_units"],
                  "room inputs or solver budget changed")
            check(org["clinical_routes"] == topo["clinical_routes"] and org["groups"] == topo["groups"], "intent")
            check(org["required"] == c["required"] and len(org["gates"]) == 5, "contract drift")
            history = ObservedTypes(script.preference["consumer"]["types"] if script.preference else {})
            save(directory/"input.json",dict(compiled=d,intent=org))
            receipt.update(commission=digest(project),organization=org["binding"],solver_control=ctrl,
                           seed=seed,arm=arm,soft=dict(history),condition=SPEC["conditions"][arm])
            begin = perf_counter()
            rows = runner(p,d,ctrl,org,seed,dict(types=history),count=SPEC["count"])
            receipt.update(solver_seconds=round(perf_counter()-begin,4),typed_reads=history.calls)
            check([r["seed"] for r in rows] == [seed+i*1009 for i in range(SPEC["count"])], "seed drift")
            with patch.object(verifier,"PREFLIGHT",directory/"input.json"):
                for row in rows:
                    row["sampler_errors"] = row["errors"].copy()
                    if row.get("plan"):
                        row["audit"] = verifier.audit_row(row,c)
                        row["errors"] = sorted(set(row["errors"]+row["audit"]["errors"]))
                        if not row["errors"]:
                            mandatory = {r["id"] for r in row["graph"]["relations"] if r["level"]=="must"}
                            check(mandatory <= set(row["audit"]["verified"]), "missing mandatory verification")
                            check(row["plan"]["columns"] and row["binding"] == org["binding"], "missing columns")
                    row["label"] = f'{arm}  /  {row["seed"]}'
            save(directory/"attempts.json",rows)
            receipt["results_sha256"] = sha256((directory/"attempts.json").read_bytes()).hexdigest()
            return dict(errors=[] if any(not r["errors"] for r in rows) else ["no verified candidate"],
                        independent_batch=receipt["results_sha256"])

        begin = perf_counter()
        with patch("layout_engine.layer_search.solve", solve):
            state = graph.invoke(dict(goal="独立局部试验，保留临床认证阻碍", task_type="ground_delivery",
                                      task_budget=STEPS), graph_config(f"physical-{arm}-{seed}"))
        receipt.update(graph_seconds=round(perf_counter()-begin,4), evidence=state["evidence"],
                       actions=script.trace, feedback=script.feedback, status=state["status"])
        check(all(r["receipt"]["ok"] for r in state["evidence"]), state["evidence"][-1])
        data = store.read(["ground_study","floor_layout","ground_organization"])
        study = data["ground_study"][1]
        check(state["status"] == "blocked" and not data["floor_layout"][0], "invalid delivery")
        check(study.get("shape_advice") == script.preference, "injected choices differ from accepted decisions")
        check("results_sha256" in receipt and study["geometry_trial"].get("independent_batch")
              == receipt["results_sha256"], study["report"])
        check(bool(script.preference) == (arm in "CD"), "wrong geometry arm")
        check(any(v is not None for k,v in receipt["typed_reads"]) == (arm in "CD"), "prior read mismatch")
        receipt.update(report=study["report"], reviews=dict(layout=study.get("history_review",[]),
                       topology=data["ground_organization"][1].get("history_review",[])),
                       injected_after_validation=True, production_solver=False, llm_calls=0, paid_yuan=0,
                       graph_sha256=fingerprint(study["compiled"]["graph"]))
        save(directory/"registration.json",receipt)
        print("complete",arm,seed,receipt["solver_seconds"],flush=True)


if __name__ == "__main__":
    sys.addaudithook(offline)
    os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false",
                      MEDIPLAN_ACCESS_MODEL="none", MEDIPLAN_ACCESS_PACKAGE="legacy-74/1",
                      MEDIPLAN_SCALE_RUN="denied", MEDIPLAN_LAYOUT_SOLVER="occupied-cells/1")
    check(os.environ.get("PYTHONHASHSEED") == "0", "Use a fixed process hash seed")
    arm = sys.argv[1]
    check(arm in list("ABCD"), arm)
    from candidate import Z
    with TemporaryDirectory(dir=HERE) as tmp:
        root, archive = Z, None
        if arm != "A":
            root = Path(tmp)
            diff, hashes = prepare(root)
            check(diff == (HERE/"registration.patch").read_text(encoding="utf8"), "wrong patch")
            from history_service import Archive
            archive = Archive(HERE)
        runner, verifier = load_sampler()
        for seed in SPEC["seeds"]:
            experiment(arm, seed, archive, runner, verifier, root)
        gate()
