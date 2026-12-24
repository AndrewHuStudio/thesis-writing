"""Offline, isolated role graphs. Only model responses are scripted. No old geometries."""

import sys, os, json, time, datetime
from pathlib import Path


def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo"):
        raise PermissionError("No network for the offline handoff")
    if (
        event == "open"
        and isinstance(args[0], str)
        and any(x in Path(args[0]).parts for x in ("09-1224", "10-1224", "10B-1224"))
    ):
        raise PermissionError("Use only the frozen role inputs")
    if event == "sqlite3.connect" and "11-1224" not in str(args[0]) and str(args[0]) != ":memory:":
        raise PermissionError("Not a trial store")


if __name__ == "__main__":
    sys.addaudithook(offline)
    os.environ.update(
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        MEDIPLAN_ROOM_TARGETS="programme-area/1",
        MEDIPLAN_BUILDING_EXPERIMENT="brief09",
    )

from core.workspace import ACCEPTANCE
from core.store import Store
from agents.brief_design import runtime
from agents.layer_design import variants
from mediplan import load_prompt
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR, ALL, current
from tools.traffic_design import candidates
from tools.group_design import ARTIFACTS
from layout_engine.form_intent import public_network
from layout_engine.validation import fingerprint, measure
from layout_engine.floor_concept import failures
import networkx as nx

W = ACCEPTANCE / "11-1224"


def read(f):
    return json.loads(f.read_bytes())


def save(f, item):
    with f.open("x", encoding="utf8") as o:
        json.dump(item, o, ensure_ascii=False, allow_nan=False)


def log(s):
    print(s, flush=True)
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(str(datetime.datetime.now()) + " " + s + "\n")


def proposal(f, prior, ring, scoring, feedback, conflict):
    # The same archived allocations and clinically reviewed contacts; new role reply, no solver state.
    pool = prior["candidates"]
    template = f["allocation"]
    building = template["building"].copy()
    review = [
        dict(
            id="P52",
            a=pool["P52"][0],
            b=pool["P52"][1],
            action="prefer",
            reason="复诊与护理等候结束后可联系便民服务，作为候补，不增门",
        )
    ]
    review.extend({k: r[k] for k in ("id", "a", "b", "action", "reason")} for r in template["review"])
    assert all(pool[r["id"]][:2] == [r["a"], r["b"]] for r in review)
    pattern = "court" if ring else "lanes"
    assert prior["model"] == "Frequency" and prior["typology"][pattern]["matched"] > 0

    def limit(k, j, n):
        return dict(node=k, axis=j, bays=n)

    depth = 0.375 if conflict else 3
    ack = dict(study=0, organization=0, receipt="none")
    if feedback:
        assert not feedback["obsolete"]
        proof = feedback["attempts"][0]["feedback"]["structure"]
        hit = proof["conflicts"][0]
        assert (
            hit["node"] == "TRIAGE"
            and hit["available_m"] < hit["lower_bound_m"]
            and "depth.bays" in hit["editable"]
        )
        ack = {k: feedback[k] for k in ack}
        # Researcher's explicit revision of the permitted parameter.
        depth = 3
    s = dict(
        routes=[["MAIN", "TRIAGE"], ["TRIAGE", "CLIN"], ["MAIN", "PHARM"]],
        returns=[],
        axes=[limit("TRIAGE", 0, 2), limit("CLIN", 1, 1.5)],
        order=[dict(first="MAIN", second="TRIAGE", axis=0), dict(first="CLIN", second="TRIAGE", axis=1)],
        depth=[limit("TRIAGE", 1, depth), limit("CLIN", 0, 3)],
        wings=[limit("TRIAGE", 1, 5)],
        bands=[dict(trunk="TRIAGE", services=["SU"], axis=1, side=-1)],
        court=[],
        exterior=[],
        batch=2,
        limit=4,
        scoring=scoring,
    )
    if ring:
        s["returns"] = [dict(id=k, name=v, short=3, rank=2) for k, v in (("WALK", "院廊"), ("LINK", "联廊"))]
        s["routes"] += [["TRIAGE", "LINK"], ["LINK", "WALK"], ["WALK", "MAIN"]]
        s["court"] = [
            dict(
                fronts=["MAIN", "TRIAGE", "LINK", "WALK"],
                minimum=7.6,
                maximum=13,
                use="室外采光与导向，四边服务，不作室内捷径",
            )
        ]
    building["structure"] = s
    why = (
        "从西厅直达分诊，另沿院边分流后回到分诊"
        if ring
        else "西侧来向进入公共厅，分支处理三科、共享医技及药事回流"
    )
    typology = dict(
        pattern=pattern,
        alternative="比较直接分配与绕院分流",
        whole=why,
        reason=prior["typology"][pattern]["rule"],
        groups="外科在分诊南侧，内科及耳鼻喉也由分诊服务，医技接下一级。",
        inside="候诊作授权分配，保留窗口、观察和三类后台权限。",
    )
    return dict(
        brief_revision=1,
        expected_revision=ack["organization"],
        decision="离线研究者模拟。"
        + ("确认冲突，调整分诊服务进深至三跨。" if feedback else "受控进深冲突。" if conflict else why),
        concept=building,
        respond_to=ack,
        review=review,
        typology_review=typology,
        coordination=template["coordination"] | dict(reason="面向西侧到达，维持医护、清洁补给及污物独立接入"),
    )


class Script:
    name = "scripted-offline"

    def __init__(self, folder, f, case):
        self.folder = folder
        self.f = f
        self.case = case
        self.rows = []

    def complete(self, messages, definitions, publish):
        allowed = {x["function"]["name"] for x in definitions}
        ctx = json.loads(messages[0]["content"].split("Current task completion standard: ")[-1])[
            "project_work"
        ]
        seq = len(self.rows)
        if self.role == "topology" and seq == 0:
            name = "consult_access"
            args = dict(brief_revision=1)
        elif self.role == "topology" and seq == 1:
            prior = json.loads(messages[-1]["content"])["data"]
            feedback = ctx.get("layout_response")
            if feedback:
                save(self.folder / "feedback_seen.json", feedback)
            args = proposal(self.f, prior, self.case == "court", self.case != "off", feedback, self.challenge)
            name = "organize_ground_floor"
        elif self.role == "layout" and seq == 0:
            name = "study_ground_floor"
            args = dict(
                expected_revision=self.rev - 1,
                organization_revision=self.rev,
                decision="离线，按已发布的公共图和组团求解",
                seed=1,
            )
        else:
            assert seq <= 3
            name = "finish"
            bad = not json.loads(messages[-1]["content"])["ok"]
            failed = bad or (self.role == "layout" and ctx["feedback"]["candidate"] is None)
            args = dict(
                status="blocked" if failed else "completed",
                message="离线检查，交回冲突" if failed else "离线工具已发布候选",
            )
        assert name in allowed, (name, sorted(allowed))
        self.rows.append(dict(name=name, arguments=args))
        return dict(
            role="assistant",
            content="",
            tool_calls=[
                dict(
                    type="function",
                    id=f"offline{self.role}{self.rev}_{seq}",
                    function=dict(name=name, arguments=json.dumps(args, ensure_ascii=False)),
                )
            ],
        )

    def invoke(self, rt, role, rev, challenge=False):
        self.rows = []
        self.role = role
        self.rev = rev
        self.challenge = challenge
        scope = (
            dict(operation="organize", brief_revision=1)
            if role == "topology"
            else dict(operation="compose", organization_revision=rev)
        )
        result = rt.graph(role, child=True).invoke(dict(goal="离线核验交接", task_scope=scope))
        responses = [json.loads(x["content"]) for x in result["messages"] if x["role"] == "tool"]
        save(
            self.folder / f"{role}{rev}.json",
            dict(source="offline scripted", replies=self.rows, receipts=responses, status=result["status"]),
        )
        log(
            f"{self.folder.name} {role} r{rev} {result['status']} "
            + str([(r["tool"], r["ok"], r.get("error", {}).get("code")) for r in responses])
        )
        for r in responses:
            if not r["ok"]:
                raise RuntimeError(r["error"])
        assert result["status"] == ("blocked" if challenge and role == "layout" else "completed")


def run(label, case, mode):
    assert (
        label.isalnum()
        and case in ("tree", "court", "off")
        and mode in ("preflight", "conflict", "full", "retry")
    )
    f = read(W / "input.json")
    folder = W / label
    folder.mkdir()
    st = Store(folder / "project.sqlite3")
    for key in (PROJECT, BRIEF):
        st.commit(
            "fixture-" + key,
            key=key,
            expected_revision=0,
            value=f[key],
            dependencies=ARTIFACTS[key].dependencies if key in ARTIFACTS else None,
        )
    model = Script(folder, f, case)
    rt = runtime(model, st, load_prompt, structure11=True)
    for rev in range(1, 3 if mode in ("retry", "conflict") else 2):
        challenge = rev == 1 and mode in ("conflict", "retry")
        model.invoke(rt, "topology", rev, challenge)
        org = current(st.read, ORG, rev)
        i = org["intent"]
        d, ev = next(variants(i, f[BRIEF]))
        assert d and d["graph"] == org["graph_preview"]["graph"] and len(f[BRIEF]["problem"]["rooms"]) == 86
        save(folder / f"handoff{rev}.json", dict(organization=org, compiled=d))
        if rev > 1:
            assert st.describe([STUDY])[STUDY][2]
            from core.tools import ToolError

            for key, n in [(STUDY, 1), (ORG, 1)]:
                try:
                    current(st.read, key, n)
                except ToolError as exc:
                    assert exc.code in ("stale_source", "revision_mismatch")
                    log(f"{label} {key} r1 已拒绝 {exc.code}")
                else:
                    raise AssertionError(key)
        if mode == "preflight" or (mode == "conflict" and rev == 2):
            return
        model.invoke(rt, "layout", rev, challenge)
        s = current(st.read, STUDY, rev)
        t = s["trials"][0]
        assert s["sources"][ORG] == rev and s["intent"]["binding"] == i["binding"]
        assert s["search"][0]["solver"]["compiled"] == d["graph"]
        save(folder / f"study{rev}.json", s)
        if challenge:
            assert t["errors"] and s["response"][0]["feedback"]["structure"]["conflicts"]
            continue
        z = t["plan"]
        ck = measure(f[BRIEF]["problem"], s["intent"], z)
        assert ck == t["check"] and not ck["errors"] and len(ck["legs"]) == 9
        assert not list(failures(d["concept"], z, d["graph"]))
        net = public_network(d["graph"])
        actual = nx.Graph(
            [
                (e["a"], e["b"])
                for e in z["doors"]
                if e["kind"] in ("open", "door")
                and "patient" in e["roles"]
                and e["a"] in net
                and e["b"] in net
            ]
        )
        assert {frozenset(e) for e in actual.edges} == {frozenset(e) for e in net.edges}
        assert st.read([FLOOR])[FLOOR][0] == 0
        log(f"{label} 86 间，9 行程，计墙 {ck['footprint']} ㎡，{ck['plan_id'][:20]}，{t['seconds']} 秒")
        save(
            folder / "passed.json",
            dict(
                revision=rev,
                paths=list(nx.all_simple_paths(actual, "MAIN", "CLIN")),
                plan_id=ck["plan_id"],
                sources=s["sources"],
            ),
        )


if __name__ == "__main__":
    for x in sys.argv[1:]:
        run(*x.split(":"))
