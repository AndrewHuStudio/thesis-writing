"""Three offline policy arms, one clean store per run. No geometry in role replies."""

import datetime, json, os, sys
from pathlib import Path


def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo"):
        raise PermissionError("Local study only")
    if (
        event == "open"
        and isinstance(args[0], str)
        and set(Path(args[0]).parts) & {"09-1224", "10-1224", "10B-1224", "11-1224"}
    ):
        raise PermissionError("No historical reads during generation")
    if event == "sqlite3.connect" and "11B-1224" not in str(args[0]) and str(args[0]) != ":memory:":
        raise PermissionError("Unexpected store")


if __name__ == "__main__":
    sys.addaudithook(offline)
    os.environ.update(
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        MEDIPLAN_ROOM_TARGETS="programme-area/1",
        MEDIPLAN_BUILDING_EXPERIMENT="brief09",
    )

from .bridge11 import (
    Script,
    read,
    save,
    runtime,
    Store,
    load_prompt,
    PROJECT,
    BRIEF,
    ORG,
    STUDY,
    FLOOR,
    current,
    ARTIFACTS,
    variants,
    measure,
    failures,
    public_network,
    nx,
)
from core.workspace import ACCEPTANCE

W = ACCEPTANCE / "11B-1224"


def log(s):
    print(s, flush=True)
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(str(datetime.datetime.now()) + " " + s + "\n")


class Natural(Script):
    def complete(self, messages, definitions, publish):
        reply = super().complete(messages, definitions, publish)
        if self.rows[-1]["name"] == "organize_ground_floor":
            args = self.rows[-1]["arguments"]
            # Reuse the same structural reply. Submit the archive review verbatim,
            # excluding the extra challenge in 11 before serialization to the tool.
            args["review"] = [
                {k: r[k] for k in ("id", "a", "b", "action", "reason")}
                for r in self.f["allocation"]["review"]
            ]
            args["concept"]["structure"]["scoring"] = self.mode == "rank"
            reply["tool_calls"][0]["function"]["arguments"] = json.dumps(args, ensure_ascii=False)
        return reply

    def invoke_role(self, rt, role):
        self.rows = []
        self.role = role
        self.rev = 1
        self.challenge = False
        action = (
            dict(operation="organize", brief_revision=1)
            if role == "topology"
            else dict(operation="compose", organization_revision=1)
        )
        res = rt.graph(role, child=True).invoke(dict(goal="离线同题软接面对照", task_scope=action))
        responses = [json.loads(x["content"]) for x in res["messages"] if x["role"] == "tool"]
        save(
            self.folder / f"{role}.json",
            dict(
                source="scripted role / local only",
                replies=self.rows,
                receipts=responses,
                status=res["status"],
            ),
        )
        log(f"{self.folder.name} {role} {res['status']} " + str([(x["tool"], x["ok"]) for x in responses]))
        if not all(x["ok"] for x in responses):
            raise RuntimeError([x.get("error") for x in responses])


def run(label, structure, mode):
    assert label.isalnum() and structure in ("tree", "court") and mode in ("off", "equal", "rank")
    f = read(W / "input.json")
    p = f[BRIEF]["problem"]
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
    model = Natural(folder, f, structure)
    model.mode = mode
    rt = runtime(model, st, load_prompt, structure11=True, contacts11b=mode)
    model.invoke_role(rt, "topology")
    o = current(st.read, ORG, 1)
    i = o["intent"]
    d, ev = next(variants(i, f[BRIEF]))
    assert d and d["graph"] == o["graph_preview"]["graph"] and len(p["rooms"]) == 86
    assert len(i["review"]) == 6 and len(i["ranked"]) == 4
    assert all(
        [a[k] for k in ("id", "a", "b", "action", "logit")]
        == [b[k] for k in ("id", "a", "b", "action", "logit")]
        for a, b in zip(i["review"], f["allocation"]["review"])
    )
    save(folder / "handoff1.json", dict(organization=o, compiled=d))
    model.invoke_role(rt, "layout")
    s = current(st.read, STUDY, 1)
    save(folder / "study1.json", s)
    t = s["trials"][0]
    assert s["sources"][ORG] == 1 and s["intent"]["binding"] == i["binding"]
    r = s["search"][0]["solver"]
    assert r["compiled"] == d["graph"] and st.read([FLOOR])[FLOOR][0] == 0
    if t["errors"]:
        log(f"{label} 失败 {t['errors'][:3]} {s['response'][0]['feedback']['structure']}")
        return
    assert r["contacts"]["policy"]["binding"] == i["binding"]
    z = t["plan"]
    ck = measure(p, s["intent"], z)
    assert ck == t["check"] and not ck["errors"] and len(ck["legs"]) == 9
    assert not list(failures(d["concept"], z, d["graph"]))
    net = public_network(d["graph"])
    actual = nx.Graph(
        [
            (e["a"], e["b"])
            for e in z["doors"]
            if e["kind"] in ("open", "door") and "patient" in e["roles"] and e["a"] in net and e["b"] in net
        ]
    )
    assert {frozenset(e) for e in actual.edges} == {frozenset(e) for e in net.edges}
    log(
        f"{label} 86 间，9 行程，{ck['footprint']} ㎡，{ck['plan_id'][:20]}，{t['seconds']} 秒，接面 {r['contacts']['choice']['after']['value']}"
    )
    save(
        folder / "passed.json",
        dict(
            revision=1,
            paths=list(nx.all_simple_paths(actual, "MAIN", "CLIN")),
            plan_id=ck["plan_id"],
            sources=s["sources"],
        ),
    )


if __name__ == "__main__":
    for cmd in sys.argv[1:]:
        run(*cmd.split(":"))
