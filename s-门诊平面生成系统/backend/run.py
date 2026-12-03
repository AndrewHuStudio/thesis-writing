"""Line-delimited progress on stdout; optional UTF-8 JSON handoff on disk."""

import argparse
import json
from pathlib import Path
import sys

from integrations.ai import api_config
from tools.program_draft import draft_program
from domain.brief_boundary import extract_design_boundary
from agents.requirements.chat import converse, interpret
from domain.inputs import DesignError, boundary_from, validate_program
from tools.brief_text import read_brief
from integrations.resources import ROOT, read_vocabulary


def read_object(path):
    result = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(result, dict):
        raise DesignError(f"{path.name} must contain one JSON object")
    return result


def emit(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False), flush=True)


def run_request(mode, source, brief, program, allow_api, output=None):
    vocabulary = read_vocabulary()
    state = {}
    if mode == "run":
        state["program"] = validate_program(program, vocabulary["types"])
        state["compare_schemes"] = source.get("compare_schemes") is True
    else:
        if not isinstance(brief, str) or len(brief) > 16000:
            raise DesignError("Provide task brief text with at most 16,000 characters")
        state["brief"] = brief.strip()
        user_message = source.get("message", "")
        if not isinstance(user_message, str) or len(user_message) > 2000:
            raise DesignError("Provide a chat message with at most 2,000 characters")
        if user_message.strip():
            state["user_message"] = user_message.strip()
    api = api_config(ROOT, requirements=mode == "propose") if allow_api and source.get("topology") is None else None
    design_boundary = source.get("design_boundary")
    if source.get("boundary") is None:
        if mode == "propose" and state["brief"]:
            design_boundary = extract_design_boundary(state["brief"])
        elif mode == "run" and not design_boundary:
            design_boundary = program.get("design_boundary")
        if isinstance(design_boundary, dict) and design_boundary.get("status") == "ready":
            source = {**source, **design_boundary}
    if mode == "propose" and source.get("boundary") is None and state["brief"]:
        if not api:
            raise DesignError("提取空间清单需要授权使用模型。")
        emit({"kind": "stage", "stage": "task", "status": "running", "tools": ["draft_program"]})
        result = draft_program(api, None, state["brief"], vocabulary, state.get("user_message", ""))
        emit({"kind": "stage", "stage": "task", "status": "awaiting_confirmation", "room_count": len(result["rooms"])})
    else:
        from orchestration.workflow import execute, result_from
        state["boundary"] = boundary_from(source)
        if isinstance(design_boundary, dict) and design_boundary.get("boundary") == source.get("boundary"):
            state["boundary"]["brief_reference"] = {key: design_boundary[key] for key in
                ("scope", "coordinate_frame", "evidence") if key in design_boundary}
        if mode == "run" and source.get("topology") is not None:
            from domain.topology_graph import generation_program
            state["topology"] = source["topology"]
            if state["topology"].get("design_version") == "plan_topology.v1":
                from tools.topology_handoff import confirmed_projection
                state["program"], state["topology"] = confirmed_projection(source["topology"],
                    source.get("confirmed_topology"), state["boundary"], state["program"], vocabulary)
            else:
                state["program"] = generation_program(state["boundary"], state["program"], state["topology"],
                                                      source.get("confirmed_topology"))
        state = execute(state, vocabulary, api, confirmed=mode == "run", emit=emit)
        result = state["program"] if mode == "propose" else result_from(state)
        if mode == "run" and (source.get("topology") or {}).get("design_version"):
            from domain.topology_coordination import model_summary
            result["topology"]["access_gcn"] = model_summary(source["topology"])
            result["topology"]["selected_design"] = {k: source["topology"][k] for k in ("checksum", "revision", "selected")}
            result["topology"]["review_items"] = source["topology"]["handoff"]["review_items"]
        if mode == "propose" and "brief_reference" in state["boundary"]:
            result["design_boundary"] = {**design_boundary, "entrance_edge": source.get("entrance_edge"),
                                         "entrance_point": source.get("entrance_point")}
    if output:
        with output.open("x", encoding="utf-8") as target:
            json.dump(result, target, ensure_ascii=False, allow_nan=False, indent=2)
            target.write("\n")
    if mode == "propose":
        emit({"kind": "result", "status": "draft", "draft": result})
        return 0
    emit({"kind": "result", "status": result["status"], "report": result})
    return 0 if result["layout"] else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("propose", "run", "extract", "chat", "conversation", "boundary_plan", "coordinate", "requirements", "topology", "preview_attachment", "room_types"))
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
    if not args.pipe and (args.mode in ("extract", "chat", "conversation", "boundary_plan", "coordinate", "preview_attachment", "room_types") or
                          not args.input and not (args.mode == "requirements" and args.brief)):
        parser.error("Use --input for file mode or --pipe for an in-memory request")
    try:
        if args.out and args.out.exists():
            raise DesignError("The output file already exists; choose a new path")
        if args.mode == "topology":
            from orchestration.topology_request import topology_request
            source = json.load(sys.stdin) if args.pipe else read_object(args.input)
            if not isinstance(source, dict):
                raise DesignError("拓扑输入应为 JSON 对象。")
            graph = topology_request(source, args.allow_api, emit)
            if args.out:
                with args.out.open("x", encoding="utf-8") as target:
                    json.dump(graph, target, ensure_ascii=False, allow_nan=False, indent=2)
                    target.write("\n")
            emit({"kind": "result", "status": graph.get("status", "completed"), "topology": graph})
            return 0
        if args.mode == "requirements":
            from agents.requirements.floor_requirements import process
            if args.pipe:
                request = json.load(sys.stdin)
            elif args.brief:
                request = {"action": "analyze", "path": str(args.brief)}
            else:
                request = read_object(args.input)
                if args.action:
                    key = "packet" if request.get("schema_version") == "floor_topology_input.v1" else "draft"
                    request = {"action": args.action, key: request}
            if not isinstance(request, dict):
                raise DesignError("首层需求输入应为 JSON 对象。")
            emit({"kind": "stage", "stage": "task", "status": "running", "tools": [request.get("action", "analyze")]})
            if args.allow_api and request.get("action", "analyze") == "analyze":
                from agents.requirements.brief_intake import floor_upload
                def progress(**fields):
                    emit(dict(kind="stage", stage="task", status="running", **fields))

                draft = floor_upload(request.get("path"), True, lambda text: progress(activity=text),
                                     start_tool=lambda name: progress(tools=[name]),
                                     on_verified=lambda model, findings: progress(model=model, verified_findings=findings))
                result = dict(status=draft["status"], draft=draft)
            else:
                result = process(request, case_progress=lambda phase: emit(dict(
                    kind="stage", stage="task", status="running", search_phase=phase)))
            if args.out:
                with args.out.open("x", encoding="utf-8") as target:
                    json.dump(result.get("handoff") or result["draft"], target, ensure_ascii=False, indent=2, allow_nan=False)
                    target.write("\n")
            emit({"kind": "stage", "stage": "task", "status": "completed"})
            emit({"kind": "result", **result})
            return 0
        if args.pipe:
            source = json.load(sys.stdin)
            if not isinstance(source, dict):
                raise DesignError("The backend request must be a JSON object")
            if args.mode == "room_types":
                names = read_vocabulary()["type_names"]
                emit({"kind": "result", "room_types": {key: value for key, value in names.items() if key != "corridor"}})
                return 0
            if args.mode == "preview_attachment":
                from tools.attachment_content import attachment_preview
                emit({"kind": "result", **attachment_preview(source.get("path"))})
                return 0
            if args.mode == "coordinate":
                if not args.allow_api:
                    raise DesignError("总调度需要启用模型服务。")
                from orchestration.coordinator import coordinate
                emit({"kind": "result", **coordinate(api_config(ROOT, requirements=True), source, emit)})
                return 0
            if args.mode == "extract":
                from agents.requirements.brief_intake import extract_upload
                result = extract_upload(source, args.allow_api, emit)
                emit({"kind": "result", **result})
                return 0
            if args.mode in ("chat", "conversation", "boundary_plan"):
                def chat_config():
                    if not args.allow_api:
                        raise DesignError("Chat interpretation requires approval to use the external API")
                    return api_config(ROOT, requirements=True)

                def publish(chunk):
                    emit({"kind": "text_delta", "text": chunk})

                if args.mode == "boundary_plan":
                    from agents.boundary_plan import plan_boundary
                    result = plan_boundary(chat_config(), source, publish)
                elif args.mode == "conversation":
                    result = converse(chat_config, source, publish)
                else:
                    config = chat_config()
                    emit({"kind": "stage", "stage": "task", "status": "running", "tools": ["读取项目空间清单"]})
                    vocabulary = read_vocabulary()
                    boundary = boundary_from(source)
                    emit({"kind": "stage", "stage": "task", "status": "running", "tools": ["解析清单请求"]})
                    result = interpret(config, boundary, source.get("program"), source.get("message"),
                                       vocabulary, publish)
                    emit({"kind": "stage", "stage": "task", "status": "completed"})
                emit({"kind": "result", "status": result["action"]} | result)
                return 0
            brief = source.get("brief", "")
            program = source.get("program")
        else:
            source = read_object(args.input)
            brief = read_brief(args.brief)
            program = read_object(args.program) if args.program else source.get("program")
        return run_request(args.mode, source, brief, program, args.allow_api, args.out)
    except (OSError, ValueError, RuntimeError) as exc:
        emit({"kind": "error", "status": "failed", "message": str(exc)})
        return 1


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
