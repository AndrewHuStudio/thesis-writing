"""Offline regression on isolated copies. No calls to a provider or a live task."""

import json, os, shutil, sys
from pathlib import Path
from hashlib import sha256

W = Path("workspace/acceptance/13-1224").resolve()
ROOT = W / "offline-contract"
RUN = W / "reestimate" / "session"
ATTEMPTS = (14, 15, 16, 17, 21, 22, 23, 24)
NETWORK = []


def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "urllib.Request", "http.client.connect"):
        NETWORK.append(event)
        raise PermissionError("network disabled")
    if event == "sqlite3.connect" and str(args[0]) != ":memory:":
        if not Path(args[0]).resolve().is_relative_to(ROOT):
            raise PermissionError("clones only")
    if event == "open" and isinstance(args[0], str) and Path(args[0]).name in {".env", "local.env"}:
        raise PermissionError("no credentials")


if __name__ == "__main__":
    sys.addaudithook(offline)
    os.environ.update(
        MEDIPLAN_BUILDING_EXPERIMENT="brief09",
        MEDIPLAN_HANDOFF_EXPERIMENT="contacts11b",
        MEDIPLAN_ROOM_TARGETS="programme-area/1",
        MEDIPLAN_ACCESS_MODEL="Frequency",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        MEDIPLAN_SCALE_RUN="denied",
    )

from core.store import Store
from core.tools import ToolError
from core.runtime import error_receipt
from agents.brief_design import organize
from tools.group_brief import BRIEF, ORG
from tools.campus_patterns import patterns


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def original(n):
    event = json.loads((RUN / "decisions.jsonl").read_text("utf8").splitlines()[n - 7])
    assert event["n"] == n
    return json.loads(event["actions"][0]["arguments"])


def clone(src, dest, expected):
    assert not dest.exists() and dest.resolve().is_relative_to(ROOT)
    assert not Path(str(src) + "-wal").exists() and digest(src) == expected
    shutil.copyfile(src, dest)
    assert digest(dest) == expected
    return Store(dest)


def submitted():
    # The fourth tool in each sequence was denied before validation.
    work = read(RUN / "inspect.json")
    assert not work["pending_nodes"] and work["status"] == "blocked"
    events = [json.loads(line) for line in (RUN / "events.jsonl").read_text("utf8").splitlines()]
    receipts = [e["receipt"] for e in events if e.get("receipt", {}).get("tool") == "organize_ground_floor"]
    assert len(receipts) == len(ATTEMPTS)
    return {n: x["error"]["code"] for n, x in zip(ATTEMPTS, receipts)}


def attempt(fn, *args, **kwargs):
    try:
        data = fn(*args, **kwargs)
    except ToolError as e:
        return error_receipt(e)
    return {"ok": True, "data": data}


def baseline(folder, store):
    b = store.read([BRIEF])[BRIEF]
    assert b[0] == 2 and not store.read([ORG])[ORG][0]
    recorded = submitted()
    result = {}
    for n in ATTEMPTS:
        rec = dict(actual=recorded[n])
        if n not in (17, 24):
            response = attempt(organize, original(n), store.read, prior=patterns())
            assert not response["ok"] and response["error"]["code"] == recorded[n]
            rec["replay"] = response["error"]
        else:
            assert recorded[n] == "permission_denied"
        result[n] = rec
    save(folder / "baseline.json", result)
    print(recorded)


from tools.decisions13 import check_public
from tools.demand13 import assess, verified
from tools.group_brief import STUDY
from tools.brief09 import program
from core.model import encode


def workload(over=True):
    # First row-set is a research transcription of the model's stated assumptions, not new model output.
    base = original(9)
    if over:
        first, returns = [72, 54, 54], [28.8, 21.6, 21.6]
        label = "离线转录第13次验收 r2，全部回诊同窗。"
    else:
        first, returns = [10, 7, 7], [3, 2, 2]
        label = "模拟正例。独立到诊24人，同一小时另有7次回诊。非真实业务或模型修订。"
    demand = [
        dict(activity=name, first=x, returns=y, per_room_hour=4, utilization=0.9)
        for name, x, y in zip(("内科诊室", "外科诊室", "耳鼻喉科诊室"), first, returns)
    ]
    return base | dict(
        peak_hour=sum(first),
        capacity=dict(basis=label, without_consult=0, demand=demand),
        decision=label,
        assumptions=label,
    )


def sample(n):
    # Explicitly simulated structural decisions for exercising validation, not a corrected real draft.
    old = original(n)
    d = old["concept"]
    raw = d.pop("structure")
    d["network"] = "parent_links"
    if n == 21:
        d["public"][0]["services"] = ["PUB"]
        d["links"] = [["cl1", "dxl"], ["cl2", "dxl"], ["cl2", "rxw"]]
    pair = ["wing_i", "dxlab"] if n == 14 else ["cl1", "east"]
    d["loops"] = [raw["returns"][0] | dict(between=pair)]
    d["geometry"] = dict(axes=raw["axes"][:1], exterior=[dict(node="main", side=0, use="forecourt", depth=6)])
    if n == 14:
        d["geometry"]["bands"] = [dict(trunk="wing_i", services=["IM"], axis=1, side=1)]
    del old["respond_to"]
    old["review"] = [{k: e[k] for k in ("id", "action", "reason")} for e in old["review"]]
    old["decision"] = "离线机制验证，研究者提供回路两端。没有选案。"
    return old


def check_drafts(store, folder):
    b = store.read([BRIEF])[BRIEF][1]
    checks = {}
    for n in ATTEMPTS:
        x = original(n)["concept"]
        if not all(k in x["structure"] for k in ("bands", "exterior", "depth", "axes", "returns", "routes")):
            checks[n] = "missing fields"
            continue
        rec = attempt(check_public, x, set(b["problem"]["services"]))
        checks[n] = rec.get("error")
        print(n, checks[n] and checks[n]["message"][:174])
    save(folder / "separate.json", checks)
    assert "ret_c" in checks[14]["affected_entities"] and "rt1" in checks[21]["affected_entities"]
    assert "PUB0" in checks[21]["affected_entities"]
    assert not attempt(verified, b)["ok"]
    fail = attempt(program, workload(), store.read, capacity=True)
    assert fail["error"]["code"] == "capacity"
    print(fail["error"]["message"])
    save(folder / "capacity.json", fail)


from experiments.campus import offline_revision13 as prior
from agents.scale_design import safe_payload
from layout_engine.validation import fingerprint
from layout_engine.form_intent import public_network


def finish(status):
    return "finish", dict(status=status, message="隔离接口验证。仅记录脚本驱动的实际工具结果。")


def delegate(role, **scope):
    return "delegate", dict(agent=role, task_scope=scope, assignment="离线脚本验证本版交接与约束。")


class Simulation(prior.Offline):
    name = "offline-contract-regression"

    def complete(self, messages, definitions, publish):
        assert len(self.actions) < 28
        safe_payload(messages, definitions)
        spec = json.loads(messages[0]["content"].split("Current task completion standard: ")[-1])
        role = spec["task_type"]
        view = spec["project_work"]
        v = view["revisions"]
        tools = {d["function"]["name"]: d["function"] for d in definitions}
        calls = [row for row in self.actions if row["task"] == role]
        step = len(calls)
        if role == "ground_delivery":
            if not step:
                name, args = self.delegation()
            elif v[BRIEF] != 2:
                name, args = finish("blocked")
            elif v[ORG] == 0 and step == 1:
                name, args = delegate("topology", operation="organize", brief_revision=2)
            elif v[STUDY] == 0 and v[ORG] == 1 and step == 2:
                name, args = delegate("layout", operation="compose", organization_revision=1)
            elif (
                step == 3
                and v[STUDY] == 1
                and v[ORG] == 1
                and view["feedback"]["candidate"] is None
                and not view["layout_response"]["obsolete"]
            ):
                name, args = delegate("topology", operation="organize", brief_revision=2)
                response = view["layout_response"]
                conflicts = response["attempts"][0]["feedback"]["structure"]["conflicts"]
                assert {t["node"] for t in conflicts} == {"wing_i", "main"}
                args["assignment"] = (
                    f"按试排 r1 的真实回执 {response['receipt'][:12]} 调整 {conflicts[0]['unit']} 进深并复核到达厅轴长。"
                )
            elif step == 4 and v[ORG] == 2 and v[STUDY] == 1:
                name, args = delegate("layout", operation="compose", organization_revision=2)
                args["assignment"] = "重算修订后的组织 r2 并复核试排 r1 的进深冲突。"
            else:
                name, args = finish("blocked")
        elif role == "requirements":
            if step < 2:
                name, args = "program_ground_floor", workload(step == 0)
                assert v[BRIEF] == 1 and "capacity" in tools[name]["parameters"]["required"]
            else:
                assert "program_ground_floor" not in tools
                name, args = finish("completed" if v[BRIEF] == 2 else "blocked")
        elif role == "topology":
            if view["completion_check"]["ready"]:
                name, args = finish("completed")
            elif "consult_access" in tools:
                name, args = "consult_access", dict(brief_revision=2)
            elif "organize_ground_floor" in tools:
                name = "organize_ground_floor"
                tries = sum(row["action"] == name and row["v"][ORG] == v[ORG] for row in calls)
                assert tries < 2
                if v[ORG]:
                    args = sample(14)
                    resp = view["layout_response"]
                    args.update(
                        expected_revision=1,
                        feedback=dict(
                            study=resp["study"], receipt=resp["receipt"] if tries else "wrong-digest"
                        ),
                    )
                    args["concept"]["geometry"].pop("axes")
                    args["decision"] = (
                        "模拟收到两项冲突后释放进深和到达厅轴长意图，保留回路与全部实际角色约束。"
                    )
                elif tries == 0:
                    args = sample(21)
                else:
                    args = sample(14)
                    args["concept"]["geometry"]["depth"] = [dict(node="wing_i", axis=1, bays=0.25)]
                    args["decision"] = "受控进深冲突，仅用于离线验证 Layout 回执。"
            else:
                name, args = finish("blocked")
        elif role == "layout" and "study_ground_floor" in tools:
            name, args = "study_ground_floor", dict(
                seed=1,
                expected_revision=v[STUDY],
                organization_revision=v[ORG],
                decision="离线测试，按当前组织试排。",
            )
        else:
            name, args = finish("completed" if view["completion_check"]["ready"] else "blocked")
        token = f"offline-design-{len(self.actions)}"
        self.actions.append(dict(task=role, visible=sorted(tools), action=name, call=token, v=v))
        save(self.case / (token + ".json"), self.actions[-1])
        return dict(
            role="assistant",
            content="",
            tool_calls=[dict(id=token, type="function", function=dict(name=name, arguments=encode(args)))],
        )


def exercise(folder):
    db = folder / "project.sqlite3"
    store = clone(W / "offline-revision/snapshot.sqlite3", db, read(W / "offline-revision/inputs.json")["db"])
    os.environ["MEDIPLAN_HANDOFF_EXPERIMENT"] = "decisions13"
    prior.ROOT = ROOT
    ident = read(W / "continuation/preflight.json")["task"]
    before = prior.cli(folder, "before", ["inspect", ident])
    assert before["budget"]["used"] == 9
    old = store.read([BRIEF])[BRIEF][1]
    sim = Simulation(folder, before, "success")
    result = prior.cli(
        folder,
        "response",
        [
            "resume",
            ident,
            "--message",
            "离线脚本验证容量、组织、试排反馈和修订。所有回复模拟，禁止做真实交付。",
        ],
        sim,
    )
    after = prior.cli(folder, "after", ["inspect", ident])
    assert before["task_id"] == after["task_id"] == result["task_id"]
    assert before["work_id"] == after["work_id"] == result["work_id"]
    assert old == store.read_revision(BRIEF, 1)[0]
    events = [
        json.loads(t) for t in (folder / "response.log").read_text("utf8").splitlines() if t.startswith("{")
    ]
    receipts = [x["receipt"] for x in events if x["kind"] == "tool_result"]
    errors = [x["error"] for x in receipts if not x["ok"]]
    val = store.read([BRIEF, ORG, STUDY])
    summary = dict(
        simulated=True,
        network=NETWORK,
        unchanged_r1=True,
        steps=len(sim.actions),
        revisions={k: r[0] for k, r in val.items()},
        delivery=after["delivery"],
        errors=errors,
    )
    print(summary["revisions"], [e["code"] for e in errors])
    save(folder / "run.json", summary)
    assert val[BRIEF][0] == 2
    b = verified(val[BRIEF][1])
    assert b["problem"]["brief"]["consultation"]["contacts"] == 31
    assert [e["code"] for e in errors][:2] == ["capacity", "graph"]
    assert val[ORG][0] == 2 and val[STUDY][0] == 2 and not after["delivery"]["current"]
    outcomes = []
    for i in range(1, val[ORG][0] + 1):
        o = store.read_revision(ORG, i)[0]
        z = o["intent"]
        preview = o["graph_preview"]["graph"]
        edges = {frozenset(pair) for pair in public_network(preview).edges}
        assert edges == {frozenset(pair) for pair in z["building"]["structure"]["routes"]}
        assert all(x["id"] not in public_network(preview) for x in z["building"]["back"])
        assert set(b["problem"]["rooms"]) <= preview["nodes"].keys()
        assert z["respond_to"]["study"] == i - 1
        if i == 2:
            prior_study = store.read_revision(STUDY, 1)[0]
            assert z["respond_to"]["receipt"] == fingerprint(prior_study["response"])
            assert "feedback_source" in [e["code"] for e in errors]
        st = store.read_revision(STUDY, i)[0]
        assert st["sources"][ORG] == i and st["intent"]["binding"] == z["binding"]
        outcomes.append(
            dict(
                revision=i,
                rooms=len(b["problem"]["rooms"]),
                nodes=len(preview["nodes"]),
                relations=len(preview["relations"]),
                structure=z["building"]["structure"],
                prior=z["selection"],
                response_to=z["respond_to"],
                attempt=st["report"][0]["attempts"],
                feedback=st["response"],
            )
        )
    save(folder / "layout.json", outcomes)
    assert len(outcomes) == 2 and not outcomes[1]["feedback"][0]["feedback"]["structure"]["conflicts"]
    print("Verified", len(outcomes), len(sim.actions), "network", NETWORK)
    assert [e["code"] for e in errors] == ["capacity", "graph", "feedback_source"]
    assert outcomes[0]["structure"]["routes"] == outcomes[1]["structure"]["routes"]
    assert len(outcomes[0]["prior"]) == 6 and outcomes[0]["prior"] == outcomes[1]["prior"]
    assert b["problem"]["rooms"] == old["problem"]["rooms"]


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].isalnum():
        raise SystemExit("Provide a new alphanumeric output folder under offline-contract.")
    folder = ROOT / sys.argv[1]
    folder.mkdir()
    baseline_hashes = read(W / "reestimate/published.json")
    assert all(digest(Path(p)) == h for p, h in baseline_hashes.items())
    store = clone(
        W / "cold/project.sqlite3",
        folder / "actual-copy.sqlite3",
        read(W / "reestimate/proof3/核验.json")["db_sha256"],
    )
    baseline(folder, store)
    check_drafts(store, folder)
    exercise(folder)
    assert not NETWORK
    assert all(digest(Path(p)) == h for p, h in baseline_hashes.items())
    save(folder / "integrity.json", dict(unchanged=len(baseline_hashes), network=NETWORK))
