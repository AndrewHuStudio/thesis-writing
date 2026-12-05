"""Handle topology requests at the same interface used by Rhino and the pipe."""

from uuid import uuid4

from agents.floor_topology import design_floor
from agents.topology import design_zone
from agents.requirements.topology_review import candidates, review_constraints, save_choice
from domain.inputs import DesignError, boundary_from, validate_program
from integrations.ai import api_config
from integrations.crew_events import crew_tool
from integrations.resources import ROOT, read_vocabulary
from domain.floor_draft import fingerprint
from domain.standard_evidence import topics_in
from domain.topology_coordination import received_task
from orchestration.topology_design import design_turn
from tools.floor_standards import retrieve_standards


def topology_request(source, allow_api, emit):
    def stage(name, status, **fields):
        emit(dict(kind="stage", stage=name, status=status, **fields))

    def finish(graph):
        design = graph.get("design") or graph
        known = (design.get("input") or {}).get("standards") or []
        focus = " ".join((task.get("focus") or "", source.get("feedback") or ""))
        topics = set(topics_in(focus)) - {row.get("topic") for row in known if row.get("evidence_status") == "page_checked"}
        lookup = bool(topics and any(word in focus for word in ("规范", "条文", "标准")))
        if not candidates(design) and not lookup:
            return graph
        call = uuid4().hex
        version = graph["checksum"]
        receipt = dict(id=call, input_version=version)
        label = "复核拓扑与空间需求"
        stage("requirements", "dispatched", handoff=dict(receipt, **{"from": "topology", "to": "requirements"}), task_name=label)
        stage("requirements", "received", specialist_input_version=version)
        stage("requirements", "running", tools=["review_topology_constraints"])
        back = dict(receipt, **{"from": "requirements", "to": "topology"})
        try:
            report = None
            if lookup:
                scope = source.get("floor_draft") or source.get("packet") or design.get("floor_packet") or {}
                prior = (previous.get("requirements_review") or {}).get("standards_lookup") or {}
                if prior and set(prior.get("topics") or []) == topics and not any(
                        phrase in focus for phrase in ("重新检索", "重试检索", "重新查规范")):
                    report = prior
                else:
                    stage("requirements", "running", tools=["retrieve_standards"])
                    with crew_tool(stage, "requirements", "本地知识库查询") as tool:
                        report = retrieve_standards(scope.get("project") or {}, sorted(topics))
                        tool["summary"] = f"返回 {len(report.get('clauses', []))} 条规范"
                design = dict(design, input=dict(design.get("input") or {},
                    standards=[*known, *report.get("clauses", [])]))
            with crew_tool(stage, "requirements", "复核拓扑约束") as tool:
                review = review_constraints(design)
                tool["summary"] = f"返回 {len(review.get('items', []))} 项核对结果"
            if report:
                review["standards_lookup"] = report
        except (ValueError, TypeError, KeyError) as error:
            stage("requirements", "failed", event="failed", handoff=back, task_name=label, reason=str(error))
            return graph
        stage("requirements", "completed", event="returned", handoff=back, task_name=label,
              result={"topology_requirements": review})
        graph["requirements_review"] = review
        graph["checksum"] = fingerprint({k: v for k, v in graph.items() if k != "checksum"})
        return graph

    previous = source.get("previous") or {}
    if not isinstance(previous, dict):
        raise DesignError("上一版拓扑需要对象。")
    task = received_task(source)
    if repair := task.get("candidate_repair"):
        from orchestration.concept_generation import revise_concept_candidate
        graph = revise_concept_candidate(source.get("floor_draft"), previous, repair)
        stage("topology", "completed", repair=graph["repair"], selected=graph["selected"])
        return graph
    if request := source.get("review_requirement"):
        if not isinstance(request, dict):
            raise DesignError("拓扑核对需要指定待核对项和选择。")
        version = previous.get("checksum")
        if not version or source.get("base_checksum") != version or version != fingerprint(
                {k: v for k, v in previous.items() if k != "checksum"}):
            raise DesignError("拓扑核对所属版本已过期，请使用当前图谱。")
        review = previous.get("requirements_review") or {}
        choices = save_choice(review.get("items", []), review.get("choices", {}), request)
        graph = {k: v for k, v in previous.items() if k != "checksum"}
        complete = all(choices.get(row["id"]) in ("adopt", "decline") for row in review["items"])
        graph["requirements_review"] = dict(review, choices=choices, status="reviewed" if complete else "awaiting_review")
        return graph | {"checksum": fingerprint(graph)}
    legacy_zone = "program_confirmed" in source and source.get("program") and source.get("boundary")
    no_entries = ((source.get("packet") or {}).get("site") or {}).get("entry_policy") == "none"
    if (task or no_entries or "input" in source or source.get("explore") is True or previous.get("design_version") or source.get("generation_target") or
            not (legacy_zone or "packet" in source) or ("packet" in source and not allow_api)):
        api = None
        if allow_api and (source.get("feedback") or source.get("message") or task.get("focus")):
            try:
                api = api_config(ROOT)
            except DesignError as exc:
                stage("topology", "degraded", reason=str(exc))
        return finish(design_turn(source, stage, api))
    api = None
    if allow_api:
        try:
            api = api_config(ROOT)
        except DesignError as exc:
            stage("topology", "degraded", reason=str(exc))
    if api is None and ("packet" in source or source.get("feedback")):
        prior = previous.get("design")
        return finish(design_turn(dict(source, previous=prior), stage))
    try:
        vocabulary = read_vocabulary()
    except OSError as exc:
        stage("topology", "degraded", reason=f"训练词表不可用，使用功能语义基线。{exc}")
        return finish(design_turn(dict(source, previous=previous.get("design")), stage, api))
    if "packet" in source:
        try:
            graph = design_floor(source, vocabulary, api, stage)
        except (ImportError, FileNotFoundError) as exc:
            stage("topology", "degraded", reason=str(exc))
            return finish(design_turn(dict(source, previous=None), stage, api))
    else:
        if source.get("program_confirmed") is not True:
            raise DesignError("请先确认已选建筑外轮廓的空间清单，再进行拓扑设计。")
        graph = design_zone(source, boundary_from(source),
                            validate_program(source.get("program"), vocabulary["types"]), vocabulary, api, stage)
    # Keep the legacy projection for its existing viewer; its sibling design carries
    # the adapter's complete independent portfolio, including when an AI draft fails.
    context = source.get("context") if isinstance(source.get("context"), dict) else {}
    turn = dict(source, previous=previous.get("design"), cases=context.get("cases", source.get("cases", [])),
                standards=context.get("standards", source.get("standards", [])))
    graph["design"] = design_turn(turn, lambda *_args, **_fields: None)
    graph["checksum"] = fingerprint({k: v for k, v in graph.items() if k != "checksum"})
    stage("topology", "completed", node_count=len(graph["nodes"]), edge_count=len(graph["edges"]))
    return finish(graph)
