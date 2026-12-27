"""Offline campus diagnostic. Exit 2 means no delivered floor, even with a valid brief."""
import argparse
from contextlib import redirect_stderr
from functools import partial
import io
import json
import os
from pathlib import Path
import sys
import tempfile


def offline(event, args):
    if event in {"socket.connect", "socket.sendto", "socket.getaddrinfo"}:
        raise PermissionError("offline research")


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="S, M, L or path to a raw campus project JSON")
    parser.add_argument("--peak", type=int, required=True, help="assumed arrivals per hour")
    args = parser.parse_args()
    sys.addaudithook(offline)
    for key in ("APIYI_API_KEY", "AGENT_MODEL", "BaseURL", "API_KEY", "LANGSMITH_API_KEY"):
        os.environ.pop(key, None)
    for key in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
        os.environ[key] = "false"

    from jsonschema import Draft202012Validator
    from core.artifacts import validate_value
    from core.store import Store
    from core.workspace import ACCEPTANCE, prepare_workspace
    from experiments.campus.schedule import request
    from mediplan import main, mediplan
    from layout_engine.validation import fingerprint
    from tools.application_configuration import apply_settings
    from tools.campus import analyst_tool, design_tools
    from tools.group_brief import ALL, BRIEF, PROJECT
    from tools.group_design import ARTIFACTS

    apply_settings()
    if os.getenv("MEDIPLAN_BUILDING_EXPERIMENT"):
        parser.error("Requires the default campus tool registry")
    project = (request(args.source) if args.source in ("S", "M", "L")
               else json.loads(Path(args.source).read_text("utf-8-sig")))
    if not project.get("campus") or "units" not in project or "brief" in project:
        parser.error("Expected a raw campus commission with units and routes")
    prepare_workspace()
    out = Path(tempfile.mkdtemp(prefix="autonomy-campus-", dir=ACCEPTANCE))
    print(out, flush=True)

    def save(name, data):
        path = out / (name + ".json")
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
        return str(path)

    empty = out / "offline.env"
    empty.touch()
    def stage(name, source, params, options):
        db = out / (name + ".sqlite3")
        cli = ["--db", str(db), "--env-file", str(empty), "--local-research"]
        if main(cli + ["seed", save(name + "-input", {PROJECT: source})]):
            raise RuntimeError("Cannot seed project")
        errors = io.StringIO()
        with redirect_stderr(errors):
            status = main(cli + ["start", source["demand"], *options])
        print(name, status, errors.getvalue())
        save(name + "-start", dict(credentials_withheld=True, exit=status, error=errors.getvalue()))
        if status != 2 or "APIYI requires" not in errors.getvalue():
            raise RuntimeError("Unexpected CLI result")

        store = Store(db)
        mediplan(None, store, local_research=True)  # Assemble only. No model turns.
        tool = analyst_tool(source)
        save(name + "-args", params)
        Draft202012Validator(tool.parameters).validate(params)
        schema = ARTIFACTS[BRIEF]
        store.publish("offline-program", key=BRIEF, expected_revision=0, request=params,
                      produce=partial(tool.run, params), validate=partial(validate_value, BRIEF, schema),
                      dependencies=schema.dependencies)
        return store.read(ALL), cli

    # Explicit research assumptions, with no inferred schedule edits or role messages.
    params = dict(project_revision=1, expected_revision=0, peak_hour=args.peak,
                  dwell_minutes=15, escorts=0.7, per_person=1.8, adjust=[],
                  sharing="保留原任务各单元及工位，未推定跨单元共享。",
                  decision="离线容量假设，入口停留15分钟，陪同比0.7，人均1.8平方米。")
    sizing, _ = stage("size", project, params, ["--task-type", "requirements",
                                               "--task-scope", '{"operation":"program"}'])
    frozen = sizing[BRIEF][1]["problem"]
    state, cli = stage("design", frozen, dict(project_revision=1, expected_revision=0,
                       digest=fingerprint(frozen), decision="完整沿用本轮编制的任务书。"), [])
    brief = state[BRIEF][1]
    p, prior = brief["problem"], brief["prediction"]
    topology = design_tools(p)[1]
    summary = dict(mode="direct tool, no agent turns", rooms=len(p["rooms"]),
                   trips=len(p["trips"]), net=p["brief"]["room_net"], lobby=p["brief"]["lobby"],
                   prior={k: prior.get(k) for k in ("model", "status", "feature_protocol",
                                                   "checkpoint_sha256", "input_sha256")},
                   candidates=len(prior["candidates"]), revisions={k: v[0] for k, v in state.items()},
                   pending_tool=topology.name, required=topology.parameters["required"])
    save("summary", summary)
    print(summary)
    errors = io.StringIO()
    with redirect_stderr(errors):
        status = main(cli + ["handoff"])
    save("handoff", dict(exit=status, error=errors.getvalue()))
    print(errors.getvalue())
    return status


if __name__ == "__main__":
    sys.exit(run())
