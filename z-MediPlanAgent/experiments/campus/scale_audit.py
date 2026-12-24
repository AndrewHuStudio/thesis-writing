"""Read-only replay of the six 05 snapshots. No generation, no task resumption."""

from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
import sys

import networkx as nx
from ortools.sat.python import cp_model

from agents.scale_design import MODEL
from layout_engine.clinical_access import role
from layout_engine.floor_concept import compile_mass, massing, structural_limits
from layout_engine.orthogonal import dimensions
from layout_engine.validation import fingerprint
from mediplan import PackedCheckpoints, SqliteSaver
from tools.concept_design import prepare
from tools.traffic_design import candidates
from tools.traffic_draft import access_issues
from tools.traffic_intent import MODES
from .scale_run import BATCH, STEPS, load, local_env, offline, write
from .scale_tasks import LABELS


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def itinerary(d, trips):
    """Audit declared access only. A stop or a window never grants transit."""
    transit = set(d["hubs"]) | {k for k, v in d["uses"].items() if v in {"through", "dist"}}
    paths = {}
    for t in trips:
        who = role(t["role"])
        net = nx.Graph()
        windows = set()
        gate = t["gate"]
        root = "@" + gate
        if gate in d["gates"]:
            net.add_edge(root, d["gates"][gate])
        for link in d["links"].values():
            mode = link["mode"]
            if (
                link["level"] != "must"
                or mode not in {"patient", "work", "open", "window", "supply", "return", "disposal"}
                or who not in MODES[mode]
            ):
                continue
            a, b = link["a"], link["b"]
            if mode == "window":
                windows.add(b)
                b = "$" + b
            net.add_edge(a, b)
        stops = [root if k == "@" else "$" + k if k in windows else k for k in t["stops"]]
        legs = []
        for a, b in zip(stops, stops[1:]):
            graph = net.subgraph(transit | {a, b})
            try:
                path = nx.shortest_path(graph, a, b)
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                path = []
            legs.append(dict(start=a, end=b, path=path))
        paths[t["id"]] = dict(role=who, stops=stops, legs=legs, connected=all(l["path"] for l in legs))
    return paths


def proposals(db, r, calls):
    """Only attribute decisions to model tool calls confirmed by matching event IDs."""
    saver = SqliteSaver(db)
    saver.serde = PackedCheckpoints(saver.serde)
    saver.is_setup = True  # immutable connection, tables already exist
    found = {}
    for (ns,) in db.execute(
        "select distinct checkpoint_ns from checkpoints where checkpoint_ns like 'specialist_topology%'"
    ):
        rec = saver.get_tuple(dict(configurable=dict(thread_id=r["task_id"], checkpoint_ns=ns)))
        v = rec.checkpoint["channel_values"]
        if v.get("work_id") != r["work_id"]:
            continue
        for msg in v.get("messages", []):
            for call in msg.get("tool_calls", []):
                if call["function"]["name"] != "organize_ground_floor":
                    continue
                a = json.loads(call["function"]["arguments"])
                found[call["id"]] = {
                    k: a[k] for k in ["sections_revision", "typology_review", "review", "concept"] if k in a
                }
    return [
        dict(
            call_id=t["call_id"],
            published=t["ok"],
            status=t.get("error", {}).get("code", "published"),
            **found.get(t["call_id"], {}),
        )
        for t in calls
        if t["tool"] == "organize_ground_floor"
    ]


def obstruction(s, prior):
    o, g = s["ground_organization"], s["ground_study"]
    i = o["intent"]
    assert o["sources"] == dict(project=1, design_brief=2, traffic_sections=20)
    assert g["sources"] == o["sources"] | dict(ground_organization=1)
    assert g["intent"]["binding"] == i["binding"] and fingerprint(prior) == i["prior_receipt"]
    trial = g["trials"][0]
    assert trial["errors"] == ["massing", "INFEASIBLE"] and "plan" not in trial
    u = prepare(i, i["building"])
    c = u["concept"]
    graph, sizes, groups = compile_mass(u["graph"], u["sizes"], c)
    control = trial["control"]
    replay, _ = massing(s["project"], u["graph"], u["sizes"], c, control["seed"], control["macro"])
    assert replay["status"] == g["search"]["coarse"]["status"] == "INFEASIBLE"
    # Independently isolate N1 using the same net wall, bay and ratio constraints.
    spec = sizes["N1"]
    assert c["clear_span"] == ["N1"] and not c["orientation"] and not c.get("court")
    model = cp_model.CpModel()
    x, y = [model.new_int_var(1, 10000, k) for k in ("w", "h")]
    dimensions(model, "N1", spec | dict(area=spec["area"] + 1), x, y)
    structural_limits(model, {"N1": [0, 0, x, y]}, c)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    assert solver.solve(model) == cp_model.INFEASIBLE
    short = round(10 * c["pitch"]) + 4 - 2
    long = short * round(spec["aspect"] * 100) // 100
    assert short * long / 100 < spec["area"]
    # A third disjoint rectangular cell meeting both sides by segments needs one end of their common wall.
    contacts = nx.Graph()
    for e in graph["relations"]:
        if e["type"] != "interface":
            contacts.add_edge(e["a"], e["b"], key=e["id"])
    pair = ("N2", "N3")
    shared = sorted(nx.common_neighbors(contacts, *pair))
    assert contacts.has_edge(*pair) and len(set(shared) & groups.keys()) > 2
    return dict(
        sources=g["sources"],
        binding=i["binding"],
        prior=i["prior_receipt"],
        review=i["review"],
        typology=i["typology_review"],
        building=i["building"],
        report=g["report"],
        coarse=g["search"]["coarse"],
        replay=replay["status"],
        isolated_hall=dict(
            status="INFEASIBLE", spec=spec, net_limit_m=[short / 10, long / 10], upper_m2=short * long / 100
        ),
        macro_contacts=dict(
            pair=pair,
            relation=contacts["N2"]["N3"]["key"],
            common=shared,
            groups={k: [contacts[n][k]["key"] for n in pair] for k in shared if k in groups},
        ),
    )


def phase(folder, name, pre):
    run = folder / name
    src = (folder if name == "cold" else run) / "project.sqlite3"
    assert not src.with_name(src.name + "-wal").exists()
    before = digest(src)
    result = load(run / "result.json")
    start = load(run / "start.json")
    end = load(run / "end.json")
    events = [json.loads(l) for l in (run / "events.jsonl").read_bytes().splitlines()]
    calls = [e["receipt"] for e in events if e["kind"] == "tool_result"]
    with closing(sqlite3.connect(src.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        assert db.execute("pragma quick_check").fetchone()[0] == "ok"
        rows = db.execute("select key,revision,value from project_state where substr(key,1,1)!='_'").fetchall()
        assert all(end["versions"][k] == n for k, n, _ in rows)
        s = {k: json.loads(v) for k, n, v in rows}
        submitted = proposals(db, result, calls)
    assert digest(src) == before
    p, b, d = (s[k] for k in ["project", "design_brief", "traffic_sections"])
    assert fingerprint(p) == pre["project"] and load(folder / "input.json") == dict(project=p)
    assert d["sources"]["design_brief"] == end["versions"]["design_brief"]
    gaps = access_issues(d, b)
    assert sorted(gaps) == d["missing"]
    finished = [e for e in events if e["kind"] == "model_finished"]
    assert {e["model"] for e in finished} == {MODEL} and result["model"] == start["model"] == MODEL
    assert not result["delivery"]["current"] and "floor_layout" not in s
    priors = [
        e["receipt"]["data"]
        for e in events
        if e["kind"] == "tool_result"
        and e["agent"] == "topology"
        and e["receipt"]["ok"]
        and e["receipt"]["tool"] == "consult_access"
    ]
    assert priors and all(
        x["model"] == "Frequency"
        and x["typology"] == pre["prediction"]["typology"]
        and x["brief_revision"] == end["versions"]["design_brief"]
        and x["candidates"] == candidates(b)
        for x in priors
    )
    assert b["prediction"]["checkpoint_sha256"] == pre["checkpoint"]
    if name == "repair":
        assert start["host"] == pre["host"]
        response = load(run / "handoff-check/response.json")
        assert (
            response["source_sha256"] == before
            and response["exit"] == 2
            and "floor_layout r0" in response["error"]
            and not response["stdout_bytes"]
        )
    metrics = dict(
        task=result["task_id"],
        work=result["work_id"],
        database=before,
        log=digest(run / "events.jsonl"),
        steps=result["budget"],
        status=result["status"],
        stop=result["stop_reason"],
        versions=end["versions"],
        delivery=result["delivery"],
        finished=Counter(e["agent"] for e in finished),
        requests=sum(e["kind"] == "model_request" for e in events),
        tokens={
            k: sum(e["usage"].get(k, 0) for e in finished)
            for k in ("input_tokens", "output_tokens", "total_tokens")
        },
        failed_requests=[
            dict(agent=e["agent"], attempt=e["attempt"]) for e in events if e["kind"] == "model_failed"
        ],
        failures=Counter(t["tool"] + "/" + t["error"]["code"] for t in calls if not t["ok"]),
        tools=Counter(t["tool"] for t in calls if t["ok"]),
        consulted=len(priors),
        prior=fingerprint(priors[-1]),
        frequency_input=b["prediction"]["input_sha256"],
        candidates=len(priors[-1]["candidates"]),
        proposals=submitted,
        hubs=d["hubs"],
        gates=d["gates"],
        lines=d["lines"],
        links=len(d["links"]),
        issues=gaps,
        declared_trips=itinerary(d, p["trips"]),
    )
    if name == "repair":
        metrics["handoff"] = response
    if "ground_study" in s:
        metrics["study"] = obstruction(s, priors[-1])
    return metrics


def verify(label):
    f = BATCH / label
    pre = load(f / "preflight.json")
    request = load(f / "request.json")
    assert pre["host"] == request["host"] == "tokease.cn" and not request["trace"] and not pre["external_calls"]
    cold, repair = [phase(f, name, pre) for name in ("cold", "repair")]
    assert cold["task"] == repair["task"] and cold["work"] != repair["work"]
    assert cold["steps"]["used"] + repair["steps"]["used"] == STEPS == cold["steps"]["limit"]
    before, after = [load(f / ("gate-" + key + ".json")) for key in ("before", "fixed")]
    assert (
        cold["database"] == before["db_sha256"] == after["db_sha256"] == load(f / "repair/start.json")["original"]
    )
    assert not before["visible"] and after["visible"] and after["validation"] == "access"
    assert cold["issues"] == after["missing"] == before["missing"]
    return dict(
        project=pre["project"],
        host=pre["host"],
        model=MODEL,
        checkpoint=pre["checkpoint"],
        cold=cold,
        repair=repair,
    )


def main():
    local_env()
    sys.addaudithook(offline)
    data = {k: verify(k) for k in LABELS}
    assert len({v["cold"]["task"] for v in data.values()}) == 3
    output = BATCH / "evidence.json"
    if sys.argv[1:] == ["--record"]:
        write(output, data)
    elif sys.argv[1:]:
        raise ValueError("usage: scale_audit [--record]")
    if output.exists():
        assert load(output) == json.loads(json.dumps(data))
    for key, item in data.items():
        for name in ("cold", "repair"):
            r = item[name]
            print(
                key,
                name,
                r["status"],
                r["steps"]["used"],
                r["finished"],
                r["candidates"],
                r["consulted"],
                len(r["issues"]),
                r.get("study", {}).get("replay"),
                r["delivery"],
            )


if __name__ == "__main__":
    main()
