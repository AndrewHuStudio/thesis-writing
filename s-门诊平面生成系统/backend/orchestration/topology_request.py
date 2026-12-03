"""Handle topology requests at the same interface used by Rhino and the pipe."""

from agents.floor_topology import design_floor
from agents.topology import design_zone
from domain.inputs import DesignError, boundary_from, validate_program
from integrations.ai import api_config
from integrations.resources import ROOT, read_vocabulary
from domain.floor_draft import fingerprint
from domain.topology_coordination import received_task
from orchestration.topology_design import design_turn


def topology_request(source, allow_api, emit):
    def stage(name, status, **fields):
        emit(dict(kind="stage", stage=name, status=status, **fields))

    previous = source.get("previous") or {}
    if not isinstance(previous, dict):
        raise DesignError("上一版拓扑需要对象。")
    legacy_zone = "program_confirmed" in source and source.get("program") and source.get("boundary")
    task = received_task(source)
    if (task or "input" in source or source.get("explore") is True or previous.get("design_version") or source.get("select") or
            not (legacy_zone or "packet" in source) or ("packet" in source and not allow_api)):
        api = None
        if allow_api and (source.get("feedback") or source.get("message") or task.get("focus")):
            try:
                api = api_config(ROOT, requirements=True)
            except DesignError as exc:
                stage("topology", "degraded", reason=str(exc))
        return design_turn(source, stage, api)
    api = None
    if allow_api:
        try:
            api = api_config(ROOT, requirements=True)
        except DesignError as exc:
            stage("topology", "degraded", reason=str(exc))
    if api is None and ("packet" in source or source.get("feedback")):
        prior = previous.get("design")
        return design_turn(dict(source, previous=prior), stage)
    try:
        vocabulary = read_vocabulary()
    except OSError as exc:
        stage("topology", "degraded", reason=f"训练词表不可用，使用功能语义基线。{exc}")
        return design_turn(dict(source, previous=previous.get("design")), stage, api)
    if "packet" in source:
        try:
            graph = design_floor(source, vocabulary, api, stage)
        except (ImportError, FileNotFoundError) as exc:
            stage("topology", "degraded", reason=str(exc))
            return design_turn(dict(source, previous=None), stage, api)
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
    return graph
