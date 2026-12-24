"""Traffic tools with checked input on publication, restoration and cold start."""

from dataclasses import replace
from core.tools import ToolError
from layout_engine.validation import measure, fingerprint
from layout_engine.study import summary
from .group_brief import BRIEF, ORG, PROJECT, FLOOR, STUDY, ORGANIZE, current, make
from .group_design import GENERATE
from .cluster import check_prediction, report, design_tools as contracts
from .traffic_intent import decode_graph, internal_rooms
from .traffic_sections import PARTS, merge
from .traffic_claims import assertions, commitments
from .floor_input import checked_graph


def organize(a, read):
    b = current(read, BRIEF, a["brief_revision"])
    sources = b["sources"] | {BRIEF: a["brief_revision"]}
    p = b["problem"]
    if a["restore"]:
        prior = current(read, STUDY)
        for rec in prior.get("traffic_history", []):
            if rec["revision"] == a["restore"] and rec["sources"] == sources:
                restored = rec["intent"]
                checked_graph(b, restored["graph"], restored["sizes"])
                return make(
                    sources,
                    intent=rec["intent"],
                    decision=a["decision"],
                    restored=a["restore"],
                )
        raise ToolError("restore", "当前任务书没有这个版本")
    fragments = current(read, PARTS, a["sections_revision"])
    if fragments["missing"]:
        raise ToolError("missing", str(fragments["missing"]))
    sources[PARTS] = a["sections_revision"]
    g, sizes = decode_graph(merge(fragments["sections"]), p)
    g = checked_graph(b, g, sizes)
    assertions(a["decision"], g)
    predictions = [dict(v) for v in a["review"]]
    check_prediction(g, b, predictions)
    edges = {e["id"]: e for e in g["relations"]}
    claims = []
    for claim in a["claims"]:
        e = edges.get(claim["id"])
        if (
            not e
            or any(e[k] != claim[k] for k in ("type", "a", "b"))
            or e["level"] != "must"
        ):
            raise ToolError("claim", "承诺必须与提交的必须关系一致 " + str(claim))
        claims.append(claim)
    intent = dict(
        version=g["version"],
        graph=g,
        sizes=sizes,
        review=predictions,
        claims=claims,
        project=fingerprint(p),
        internal=sorted(internal_rooms(b)),
        free_text="未核实",
        prior=a["prior"],
    )
    return make(sources, intent=intent, decision=a["decision"])


def draft(a, read):
    record = current(read, ORG, a["organization_revision"])
    b = current(read, BRIEF)
    p = b["problem"]
    o = record["intent"]
    if o.get("version") != "traffic/1" or o["project"] != fingerprint(p):
        raise ToolError("version", "请重新提交交通图")
    graph = checked_graph(b, o["graph"], o["sizes"])
    if graph != o["graph"]:
        raise ToolError("stale", "重新绑定交通关系")
    sources = record["sources"] | {ORG: a["organization_revision"]}
    _, prior = read([STUDY])[STUDY]
    prior = prior or {}
    same = prior.get("sources") == sources and prior.get("intent") == o
    trials = list(prior["trials"]) if same else []
    history = []
    if prior.get("intent", {}).get("version") == "traffic/1" and all(
        prior["sources"].get(k) == sources[k] for k in (PROJECT, BRIEF)
    ):
        history = list(prior.get("traffic_history", []))
        if not same:
            history.append(
                dict(
                    revision=prior["sources"][ORG],
                    intent=prior["intent"],
                    sources={k: sources[k] for k in (PROJECT, BRIEF)},
                )
            )
    for control in a["controls"]:
        from layout_engine.cold_floor import solve

        row = solve(p, graph, o["sizes"], control)
        if not row["errors"]:
            check = measure(p, o, row["plan"])
            row.update(
                check=check,
                errors=check["errors"],
                metrics=summary(check),
                claims=commitments(o, check),
            )
        trials.append(row)
    return make(
        sources,
        intent=o,
        decision=a["decision"],
        trials=trials,
        edit=0,
        base=read([FLOOR])[FLOOR][0],
        traffic_history=history,
        report=[report(t, i) for i, t in enumerate(trials, 1)],
    )


def design_tools(project):
    handlers = {ORGANIZE.name: organize, GENERATE.name: draft}
    return tuple(
        replace(t, run=handlers[t.name]) if t.name in handlers else t
        for t in contracts(project)
    )
