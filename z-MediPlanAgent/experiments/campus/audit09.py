"""Immutable, event-linked verification of actual 09 CLI output. No model or investigator designs."""

import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime
from hashlib import sha256
from core.workspace import ACCEPTANCE
from layout_engine.validation import fingerprint, measure, geometry_id
from agents.scale_design import usage
from .concept_metrics import routes
from .scale_run import load, write, offline, local_env
from .campaign09 import BATCH, log, setup


def audit(folder, run="cold"):
    f = folder / run
    path = (folder if run == "cold" else f) / "project.sqlite3"
    assert not path.with_name(path.name + "-wal").exists()
    digest = sha256(path.read_bytes()).hexdigest()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        assert db.execute("pragma quick_check").fetchone()[0] == "ok"
        state = {
            k: (n, json.loads(v))
            for k, n, v in db.execute(
                "select key,revision,value from project_state where substr(key,1,1)!='_'"
            )
        }
    versions = {k: n for k, (n, _) in state.items()}
    s = {k: v for k, (_, v) in state.items()}
    p = s["project"]
    assert p == load(folder / "input.json")["project"]
    pre = load(folder / "preflight.json")
    assert pre["project"] == fingerprint(p) and not p.get("rooms")
    if "design_brief" in s:
        assert s["design_brief"]["proposed"]["source"] == fingerprint(p)
        p = s["design_brief"]["problem"]
    result = load(f / "result.json") if (f / "result.json").stat().st_size else None
    start = load(f / "start.json")
    end = load(f / "end.json")
    events = [json.loads(l) for l in (f / "events.jsonl").read_bytes().splitlines()]
    requests = [e for e in events if e["kind"] == "model_request"]
    done = [e for e in events if e["kind"] == "model_finished"]
    if not result:
        result = dict(
            task_id=done[0]["task_id"],
            work_id=done[0]["work_id"],
            budget=done[-1]["budget"],
            status="stopped",
            delivery=dict(current=False),
        )
    calls = [e for e in events if e["kind"] == "tool_result"]
    assert all(e["model"] == pre["model"] for e in done) and pre["host"] == start["host"] == "tokease.cn"
    t = (datetime.fromisoformat(end["time"]) - datetime.fromisoformat(start["time"])).total_seconds()
    report = dict(
        project=fingerprint(p),
        database=digest,
        events=sha256((f / "events.jsonl").read_bytes()).hexdigest(),
        task_id=result["task_id"],
        work_id=result["work_id"],
        versions=versions,
        rooms=len(p.get("rooms", {})),
        accepted=False,
        status=result["status"],
        budget=result["budget"],
        elapsed=round(t, 2),
        host=pre["host"],
        model=pre["model"],
        requests=len(requests),
        completed=Counter(e["agent"] for e in done),
        delivery=result["delivery"],
        usage={
            k: sum(e["usage"].get(k, 0) for e in done)
            for k in ("input_tokens", "output_tokens", "total_tokens")
        },
        claims=[
            (e["agent"], e["receipt"]["tool"], e["receipt"]["call_id"], e["receipt"]["data"].get("revision"))
            for e in calls
            if e["receipt"]["ok"]
        ],
        errors=[
            (
                e["agent"],
                e["receipt"]["tool"],
                e["receipt"]["error"]["code"],
                e["receipt"]["error"]["message"][:250],
            )
            for e in calls
            if not e["receipt"]["ok"]
        ],
    )
    if "ground_organization" in s:
        intent = s["ground_organization"]["intent"]
        assert "traffic_sections" not in s
        assert intent["binding"] == fingerprint({k: v for k, v in intent.items() if k != "binding"})
        records = [
            e["receipt"]["data"]
            for e in calls
            if e["agent"] == "topology" and e["receipt"]["ok"] and e["receipt"]["tool"] == "consult_access"
        ]
        assert any(fingerprint(a) == intent["prior_receipt"] for a in records)
        report.update(
            intent=intent,
            prior_count=len(records[-1]["candidates"]),
            prediction=s["design_brief"]["prediction"]["checkpoint_sha256"],
        )
    if "ground_study" in s:
        study = s["ground_study"]

    if result["delivery"]["current"]:
        assert result["status"] == "completed" and end["handoff"] == 0
        for key, role, tool in [
            ("design_brief", "analyst", "program_ground_floor"),
            ("ground_organization", "topology", "organize_ground_floor"),
            ("ground_study", "layout", "study_ground_floor"),
            ("floor_layout", "lead", "select_ground_floor"),
        ]:
            assert any(
                agent == role and name == tool and n == versions[key]
                for agent, name, _, n in report["claims"]
            ), key
            assert all(versions[k] == n for k, n in s[key]["sources"].items())
        export = load(f / "handoff.json")
        floor = s["floor_layout"]
        receipt = floor["delivery"]
        assert (
            export["floor"] == floor
            and export["floor_revision"] == versions["floor_layout"] == result["delivery"]["revision"]
        )
        assert receipt["room_register"] == fingerprint(p["rooms"]) and receipt["commission"] == pre["project"]
        from layout_engine.brief_grid import exterior

        site = exterior(p, floor["plan"], intent)
        assert not site["alerts"]
        report["site"] = site
        assert receipt["study_revision"] == versions["ground_study"]
        assert intent["binding"] == receipt["concept_binding"] == floor["intent"]["binding"]
        assert receipt["prior_receipt"] == intent["prior_receipt"]
        plan = floor["plan"]
        assert study["trials"][receipt["candidate"] - 1]["plan"] == plan
        check = measure(p, floor["intent"], plan)
        assert not check["errors"] and set(p["rooms"]) <= plan["boxes"].keys()
        assert check["plan_id"] == geometry_id(plan) == receipt["geometry_sha256"]
        assert fingerprint(check) == receipt["assessment_sha256"] == fingerprint(export["check"])
        scope = usage(check, p, s["design_brief"])
        assert set(check["legs"]) == {x["id"] for x in p["trips"]}
        paths = routes(p, plan, check)
        assert all(len(paths[x["id"]]["legs"]) == len(x["stops"]) - 1 for x in p["trips"])
        report.update(
            accepted=True,
            receipt=receipt,
            footprint=check["footprint"],
            net=check["net"],
            columns=len(plan["columns"]),
            rooms_verified=len(set(plan["boxes"]) & p["rooms"].keys()),
            usage_scope=scope,
            trips=paths,
            doors=len(plan["doors"]),
            openings_verified=all(d["id"] in check["verified"] for d in plan["doors"]),
        )
        assert report["openings_verified"]
    assert sha256(path.read_bytes()).hexdigest() == digest
    return report


from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR
from tools.campus_patterns import preferences, patterns
from tools.traffic_design import candidates

from .scale_run import local_env, offline, load, write


def history(folder):
    dbfile = folder / "project.sqlite3"
    if dbfile.with_name(dbfile.name + "-wal").exists():
        raise ValueError("live source")
    with closing(sqlite3.connect(dbfile.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        return {
            (k, n): json.loads(v)
            for k, n, v in db.execute("select key,revision,value from artifact_revisions order by revision")
        }


def timeline(folder):
    events = []
    raw = (folder / "cold/events.jsonl").read_bytes().split(b"Traceback")[0]
    if (folder / "repair").exists():
        raw += (folder / "repair/events.jsonl").read_bytes()
    for line in raw.splitlines():
        event = json.loads(line)
        if event["kind"] == "tool_result":
            r = event["receipt"]
            events.append(
                dict(
                    agent=event["agent"],
                    tool=r["tool"],
                    ok=r["ok"],
                    call=r["call_id"],
                    seconds=round(r.get("elapsed_ms", 0) / 1000, 2),
                    revision=r.get("data", {}).get("revision"),
                    error=r.get("error", {}).get("code"),
                )
            )
        elif event["kind"] == "delegated":
            events.append(dict(agent=event["agent"], tool="delegate", to=event["specialist"], ok=True))
    return events


def attribution(i, b, s):
    """Isolate the contribution of accepted scores to the first CP objective.
    Use the very same objective builder with the same room owners and option count.
    Neither model is solved. Rejection, local access and approved grouping stay fixed.
    """
    from ortools.sat.python import cp_model
    from layout_engine.programme_area import preferences as terms

    g = s["compiled"]
    c = s["geometry_input"]

    def owner(k):
        if k == "FOY":
            k = i["gates"]["main"]
        if k not in g["nodes"]:
            return None
        unit = g["nodes"][k]["group"]
        return k if unit in ("public", "back") else unit

    owners = {owner(k) for k in g["nodes"]}

    def test(ranked):
        m = cp_model.CpModel()
        rects = {k: [m.new_int_var(0, 1600, k + str(j)) for j in range(4)] for k in sorted(owners)}
        terms(m, rects, g, {}, c | dict(near=[]), {}, ranked, i["gates"]["main"])
        weights = Counter(-k for k in m.proto.objective.coeffs if k < 0)
        rows = []
        for x in ranked:
            group = [owner(x[k]) for k in ("a", "b")]
            why = "unresolved" if None in group else "same" if group[0] == group[1] else "objective"
            rows.append(dict(id=x["id"], owners=group, role=why, weight=x["frontage_weight"]))
        assert weights == Counter(r["weight"] for r in rows if r["role"] == "objective" for _ in range(4))
        return rows

    primary = test(i["ranked"])
    neutral = test([e | dict(frontage_weight=120) for e in i["ranked"]])
    assert len(primary) == len(neutral)
    return dict(
        weighted=primary,
        unweighted=neutral,
        coordinate_attempted=bool(s["events"]),
        local=[e["id"] for e in g["relations"] if e.get("source") == "Frequency" and e["level"] == "prefer"],
    )


def ledger(folder):
    mode = "cold"
    root = folder / "repair" if mode == "repair" else folder
    proof = audit(folder, mode)
    past = history(root)
    p = past[PROJECT, 1]
    events = timeline(folder)
    summary = dict(timeline=events, revisions=[], designs=[], requirements=[])
    for (k, n), v in past.items():
        if k == BRIEF:
            summary["requirements"].append(
                dict(
                    rev=n,
                    site=v["context"],
                    proposal=v["proposed"],
                    capacity=v["problem"]["brief"],
                    analysis=v["analysis"],
                    requirements=v["clinical"]["requirements"],
                    prediction=v["prediction"]["input_sha256"],
                )
            )
        if k == ORG:
            i = v["intent"]
            assert i["binding"] == fingerprint({key: value for key, value in i.items() if key != "binding"})
            b = past[BRIEF, v["sources"][BRIEF]]
            assert i["analysis_id"] == fingerprint(b["analysis"])
            pool = candidates(b)
            for row in i["review"]:
                assert [row["a"], row["b"], row["logit"]] == list(pool[row["id"]])
            for x, y in zip(i["ranked"], preferences(i, b), strict=True):
                if "proxy" in x:
                    side, _ = x["proxy"]
                    opposite = x["b" if side == "a" else "a"]
                    assert x[side] == i["assignments"][b["problem"]["rooms"][opposite]["service"]]
                    y[side] = x[side]
                    y["proxy"] = x["proxy"]
                assert x == y
            assert i["prior_receipt"] == fingerprint(
                dict(
                    brief_revision=v["sources"][BRIEF],
                    model="Frequency",
                    candidates=candidates(b),
                    typology=patterns(),
                    meaning=load(folder / "preflight.json")["prior"]["meaning"],
                )
            )
            summary["designs"].append(
                dict(
                    rev=n,
                    source=v["sources"],
                    choice=i["typology_review"],
                    coordination=i["coordination"],
                    review=i["review"],
                    decision=v["decision"],
                    prior=i["prior_receipt"],
                    binding=i["binding"],
                    responds=i["response_to"],
                    weighted=i["ranked"],
                    unweighted=[x | dict(frontage_weight=120) for x in i["ranked"]],
                    concept=i["building"],
                )
            )
        if k == STUDY:
            org = past[ORG, v["sources"][ORG]]["intent"]
            assert v["intent"]["binding"] == org["binding"]
            trial = v["trials"][0]
            record = dict(
                study=n,
                sources=v["sources"],
                seed=trial["control"]["seed"],
                decision=v["decision"],
                seconds=trial["seconds"],
                feedback=v["response"],
                errors=trial["errors"],
                attempts=[],
            )
            for attempt in v["search"]:
                s = attempt["solver"]
                assert s["prefer"] == org["ranked"] and s["new_intent"]
                graph = s["compiled"]
                record["attempts"].append(
                    dict(
                        variant=attempt["variant"],
                        units=len(attempt["pods"]),
                        graph=fingerprint(graph),
                        rooms=len(attempt["access"]),
                        macro=s["coarse"]["status"],
                        workers=s["workers"],
                        constraints=s["prefer"],
                        attribution=attribution(org, past[BRIEF, v["sources"][BRIEF]], s),
                        local_verified=sum("verified" in r["status"] for r in s.get("locals", {}).values()),
                        turns=[
                            dict(status=e["position"]["status"], errors=e["errors"], gaps=e.get("gaps", []))
                            for e in s["events"]
                        ],
                        operations=s.get("operations"),
                        refined=s.get("refined", False),
                    )
                )
            if not trial["errors"]:
                ck = measure(past[BRIEF, v["sources"][BRIEF]]["problem"], v["intent"], trial["plan"])
                assert not ck["errors"] and fingerprint(ck) == fingerprint(trial["check"])
                record["geometry"] = ck["plan_id"]
            summary["revisions"].append(record)
    assert proof["database"] == sha256((root / "project.sqlite3").read_bytes()).hexdigest()
    return proof | summary


if __name__ == "__main__":
    setup()
    sys.addaudithook(offline)
    for label in sys.argv[1:]:
        if label not in {k + "/" + n for k in ("large", "medium", "small") for n in ("1", "2")}:
            raise ValueError("unknown project")
        folder = BATCH / label
        report = ledger(folder)
        archive = folder / "ledger.json"
        if archive.exists():
            assert load(archive) == json.loads(json.dumps(report))
        else:
            write(archive, report)
        log(
            f"{label} 核对真实事件、版本、图谱和回执。正式 {report['accepted']}，请求 {report['requests']} 次。"
        )
        print(label, report["accepted"], report["requests"], report["usage"], report["elapsed"])
