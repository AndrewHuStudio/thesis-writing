"""One multiprocessing-safe arm per invocation. This script can only run offline preflight."""
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from candidate import HERE, Z, ENTRY, prepare, verify

STEPS = 20
SEED = 17
FREE = HERE.parent/"codex-free-design-1226/frozen.json"
PIN = "6ec1f421f9740f6346ec0437c4033853df4d61c272c1b8220a0db6226c9708e1"
CONTROL = dict(seed=SEED, max_steps=STEPS, access_model="none", solver="off", solver_budget=0,
               endpoint=None, paid_requests=0, tracing=False, controller="offline-script/1")


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "http.client.connect", "urllib.Request"}:
        raise PermissionError("external access disabled")


def check(ok, details):
    if not ok:
        raise AssertionError(str(details)[:1500])


def task(n):
    if n == 16:
        from tools.commission_contract import compile_project
        raw = FREE.read_bytes()
        check(hashlib.sha256(raw).hexdigest() == PIN, "Frozen local brief changed")
        frozen = json.loads(raw)
        c = compile_project(frozen["project"])
        check(c == frozen["contract"], "Contract compilation changed")
        return frozen["project"], c, frozen["organization"]
    from briefs import get_task
    return get_task(n)


def delegate(role, operation, goal, **revision):
    return "delegate", dict(agent=role, assignment=goal, task_scope=dict(operation=operation, **revision))


def ask(*queries):
    return "consult_history", dict(revision=1, queries=list(queries))


def cite(fact, metric, entities, action, reason, proposal):
    check(fact["status"] == "available", fact)
    check(metric in fact["metrics"], (metric, fact["metrics"].keys()))
    return dict(id=fact["evidence"], metric=metric, entities=entities, action=action,
                reason=reason, proposal=proposal)


def record(name, args):
    return dict(role="assistant", content="", tool_calls=[dict(id=name, type="function",
                function=dict(name=args[0], arguments=json.dumps(args[1], ensure_ascii=False)))])


class Script:
    """Reads the *model-visible* receipts. These proposals are manual test fixtures, not an LLM."""
    name = "offline-historical-contract-test"

    def __init__(self, arm, c, topo):
        self.arm = arm
        self.steps = self.flow(c, topo)
        self.facts = {}
        self.trace = []
        self.violations = []
        self.feedback = False
        self.prompts = set()
        self.handoff_seen = False
        self.role = "lead"

    def flow(self, c, topo):
        done = "finish", dict(status="completed", message="已记录此版离线委托输入。")
        stop = "finish", dict(status="blocked", message="临床与几何认证未完成；保留原版，不交付平面。")
        revision = dict(expected_revision=0, decision="冻结任务书与审批条件不变，脚本仅验证接口。")
        yield delegate("analyst", "program", "复核委托与房表，不补造行程")
        self.role = "analyst"
        yield "program_ground_floor", dict(**revision, project_revision=1, contract_sha256=c["source_contract_sha256"])
        yield done
        self.role = "lead"
        yield delegate("topology", "organize", "复核候诊、服务组与各入口联系", brief_revision=1)
        self.role = "topology"
        yield "consult_access", dict(brief_revision=1)
        top = dict(**revision, brief_revision=1, **topo)
        entities = list(c["entrances"])
        if self.arm in ("B", "D"):
            yield ask(dict(topic="network"), dict(topic="waiting"),
                      dict(topic="unit", label="svg", contains=["consultation"]))
            network, wait, unit = self.facts["topology"]
            top["history_review"] = [
                cite(network, "cycle_rank", entities, "prefer",
                     "厅廊图的环数有差异，值得并列核对中转和直达。保留本版已声明的各入口职责。",
                     "按实际到访顺序比较多节点与直接接入，避免把历史环数当成本案目标。"),
                cite(wait, "direct_consults", list(c["groups"]), "reject",
                     "候诊厅记录的直连数不能证明服务人数或分诊范围。",
                     "拒绝由直连数推定配额，沿用委托的服务归属并单核到访顺序。")]
        yield "organize_ground_floor", top
        yield done
        self.role = "lead"
        yield delegate("layout", "compose", "按当版组织检查可建范围与预检限制", organization_revision=1)
        self.role = "layout"
        study = dict(**revision, organization_revision=1)
        if self.arm in ("C", "D"):
            queries = [dict(topic="space", label="hall/wait"), dict(topic="coverage")]
            if self.arm == "D":
                queries.append(dict(topic="entrance"))
            yield ask(*queries)
            wait, coverage = self.facts["layout"][:2]
            study["history_review"] = [
                cite(wait, "aspect", list(c["groups"]), "prefer",
                     "候诊长宽比分布可用于比较不同空间形状，尚无本案几何实现。",
                     "保留不同深宽和分散程度的比较，要求按服务范围核验到达与穿行。"),
                cite(coverage, "rectangularity", entities, "reject",
                     "标注覆盖并集未必是建筑边界，可建范围也不等于全层轮廓。",
                     "请保留不同公共连接方式，不能从覆盖矩形度锁定外形或入口位置。")]
        elif self.arm == "B":
            yield ask(dict(topic="entrance"), dict(topic="interface", label="hall"))
            entries, interfaces = self.facts["layout"]
            study["history_review"] = [
                cite(entries, "hops_to_hall", entities, "reject",
                     "无权限的历史图跳数不能证明本案行程。", "请分别核对各角色授权与临床到访。"),
                cite(interfaces, "outside_links", list(c["groups"]), "prefer",
                     "跨组接口值得单独核查，共墙不能说明人员通行。",
                     "请说明共享设施归属和可穿行界面，并核实分诊范围。")]
        yield "study_ground_floor", study
        yield stop
        self.role = "lead"
        yield delegate("topology", "organize", "读取 Layout 返回的版本和阻碍，保留原组织待复核。", brief_revision=1)
        self.role = "readback"
        yield stop
        self.role = "lead"
        yield stop

    def complete(self, messages, tools, publish):
        receipt = {}
        if messages[-1]["role"] == "tool":
            receipt = json.loads(messages[-1]["content"])
            check(receipt.get("ok"), receipt)
            if receipt.get("tool") == "consult_history":
                data = receipt["data"]
                check(data["role"] == self.role, "wrong role")
                self.facts[self.role] = data["records"]
        call = next(self.steps)
        available = {t["function"]["name"]: t["function"] for t in tools}
        check(call[0] in available, (self.role, call[0], list(available), str(receipt)[:400]))
        system = messages[0]["content"]
        if "consult_history" in available:
            if self.role not in ("topology", "layout") or self.arm == "A":
                self.violations.append(self.role)
            props = available["consult_history"]["parameters"]["properties"]
            topics = props["queries"]["items"]["properties"]["topic"]["enum"]
            from history_service import permitted
            check(set(topics) == set(permitted(self.arm)), topics)
        if "当 consult_history 可用时" in system:
            self.prompts.add(self.role)
        if call[0] == "consult_access":
            check("consult_history" not in available, "prior permission was bypassed")
        if self.role == "layout" and "organization_evidence" in system:
            self.handoff_seen = True
        if self.role == "readback":
            work = json.loads(system.split("Current task completion standard: ")[-1])["project_work"]["contract"]
            self.feedback = work.get("layout_feedback", False)
        size = len(json.dumps([messages, tools], ensure_ascii=False, separators=(",",":")).encode())
        self.trace.append(dict(role=self.role, action=call[0], available=sorted(available), bytes=size))
        return record(f"offline{len(self.trace)}", call)


def run(root, arm, n, archive, output):
    from core.store import Store
    from tools.access_policy import digest
    from mediplan import graph_config, mediplan
    import agents.commission_design as registration

    check(Path(registration.__file__).resolve() == root / ENTRY, "Registration source mismatch")
    check(Path(sys.modules["mediplan"].__file__).resolve() == root/"mediplan.py", "Entry source mismatch")
    project, contract, topo = task(n)
    driver = Script(arm, contract, topo)
    kwargs = {} if arm == "A" else dict(history=(archive, arm))
    with TemporaryDirectory(dir=HERE) as folder:
        store = Store(Path(folder)/"trial.sqlite3")
        store.seed({"project": project})
        begin = perf_counter()
        graph = mediplan(driver, store, **kwargs)
        state = graph.invoke(dict(goal="同委托离线注册预检，禁止求解与平面交付",
                                  task_type="ground_delivery", task_budget=STEPS),
                             graph_config(f"history-{n}-{arm}"))
        elapsed = perf_counter()-begin
        keys = ["design_brief", "ground_organization", "ground_study", "floor_layout"]
        records = store.read(keys)
        revs = [records[k][0] for k in keys]
        check(revs == [1, 1, 1, 0] and state["status"] == "blocked", (revs, state["status"]))
        check(all(row["receipt"]["ok"] for row in state["evidence"]), "Tool failed")
        b, org, study = [records[key][1] for key in keys[:3]]
        check(b["prediction"]["status"] == "disabled" and not b["prediction"]["candidates"], "model drift")
        check(study["geometry_trial"] is None and not driver.violations, "Unexpected activation")
        check(study["intent"] == org["intent"], "Stale study")
        report = study["report"][0]
        check(report["compiler"] and "role_id_geometry_compiler" in report["errors"], report)
        reviews = dict(topology=org.get("history_review", []), layout=study.get("history_review", []))
        check(driver.handoff_seen == (arm in ("B","D")), "Topology decisions did not reach Layout")
        check(bool(driver.feedback) == (arm != "A"), "Layout feedback not visible")
        if driver.feedback:
            check(driver.feedback == dict(study_revision=1, **study["history_feedback"]), "changed feedback")
        lengths = {role: len(rows) for role, rows in reviews.items()}
        calls = {role: sum(row["tool"] == "consult_history" and row["agent"] == role
                           for row in state["evidence"]) for role in reviews}
        expected = dict(topology=int(arm in ("B","D")), layout=int(arm != "A"))
        check(calls == expected and lengths == {k:2*v for k,v in expected.items()}, (calls,lengths))
        summary = dict(n=n, arm=arm, status=state["status"], controls=CONTROL, revisions=revs,
                       input_sha256=digest(project), contract=contract["source_contract_sha256"],
                       proposal_sha256=digest(topo), organization_sha256=org["intent"]["binding"],
                       prediction_input_sha256=b["prediction"]["input_sha256"],
                       compiled=report["compiler"], blockers=report["errors"], calls=calls,
                       publication_reviews=lengths, prompt_seen={"topology","layout"} <= driver.prompts,
                       feedback_visible=bool(driver.feedback), handoff_visible=driver.handoff_seen,
                       authorization_violations=driver.violations, solver_calls=0, external_calls=0,
                       cost_cny=0, llm_calls=0, paid_tokens=0, coordinates=None, floor=None,
                       steps=len(driver.trace), graph_seconds=round(elapsed, 4),
                       maximum_request_bytes=max(x["bytes"] for x in driver.trace))
        if output:
            receipt = dict(summary=summary, actions=driver.trace, evidence=state["evidence"],
                           reviews=reviews, feedback=driver.feedback, intent=org["intent"], report=report)
            output.mkdir(exist_ok=True, parents=True)
            with (output/f"{n}-{arm}.json").open("x", encoding="utf8") as f:
                json.dump(receipt, f, ensure_ascii=False, indent=2, allow_nan=False)
        print(json.dumps(summary, ensure_ascii=False), flush=True)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("arm", choices=list("ABCD"))
    parser.add_argument("sizes", nargs="+", type=int, choices=(16,46,80,193))
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    sys.addaudithook(offline)
    os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false",
                      MEDIPLAN_ACCESS_MODEL="none", MEDIPLAN_ACCESS_PACKAGE="legacy-74/1",
                      MEDIPLAN_SCALE_RUN="denied", MEDIPLAN_LAYOUT_SOLVER="")
    verify()
    with TemporaryDirectory(dir=HERE) as temp:
        root, archive = Z, None
        if args.arm != "A":
            root = Path(temp)
            patch, hashes = prepare(root)
            check(patch == (HERE/"registration.patch").read_text(encoding="utf8"), "Candidate patch changed")
            check(hashes == json.loads((HERE/"candidate_hashes.json").read_bytes()), "Candidate source changed")
            from history_service import Archive
            archive = Archive(HERE)
        for n in args.sizes:
            run(root, args.arm, n, archive, None if args.test else HERE/"runs")
        verify()


if __name__ == "__main__":
    main()
