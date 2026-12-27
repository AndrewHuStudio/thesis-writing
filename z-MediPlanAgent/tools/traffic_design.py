"""Versioned delegation tools for the editable traffic graph and 03A cold start."""

from dataclasses import replace
from functools import partial

from core.tools import Tool, ToolError, object_schema, SHORT_TEXT
from layout_engine.traffic import OPENINGS
from layout_engine.validation import fingerprint
from .clinical import counters
from .cluster import check_prediction
from .cold_cluster import design_tools as contracts, draft
from .floor_input import checked_graph, planar_contacts
from .group_brief import BASE, BRIEF, NAME, ORG, POS, STUDY, ORGANIZE, current, make, seq
from .group_design import GENERATE
from .traffic_claims import assertions
from .traffic_draft import EDIT, blank, edit, summary, compile_graph, access_issues
from .traffic_intent import bind_brief, internal_rooms
from .traffic_sections import PARTS


def candidates(brief):
    pred = brief["prediction"]
    return {f"P{i}": [r["from_id"], r["to_id"], round(r["logit"], 4)]
            for i, r in enumerate(pred["candidates"], 1)}


def candidate_page(pool, args):
    offset, limit = args.get("offset", 0), args.get("limit", 80)
    if type(offset) is not int or type(limit) is not int or not 0 <= offset < max(1, len(pool)) or not 1 <= limit <= 128:
        raise ToolError("prediction_page", "Use a current candidate offset and 1–128 page size")
    return offset, dict(list(pool.items())[offset:offset + limit])


def consult(args, *, read):
    brief = current(read, BRIEF, args["brief_revision"])
    pred = brief["prediction"]
    research=pred.get("feature_protocol")=="query-path-153-47-12/1"
    pool=candidates(brief)
    payload=dict(brief_revision=args["brief_revision"],model=pred["model"],status=pred["status"],
        input_sha256=pred.get("input_sha256"),checkpoint=pred.get("checkpoint_sha256"),
        meaning="Unconfirmed access candidates and uncalibrated ranking logits. A candidate never grants access or confirms a door. "
                +("QueryPath 4N research; review against actual clinical and design constraints." if research else "FOY/SPINE, if present, are inference proxies."),
        inference_provenance={k:pred[k]for k in ("feature_protocol","package_manifest_sha256","freeze_run_sha256","selection","requested_budget","budget","requested_model","architecture","node_features","source_context_features","pair_features","path_features","candidate_node_coverage","training_plan_count","training_source_count","fold","seed","prior_version")if k in pred})
    if not research:
        return payload|dict(candidates=pool)
    offset, page = candidate_page(pool, args)
    end, meta = offset + len(page), {}
    for i,r in enumerate(pred["candidates"][offset:end],offset+1):
        meta[f"P{i}"]={k:r[k]for k in ("candidate_rank","global_score_rank","relation_category","selection_reason","status")}
    return payload|dict(candidates=page,candidate_metadata=meta,candidate_count=len(pool),offset=offset,next_offset=end if end<len(pool)else None,
                        selection_counts=pred["selection_counts"],isolated_node_ids=pred["isolated_node_ids"])


def returned_candidates(brief, revision, evidence):
    """None means no verified receipt. An empty mapping is a verified zero-candidate result."""
    pool = candidates(brief)
    pred = brief["prediction"]
    paged = pred.get("feature_protocol") == "query-path-153-47-12/1"
    visible = None
    for item in evidence:
        if (item["agent"] != "topology" or item["tool"] != "consult_access"
                or not item["receipt"]["ok"] or item["arguments"]["brief_revision"] != revision):
            continue
        page = item["receipt"].get("data")
        args = item["arguments"]
        if (not isinstance(page, dict) or page.get("brief_revision") != revision
                or page.get("model") != pred["model"] or page.get("status") != pred["status"]
                or page.get("input_sha256") != pred.get("input_sha256")
                or page.get("checkpoint", page.get("checkpoint_sha256")) != pred.get("checkpoint_sha256")):
            continue
        if not paged:
            if page.get("candidates") == pool:
                return pool
            continue
        try:
            offset, expected = candidate_page(pool, args)
        except ToolError:
            continue
        end = offset + len(expected)
        if (page.get("offset") != offset or page.get("candidate_count") != len(pool)
                or page.get("next_offset") != (end if end < len(pool) else None)):
            continue
        if page.get("candidates") == expected:
            if visible is None:
                visible = {}
            visible.update(expected)
    return visible


def context(obs, data, role, store, *, local=False, evidence=()):
    n, b, stale = data[BRIEF]
    if not b or stale:
        return obs
    if role == "topology":
        rev, d, expired = store.describe([PARTS])[PARTS]
        if expired or not d or "serial" not in d:
            d = blank(b, n)
        for k in ("room_types", "access_logits", "annotation", "service_keys", "ratio_reference",
                  "destinations", "chapter_3_2", "train_annotation", "services_m2"):
            obs.pop(k, None)
        obs["draft"] = summary(d, b, rev, local=local)
        obs["edit_note"] = "现有房号无需定义。直接追加关系。可穿行候诊也可直接接 gate，无需额外转接节点。" if local else (
            "先定公共与内部骨架、入口和它们间的联系，再分组接入。房号已齐，全程无需再创建房间。"
        )
        if not d["missing"] and d["links"]:
            obs["edit_note"] = "站点接入已齐。核准要求后立即 organize_ground_floor，无需 read_state。"
        obs["no_patient_door"] = sorted(internal_rooms(b))
        if d["missing"] and d["links"] and not d["pending"]:
            affected = access_issues(d, b, local)
            first = d["missing"][0]
            key = d["groups"].get(first)
            obs["draft"]["next"] = {k: v for k, v in affected.items() if d["groups"].get(k) == key}
        if not d["missing"] and d["links"]:
            try:
                compile_graph(d, b, local=local)
            except ToolError as error:
                obs["edit_note"] = "先修订现有冲突 " + str(error)
        if local:
            obs["boundary"] = "局部只用房号和自行新建的交通节点。main 和 staff 均需面向可中转空间，窗口前的等候需直接面向柜台。独立医护口可用 del gate staff 撤销。"
        obs["counter_candidates"] = sorted(counters(b["clinical"]))
        obs["requirements"] = b["clinical"]["requirements"]
        obs["must_from_brief"] = [
            f"{e['a']} {e['mode']} {e['b']}" for e in obs["requirements"]
            if e["level"] == "must" and e["mode"] != "separate"
        ]
        if local:
            obs["scope_note"] = "仅本科室。可穿行候诊的标记为 through 房号。不要将等候空间重复创建为额外的hub。"
        obs["prediction"] = {k: b["prediction"].get(k) for k in ("model", "status", "budget")}
        if pool := returned_candidates(b, n, evidence):
            obs["consulted_sample"] = dict(list(pool.items())[:12])
            obs["consulted_note"] = "P编号指明的两个端点须有必须门或开敞才算adopt，工作门也算。窗口或间接服务用reject。"
    if role in ("lead", "layout", "reviewer", "topology"):
        obs.pop("organization", None)
        if "committed" in obs:
            obs["committed_count"] = len(obs.pop("committed"))
        _, org, stale = data[ORG]
        if org and not stale:
            g = org["intent"]["graph"]
            obs["preferences"] = {
                e["id"]: [e["type"], e["a"], e["b"]] for e in g["relations"] if e["level"] == "prefer"
            }
            if role == "layout" and not local:
                obs["interfaces"] = [[e["id"], e["a"], e["b"], e["type"]]
                                     for e in g["relations"] if e["type"] in OPENINGS
                                     and (local or e["type"] == "interface" or
                                          g["nodes"][e["a"]]["group"] != g["nodes"][e["b"]]["group"])]
                obs["groups"] = {k: v["group"] for k, v in g["nodes"].items()}
            if local and role == "layout":
                obs["intended"] = [[e["id"], e["a"], e["type"], e["b"]] for e in g["relations"]]
        _, study, stale = data[STUDY]
        if study and not stale:
            obs["study"] = study["report"][-3:]
        elif study and role == "topology":
            obs.pop("study", None)
    return obs


def decisions(b, graph, reviews):
    pool = candidates(b)
    choices = []
    for item in reviews:
        key = item["id"]
        if key not in pool:
            raise ToolError("prediction", f"{key} 不在本版预测，consult_access 查询编号")
        a, c, score = pool[key]
        choices.append(item | dict(a=a, b=c, logit=score))
    check_prediction(graph, b, choices)
    return choices


def organize(a, read, *, local=False):
    b = current(read, BRIEF, a["brief_revision"])
    d = current(read, PARTS, a["sections_revision"])
    if "serial" not in d:
        raise ToolError("version", "须使用新草稿")
    p = b["problem"]
    if local and "main" not in d["gates"]:
        raise ToolError("gate", "补 gate main 节点")
    gaps = access_issues(d, b, local)
    if gaps:
        k = next(iter(gaps))
        group = d["groups"].get(k)
        segment = {t: reasons for t, reasons in gaps.items() if d["groups"].get(t) == group}
        raise ToolError("access", f"先检查 {group or '交通节点'} {segment}，仅必须关系计入接入")
    g, sizes = compile_graph(d, b, local=local)
    if local:
        bind_brief(g, b)
        planar_contacts(g)
    else:
        g = checked_graph(b, g, sizes)
    assertions(a["decision"], g)
    reviews = decisions(b, g, a["review"])
    claims = [dict(id=e["id"], a=e["a"], b=e["b"], type=e["type"])
              for e in g["relations"] if e["level"] == "must" and e["source"] == "topology"]
    intent = dict(
        version=g["version"], graph=g, sizes=sizes, project=fingerprint(p),
        internal=sorted(internal_rooms(b)), claims=claims, review=reviews,
        free_text="未核实", prior=a["decision"], submitted_lines=d["lines"],
        prediction_input=b["prediction"].get("input_sha256"),
    )
    return make(d["sources"] | {PARTS: a["sections_revision"]}, intent=intent, decision=a["decision"])


def study(a, read):
    # A selected optional cut is a condition of this trial only. Never change the
    # published graph, and always measure the candidate against the original levels.
    from layout_engine.cold_floor import solve
    from layout_engine.study import summary as measures
    from layout_engine.validation import measure
    from .cluster import report
    from .traffic_claims import commitments

    org = current(read, ORG, a["organization_revision"])
    intent = org["intent"]
    b = current(read, BRIEF)
    graph = intent["graph"]
    choices = set(a["pursue"])
    eligible = {e["id"] for e in graph["relations"] if e["level"] == "prefer" and e["type"] in OPENINGS}
    if choices - eligible:
        raise ToolError("preference", f"可选择试做的优先开口 {sorted(eligible)}")
    if not choices:
        result = draft(a, read)
    else:
        # Reuse the ordinary rebind and version history without an extra solve.
        result = draft(a | dict(controls=[]), read)
        search = graph | dict(relations=[
            e | dict(level="must", trial_condition="prefer") if e["id"] in choices else e
            for e in graph["relations"]
        ])
        planar_contacts(search)
        trials = result["trials"]
        for control in a["controls"]:
            row = solve(b["problem"], search, intent["sizes"], control)
            if not row["errors"]:
                check = measure(b["problem"], intent, row["plan"])
                row.update(check=check, errors=check["errors"], metrics=measures(check),
                           claims=commitments(intent, check))
            trials.append(row)
        result["report"] = [report(t, i) for i, t in enumerate(trials, 1)]
    for row in result["trials"][-len(a["controls"]):]:
        row["layout_choice"] = dict(pursue=sorted(choices), reason=a["decision"])
    for row, info in zip(result["trials"], result["report"]):
        info["layout_choice"] = row.get("layout_choice")
        if not row["errors"]:
            info["claims"] = len(row["claims"])
            info["preferences_met"] = [e["id"] for e in graph["relations"]
                                       if e["level"] == "prefer" and e["id"] in row["check"]["verified"]]
        elif "local_conflict" in info:
            unit = info["local_conflict"]["unit"]
            info["local_conflict"]["affected"] = sorted(k for k, v in graph["nodes"].items()
                                                        if v["group"] == unit)
    return result


TOPOLOGY = ("consult_access", EDIT.name, ORGANIZE.name)


def topology_tools(store, *, local=False):
    review = object_schema(id=NAME, action={"enum": ["adopt", "reject"]}, reason=SHORT_TEXT)
    return (
        Tool("consult_access", "读取本版 Analyst 任务书的所选模型候选或显式关闭回执与证据边界。",
             object_schema(brief_revision=POS,offset={"type":"integer","minimum":0},limit={"type":"integer","minimum":1,"maximum":128})|{"required":["brief_revision"]}, partial(consult, read=store.read)),
        replace(EDIT, run=partial(edit, local=local)),
        Tool(ORGANIZE.name, "核验草稿并发布。sections_revision 为 draft.revision。review 引用预测 P编号。"
             "采纳 adopt 必须有直接通行门或开敞，拒绝直连或改间接联系用 reject 并解释。",
             object_schema(**BASE, brief_revision=POS, sections_revision=POS, review=seq(review, 0, 15)),
             partial(organize, local=local), publishes=ORG),
    )


def publish_program(a, read):
    """A terminology correction cannot silently change a frozen access policy."""
    from .clinical import conditions
    from .clinical_program import basis
    from .group_brief import PROJECT

    project = current(read, PROJECT, a["project_revision"])
    edits = a["corrections"]
    if edits:
        original = conditions(project, [], a["priority"])
        proposed = conditions(project, edits, a["priority"])

        def permissions(profile):
            brief = dict(problem=project, clinical=profile)
            return counters(profile), internal_rooms(brief)

        before, after = permissions(original), permissions(proposed)
        changed = set().union(*(x ^ y for x, y in zip(before, after)))
        if changed:
            raise ToolError("frozen_access", f"不能改写原柜台或内部权限 {sorted(changed)}。"
                            "房表已有分类，无必要纠错时 corrections 填 []")
    args = {k: v for k, v in a.items() if k != "corrections"}
    return basis(args | dict(types=edits), read)


def design_tools(project, store):
    result = list(topology_tools(store))
    for tool in contracts(project):
        if tool.publishes in {PARTS, ORG}:
            continue
        if tool.publishes == BRIEF:
            props = dict(tool.parameters["properties"])
            props["corrections"] = props.pop("types") | dict(
                description="仅限有证据的个别分类纠错，无误填 []，不可复写原房表或变更柜台与内部权限。")
            tool = replace(tool, parameters=object_schema(**props), run=publish_program,
                           description="核对并发布已冻结的完整程序。仅列科内少量关系，分类已标注，无纠错填 corrections=[]。")
        if tool.name == GENERATE.name:
            props = tool.parameters["properties"] | {"pursue": seq(NAME, 0, 20)}
            tool = replace(tool, run=study, parameters=object_schema(**props),
                           description="03A冷启动。pursue 填本次决定争取的优先门/开敞 ID，空数组可放宽。"
                           "若指定，额外开口仅作该次试排条件，冲突时可撤回。按原图复核。")
        result.append(tool)
    return tuple(result)
