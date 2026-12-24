"""Read-only per-revision ledger, with source checks on the real backend transactions."""

from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
import sys
from datetime import datetime
from layout_engine.validation import measure, fingerprint
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, FLOOR
from tools.campus_patterns import preferences, patterns
from tools.traffic_design import candidates
from .layer_audit import audit
from .scale_run import local_env, offline, load, write
from .coop_run import BATCH, log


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
        weights = Counter(-k for k in m.proto.objective.coeffs)
        rows = []
        for x in ranked:
            group = [owner(x[k]) for k in ("a", "b")]
            why = "unresolved" if None in group else "same" if group[0] == group[1] else "objective"
            rows.append(dict(id=x["id"], owners=group, role=why, weight=x["frontage_weight"]))
        assert weights == Counter(r["weight"] for r in rows if r["role"] == "objective" for _ in range(4))
        return rows

    primary = test(i["ranked"])
    neutral = test(preferences(i, b, False))
    assert len(primary) == len(neutral)
    return dict(
        weighted=primary,
        unweighted=neutral,
        coordinate_attempted=bool(s["events"]),
        local=[e["id"] for e in g["relations"] if e.get("source") == "Frequency" and e["level"] == "prefer"],
    )


def verify_service(past):
    """Read-only reproduction on one local inventory option from the published graph."""
    from tools.coordinated_units import service_conflicts
    from tools.layered_program import expand
    from layout_engine.programme_area import allocate
    from layout_engine.unit_fit import local, split
    from layout_engine.orthogonal import embed
    from layout_engine.traffic import OPENINGS
    from math import ceil, sqrt

    proof = []
    for (k, n), v in past.items():
        if k != STUDY:
            continue
        i = past[ORG, v["sources"][ORG]]["intent"]
        b = past[BRIEF, v["sources"][BRIEF]]
        ctl = v["trials"][0]["control"]
        for rec in v["search"][:1]:
            s = rec["solver"]
            g = s["compiled"]
            conflicts = list(service_conflicts(g))
            if not conflicts:
                continue
            d = expand(i, b, rec["variant"])
            assert d["graph"] == g
            _, sizes = allocate(b["problem"], g, d["sizes"], d["concept"], i["area_policy"])
            for unit, record in s.get("locals", {}).items():
                if "postcheck" not in record["status"]:
                    continue
                keys = split(g)[unit]
                faces = {
                    e["id"]: "W"
                    for e in g["relations"]
                    if (e["a"] in keys) != (e["b"] in keys) and e["type"] in OPENINGS and e["level"] == "must"
                }
                sub, rooms = local(g, sizes, keys, faces)
                length = sqrt(sum(r["area"] for r in rooms.values())) * 1.32
                site = dict(
                    size=[ceil(length * 1.41), ceil(length / 1.41)],
                    cover=True,
                    envelope=True,
                    workers=1,
                    first=True,
                )
                row = embed(sub, rooms, site, budget=ctl["local"], seed=ctl["seed"], attempts=1)
                proof.append(
                    dict(
                        study=n,
                        unit=unit,
                        conflicts=conflicts,
                        status=row["status"],
                        review=[x["check"]["errors"] for x in row.get("history", [])],
                    )
                )
    return proof


def ledger(folder):
    mode = "repair" if (folder / "repair").exists() else "cold"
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
            assert i["ranked"] == preferences(i, b)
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
                    unweighted=preferences(i, b, False),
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
                ck = measure(p, v["intent"], trial["plan"])
                assert not ck["errors"] and fingerprint(ck) == fingerprint(trial["check"])
                record["geometry"] = ck["plan_id"]
            summary["revisions"].append(record)
    assert proof["database"] == sha256((root / "project.sqlite3").read_bytes()).hexdigest()
    return proof | summary | dict(service_probe=verify_service(past))


if __name__ == "__main__":
    local_env()
    sys.addaudithook(offline)
    for label in sys.argv[1:]:
        if label not in ("large", "medium", "small"):
            raise ValueError("unknown project")
        folder = BATCH / label
        report = ledger(folder)
        archive = folder / "ledger.json"
        if archive.exists():
            assert load(archive) == json.loads(json.dumps(report))
        else:
            write(archive, report)
        log(f"{label} 核对真实事件、版本、图谱和回执。正式 {report['accepted']}，请求 {report['requests']} 次。")
        print(label, report["accepted"], report["requests"], report["usage"], report["elapsed"])
