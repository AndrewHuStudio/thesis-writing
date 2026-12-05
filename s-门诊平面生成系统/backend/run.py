"""Line-delimited progress on stdout; optional UTF-8 JSON handoff on disk."""

import argparse
import json
import os
from pathlib import Path
import sys

from integrations.ai import api_config
from tools.program_draft import draft_program
from domain.brief_boundary import extract_design_boundary
from agents.requirements.chat import converse, interpret
from domain.inputs import DesignError, boundary_from
from domain.construction_scale import empty_schedule, ordinary_outpatient_request, scale_from_request
from tools.setback_program import propose_from_setback
from tools.brief_text import read_brief
from integrations.resources import ROOT, read_vocabulary


def read_object(path):
    result = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(result, dict):
        raise DesignError(f"{path.name} must contain one JSON object")
    return result


def emit(value):
    if value.get("status") == "crew_tool" and value.get("kind") == "stage":
        return
    if os.getenv("MEDIPLAN_REVIEW_LOG") and value.get("kind") != "text_delta":
        from integrations.review_trace import observe
        observe("pipe", event=value)
    print(json.dumps(value, ensure_ascii=False, allow_nan=False), flush=True)


def run_request(mode, source, brief, program, allow_api, output=None, *, publish=None):
    publish = publish or emit
    vocabulary = read_vocabulary()
    from orchestration.generation_request import boundary_with_reference, generation_input, generation_report
    from orchestration.workflow import execute

    if mode == "run":
        if source.get("concept_authorization") is not None:
            from orchestration.concept_generation import generate_concept
            result = generate_concept(source, vocabulary, publish)
        else:
            state = generation_input(source, program, vocabulary)
            api = api_config(ROOT) if allow_api and source.get("topology") is None else None
            state = execute(state, vocabulary, api, confirmed=True, emit=publish)
            result = generation_report(source, state)
    else:
        if not isinstance(brief, str) or len(brief) > 16000:
            raise DesignError("Provide task brief text with at most 16,000 characters")
        state = {"brief": brief.strip()}
        user_message = source.get("message", "")
        if not isinstance(user_message, str) or len(user_message) > 2000:
            raise DesignError("Provide a chat message with at most 2,000 characters")
        if user_message.strip():
            state["user_message"] = user_message.strip()
        api = api_config(ROOT) if allow_api and source.get("topology") is None else None
        design_boundary = source.get("design_boundary")
        if source.get("boundary") is None:
            if state["brief"]:
                design_boundary = extract_design_boundary(state["brief"])
            if isinstance(design_boundary, dict) and design_boundary.get("status") == "ready":
                source = {**source, **design_boundary}
        from_setback = source.get("building_setback") and not state["brief"] and empty_schedule(program)
        scale = scale_from_request(source) if from_setback else None
        if scale is not None and not source.get("boundary") and (not user_message.strip() or ordinary_outpatient_request(source)):
            result = propose_from_setback(source, scale, vocabulary)
            publish({"kind": "stage", "stage": "task", "status": "awaiting_confirmation", "room_count": len(result["rooms"])})
        elif from_setback and not source.get("boundary"):
            if not scale:
                raise DesignError("已取得建筑退线，请注明建设规模的数值和口径（首层或全楼建筑面积）。")
            if not api:
                raise DesignError("请用需求分析对话处理补充要求，或提供已核对的空间清单。")
            from agents.requirements.actions import execute_action
            _, reply = execute_action("propose", api, dict(source), publish)
            result = reply["draft"]
            publish({"kind": "stage", "stage": "task", "status": "awaiting_confirmation", "room_count": len(result["rooms"])})
        elif source.get("boundary") is None and state["brief"]:
            if not api:
                raise DesignError("提取空间清单需要授权使用模型。")
            publish({"kind": "stage", "stage": "task", "status": "running", "tools": ["draft_program"]})
            result = draft_program(api, None, state["brief"], vocabulary, state.get("user_message", ""))
            publish({"kind": "stage", "stage": "task", "status": "awaiting_confirmation", "room_count": len(result["rooms"])})
        else:
            state["boundary"] = boundary_with_reference(source, design_boundary)
            state = execute(state, vocabulary, api, confirmed=False, emit=publish)
            result = state["program"]
            if "brief_reference" in state["boundary"]:
                result["design_boundary"] = {**design_boundary, "entrance_edge": source.get("entrance_edge"),
                                             "entrance_point": source.get("entrance_point")}
    if output:
        with output.open("x", encoding="utf-8") as target:
            json.dump(result, target, ensure_ascii=False, allow_nan=False, indent=2)
            target.write("\n")
    if mode == "propose":
        publish({"kind": "result", "status": "draft", "draft": result})
        return 0
    publish({"kind": "result", "status": result["status"], "report": result})
    return 0 if result["layout"] else 2


def main(argv=None):
    publish = emit
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("propose", "run", "extract", "chat", "conversation", "boundary_plan", "coordinate", "mediplan", "requirements", "topology", "preview_attachment", "room_types", "site_bounds"))
    parser.add_argument("--action", help="Apply a requirements action to a saved --input draft")
    parser.add_argument("--input", type=Path)
    parser.add_argument("--pipe", action="store_true", help="Read a single UTF-8 request from stdin")
    parser.add_argument("--brief", type=Path, help="Optional user-authorized document for propose")
    parser.add_argument("--program", type=Path, help="Reviewed program for run, if not embedded in input")
    parser.add_argument("--allow-api", action="store_true", help="Authorize external API use for the selected inputs")
    parser.add_argument("--out", type=Path, help="Save the draft or final report to a new file")
    args = parser.parse_args(argv)
    if (args.mode == "propose" and args.program) or (args.mode == "run" and args.brief):
        parser.error("--program is for run; --brief is for propose")
    if args.pipe and (args.input or args.brief or args.program or args.out):
        parser.error("--pipe does not accept file options")
    if not args.pipe and (args.mode in ("extract", "chat", "conversation", "boundary_plan", "coordinate", "mediplan", "preview_attachment", "room_types") or
                          not args.input and not (args.mode == "requirements" and args.brief)):
        parser.error("Use --input for file mode or --pipe for an in-memory request")
    try:
        if args.out and args.out.exists():
            raise DesignError("The output file already exists; choose a new path")
        if args.pipe:
            raw = sys.stdin.read()
            if os.getenv("MEDIPLAN_REVIEW_LOG"):
                from integrations.runtime_identity import record_runtime
                record_runtime()
            ids = os.getenv("MEDIPLAN_EXECUTION")
            if ids:
                from integrations.execution_events import ExecutionEvents
                publish = ExecutionEvents(emit, json.loads(ids), raw, args.mode)
            source = json.loads(raw)
            if not isinstance(source, dict):
                raise DesignError("The backend request must be a JSON object")
            if ids:
                if args.mode in ("coordinate", "mediplan"):
                    source["execution_events"] = True
                publish(dict(kind="stage", stage="execution", status="received"))
        if args.mode == "topology":
            from orchestration.topology_request import topology_request
            source = source if args.pipe else read_object(args.input)
            if not isinstance(source, dict):
                raise DesignError("拓扑输入应为 JSON 对象。")
            graph = topology_request(source, args.allow_api, publish)
            if args.out:
                with args.out.open("x", encoding="utf-8") as target:
                    json.dump(graph, target, ensure_ascii=False, allow_nan=False, indent=2)
                    target.write("\n")
            publish({"kind": "result", "status": graph.get("status", "completed"), "topology": graph})
            return 0
        if args.mode == "requirements":
            from agents.requirements.floor_requirements import process
            if args.pipe:
                request = source
            elif args.brief:
                request = {"action": "analyze", "path": str(args.brief)}
            else:
                request = read_object(args.input)
                if args.action:
                    key = "packet" if request.get("schema_version") == "floor_topology_input.v1" else "draft"
                    request = {"action": args.action, key: request}
            if not isinstance(request, dict):
                raise DesignError("首层需求输入应为 JSON 对象。")
            publish({"kind": "stage", "stage": "task", "status": "running", "tools": [request.get("action", "analyze")]})
            if args.allow_api and request.get("action", "analyze") == "analyze":
                from agents.requirements.brief_intake import floor_upload
                def progress(**fields):
                    publish(dict(kind="stage", stage="task", status="running", **fields))

                draft = floor_upload(request.get("path"), True, lambda text: progress(activity=text),
                                     start_tool=lambda name: progress(tools=[name]),
                                     on_verified=lambda model, findings: progress(model=model, verified_findings=findings),
                                     checkpoint=request.get("analysis"), on_checkpoint=lambda value: progress(analysis_checkpoint=value))
                result = dict(status=draft["status"], draft=draft)
            else:
                result = process(request, case_progress=lambda phase: publish(dict(
                    kind="stage", stage="task", status="running", search_phase=phase)))
            if args.out:
                with args.out.open("x", encoding="utf-8") as target:
                    json.dump(result.get("handoff") or result.get("draft") or result, target, ensure_ascii=False, indent=2, allow_nan=False)
                    target.write("\n")
            publish({"kind": "stage", "stage": "task", "status": "completed"})
            publish({"kind": "result", **result})
            return 0
        if args.pipe:
            if args.mode == "room_types":
                names = read_vocabulary()["type_names"]
                publish({"kind": "result", "room_types": {key: value for key, value in names.items() if key != "corridor"}})
                return 0
            if args.mode == "site_bounds":
                from domain.floor_draft import site_areas
                publish({"kind": "result", **site_areas(source.get("redline"), source.get("setback"),
                                                       reuse_setback=source.get("reuse_setback") is True,
                                                       selected=source.get("selected"))})
                return 0
            if args.mode == "preview_attachment":
                from tools.attachment_content import attachment_preview
                publish({"kind": "result", **attachment_preview(source.get("path"))})
                return 0
            if args.mode == "coordinate":
                if not args.allow_api:
                    raise DesignError("总调度需要启用模型服务。")
                from orchestration.coordinator_graph import execute_rhino_coordinate
                publish({"kind": "result", **execute_rhino_coordinate(source, lambda: api_config(ROOT), publish)})
                return 0
            if args.mode == "mediplan":
                from orchestration.mediplan import execute_turn
                result = execute_turn(source, args.allow_api, publish)
                publish({"kind": "result", **result})
                return 1 if result["status"] == "failed" else 2 if result["status"] == "no_layout_found" else 0
            if args.mode == "extract":
                from agents.requirements.brief_intake import extract_upload
                result = extract_upload(source, args.allow_api, publish)
                publish({"kind": "result", **result})
                return 0
            if args.mode in ("chat", "conversation", "boundary_plan"):
                def chat_config():
                    if not args.allow_api:
                        raise DesignError("Chat interpretation requires approval to use the external API")
                    return api_config(ROOT)

                def text_delta(chunk):
                    publish({"kind": "text_delta", "text": chunk})

                if args.mode == "boundary_plan":
                    from agents.boundary_plan import plan_boundary
                    result = plan_boundary(chat_config(), source, text_delta)
                elif args.mode == "conversation":
                    result = converse(chat_config, source, text_delta)
                else:
                    config = chat_config()
                    publish({"kind": "stage", "stage": "task", "status": "running", "tools": ["读取项目空间清单"]})
                    vocabulary = read_vocabulary()
                    boundary = boundary_from(source)
                    publish({"kind": "stage", "stage": "task", "status": "running", "tools": ["解析清单请求"]})
                    result = interpret(config, boundary, source.get("program"), source.get("message"),
                                       vocabulary, text_delta)
                    publish({"kind": "stage", "stage": "task", "status": "completed"})
                publish({"kind": "result", "status": result["action"]} | result)
                return 0
            brief = source.get("brief", "")
            program = source.get("program")
        else:
            source = read_object(args.input)
            brief = read_brief(args.brief)
            program = read_object(args.program) if args.program else source.get("program")
        return run_request(args.mode, source, brief, program, args.allow_api, args.out, publish=publish)
    except (OSError, ValueError, RuntimeError) as exc:
        publish({"kind": "error", "status": "failed", "message": str(exc)})
        return 1


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
