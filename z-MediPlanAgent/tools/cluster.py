"""Traffic graph publications for the independent ground-floor experiment."""

from core.tools import Tool, ToolError, object_schema, SHORT_TEXT, REVISION
from layout_engine.validation import measure, fingerprint
from layout_engine.study import summary
from layout_engine.building import solve
from .group_brief import (
    BASE,
    BRIEF,
    ORG,
    PROJECT,
    FLOOR,
    STUDY,
    POS,
    NAME,
    ORGANIZE,
    current,
    make,
    seq,
)
from .group_design import SELECT, GENERATE, number
from .traffic_intent import decode_graph, bind_brief, preflight, internal_rooms
from .traffic_sections import PARTS, SAVE, ADJUST, merge
from .traffic_claims import assertions, commitments


def check_prediction(g, b, review):
    available = {frozenset((e["from_id"], e["to_id"])) for e in b["prediction"]["candidates"]}
    seen = set()
    lobby = next((e["a"] for e in g["relations"] if e["b"] == "@main"), None)
    for item in review:
        pair = frozenset((item["a"], item["b"]))
        if pair not in available or pair in seen:
            raise ToolError("prediction", str(item))
        seen.add(pair)

        def alias(k):
            if k == "FOY":
                return {lobby}
            if k == "SPINE":
                return {n for n, v in g["nodes"].items() if v["group"] == "public" and n != lobby}
            return {k}

        matching = [
            e["id"]
            for e in g["relations"]
            if e["type"] in {"door", "open"}
            and e["level"] == "must"
            and any(
                e["a"] in alias(a) and e["b"] in alias(c)
                for a, c in [(item["a"], item["b"]), (item["b"], item["a"])]
            )
        ]
        if bool(matching) != (item["action"] == "adopt"):
            raise ToolError("prediction", "与提交开口矛盾 " + str(item))
        item["relations"] = matching
    if available and not seen:
        raise ToolError("prediction", "请审查至少一对实际候选")


def organize(a, read):
    b = current(read, BRIEF, a["brief_revision"])
    sources = b["sources"] | {BRIEF: a["brief_revision"]}
    p = b["problem"]
    if a["restore"]:
        prior = current(read, STUDY)
        for rec in prior.get("traffic_history", []):
            if rec["revision"] == a["restore"] and rec["sources"] == sources:
                return make(
                    sources, intent=rec["intent"], decision=a["decision"], restored=a["restore"]
                )
        raise ToolError("restore", "当前任务书没有这个版本")
    fragments = current(read, PARTS, a["sections_revision"])
    if fragments["missing"]:
        raise ToolError("missing", str(fragments["missing"]))
    sources[PARTS] = a["sections_revision"]
    g, sizes = decode_graph(merge(fragments["sections"]), p)
    bind_brief(g, b)
    preflight(p, g)
    assertions(a["decision"], g)
    predictions = [dict(v) for v in a["review"]]
    check_prediction(g, b, predictions)
    edges = {e["id"]: e for e in g["relations"]}
    claims = []
    for claim in a["claims"]:
        e = edges.get(claim["id"])
        if not e or any(e[k] != claim[k] for k in ("type", "a", "b")) or e["level"] != "must":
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


def report(t, i):
    out = dict(
        candidate=i,
        errors=t["errors"],
        seconds=round(t["seconds"], 2),
        control=t["control"],
        local={
            k: sum(d["result"]["status"] == "verified" for d in items)
            for k, items in t["offers"].items()
        },
        attempts=[v["position"]["status"] for v in t["events"]],
    )
    if t["errors"]:
        out["adjust"] = [
            dict(units=e.get("recomputed"), gaps=[q["spaces"] for q in e.get("gaps", [])[:2]])
            for e in t["events"]
            if e.get("recomputed") or e.get("gaps")
        ][-3:]
        for k, items in t["offers"].items():
            if not out["local"][k]:
                r = items[-1]["result"]
                out["local_conflict"] = dict(
                    unit=k,
                    status=r["status"],
                    site=items[-1]["site"],
                    relations=r.get("related", [])[:14],
                    minimum_change=r.get("minimum_change"),
                    postcheck=[v["check"]["errors"][:3] for v in r.get("history", [])],
                )
                break
    else:
        a = t["check"]
        out.update(
            footprint=a["footprint"],
            connections=a["public"],
            service=a["service"],
            posts=a["posts"],
            relaxed=a["relaxed"],
            claims=t["claims"],
            transfer=a["transfer"],
            access=[d for d in t["plan"]["doors"] if d["kind"] == "interface"],
            drawing=f"trials/{i-1}/plan",
            plan_id=a["plan_id"],
            courts=len(t["plan"]["courts"]),
        )
    return out


def draft(a, read):
    record = current(read, ORG, a["organization_revision"])
    p = current(read, BRIEF)["problem"]
    o = record["intent"]
    if o.get("version") != "traffic/1" or o["project"] != fingerprint(p):
        raise ToolError("version", "请重新提交交通图")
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
        prior_offers = trials[-1]["offers"] if trials else None
        row = solve(p, o["graph"], o["sizes"], control, prior_offers)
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


def review(a, read):
    s = current(read, STUDY, a["study_revision"])
    if s["intent"].get("version") != "traffic/1":
        raise ToolError("version", "仅可复核本轮 traffic/1")
    if not 1 <= a["candidate"] <= len(s["trials"]):
        raise ToolError("candidate", "候选不存在")
    row = s["trials"][a["candidate"] - 1]
    sources = s["sources"] | {STUDY: a["study_revision"]}
    if row["errors"]:
        return make(sources, **a, errors=row["errors"], owner="layout")
    check = measure(current(read, BRIEF)["problem"], s["intent"], row["plan"])
    return make(
        sources,
        **a,
        errors=check["errors"],
        transfer=check["transfer"],
        verified=check["verified"],
        relaxed=check["relaxed"],
        review=s["intent"]["review"],
        unverified="自由说明、结构和设备净空",
    )


REVIEW = Tool(
    "review_ground_candidate",
    "独立复核指定候选，不参与选案。",
    object_schema(**BASE, study_revision=POS, candidate=POS),
    review,
    publishes="cluster_review",
)


def choose(args, read):
    study = current(read, STUDY, args["study_revision"])
    if study["intent"].get("version") != "traffic/1":
        raise ToolError("version", "仅可选取本次 traffic/1 试排")
    record = current(read, REVIEW.publishes)
    if (
        record["study_revision"] != args["study_revision"]
        or record["candidate"] != args["candidate"]
        or record["errors"]
    ):
        raise ToolError("review", "需要同版同候选通过独立复核")
    return SELECT.run(args, read)


def design_tools(p):
    from .clinical_program import program_tool

    decision = object_schema(a=NAME, b=NAME, action={"enum": ["adopt", "reject"]}, reason=SHORT_TEXT)
    claim = object_schema(id=NAME, type=NAME, a=NAME, b=NAME)
    schema = object_schema(
        **BASE,
        sections_revision=REVISION,
        brief_revision=POS,
        restore=REVISION,
        review=seq(decision, 0, 20),
        prior=SHORT_TEXT,
        claims=seq(claim, 1, 25),
    )
    control = object_schema(
        **{"global": number(1, 30)},
        local=number(0.2, 6),
        pitch=number(6, 9),
        rounds=dict(type="integer", minimum=2, maximum=10),
        seed=REVISION,
        stretch=number(0.75, 1.4),
        clearance=number(0, 8),
    )
    return (
        program_tool(p),
        Tool(
            ORGANIZE.name,
            "合并已存交通片段并验证。claims 的 id 为 起点-mode/目标。",
            schema,
            organize,
            publishes=ORG,
        ),
        Tool(
            GENERATE.name,
            "按场地与接口协调局部和整楼。保留各轮几何、失败、同版候选。",
            object_schema(**BASE, organization_revision=POS, controls=seq(control, 1, 2)),
            draft,
            publishes=STUDY,
        ),
        Tool(
            SELECT.name,
            "选择经独立复核的同版候选并说明取舍",
            SELECT.parameters,
            choose,
            publishes=FLOOR,
        ),
        REVIEW,
        SAVE,
        ADJUST,
    )
