"""Export the same Lead graph for local LangGraph Studio and launch its API."""

import argparse
import json
import logging
import os
import subprocess
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from core.model import ApiyiModel
from core.observability import PROJECT, settings
from core.store import Store
from core.workspace import LOGS, ROOT, STATE, TEMP, prepare_workspace
from mediplan import DEFAULT_RECURSION_LIMIT, mediplan


def studio_db(values):
    override = values.get("MEDIPLAN_STUDIO_DB")
    if override:
        return ROOT / override
    if (ROOT / ".studio.sqlite3").exists():
        raise ValueError("Migrate .studio.sqlite3 to workspace/state/studio.sqlite3 before starting Studio")
    return STATE / "studio.sqlite3"


def copy_output(pipe, console, handler):
    with pipe:
        for line in pipe:
            handler.handle(logging.LogRecord("studio", logging.INFO, __file__, 0,
                                             line.rstrip("\r\n"), (), None))
            try:
                console.write(line)
                console.flush()
            except (OSError, UnicodeError):
                # A disconnected or non-UTF-8 console must not stop log capture.
                pass


def run_server(command, values):
    handlers = [
        RotatingFileHandler(LOGS / f"studio-{name}.log", maxBytes=5 * 1024 * 1024,
                            backupCount=3, encoding="utf-8", errors="backslashreplace")
        for name in ("stdout", "stderr")
    ]
    try:
        with subprocess.Popen(command, cwd=STATE, env=values, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding="utf-8", errors="replace") as server:
            readers = [Thread(target=copy_output, args=streams)
                       for streams in zip((server.stdout, server.stderr), (sys.stdout, sys.stderr), handlers)]
            for reader in readers:
                reader.start()
            try:
                return server.wait()
            except KeyboardInterrupt:
                return 130
            finally:
                if server.poll() is None:
                    try:
                        server.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        server.terminate()
                        server.wait()
                for reader in readers:
                    reader.join()
    finally:
        for handler in handlers:
            handler.close()


def launch():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=2024)
    parser.add_argument("--trace", action="store_true", help="Enable redacted Studio traces in MediPlan-V2")
    args = parser.parse_args()
    from tools.application_configuration import application_settings
    values = dict(os.environ) | settings() | application_settings()
    if args.trace and not values.get("LANGSMITH_API_KEY"):
        parser.error("set LANGSMITH_API_KEY before enabling Studio traces")
    if (ROOT / ".langgraph_api").exists():
        parser.error("migrate .langgraph_api to workspace/state/.langgraph_api before starting Studio")
    try:
        values["MEDIPLAN_STUDIO_DB"] = str(studio_db(values))
    except ValueError as error:
        parser.error(str(error))
    prepare_workspace()
    values.update(LANGSMITH_PROJECT=PROJECT, LANGSMITH_HIDE_INPUTS="true", LANGSMITH_HIDE_OUTPUTS="true",
                  LANGSMITH_TRACING="true" if args.trace else "false", LOG_COLOR="false",
                  PYTHONUTF8="1", PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1")
    binary = Path(sys.executable).with_name("langgraph.exe" if sys.platform == "win32" else "langgraph")
    command = [str(binary), "dev", "--host", "127.0.0.1", "--port", str(args.port), "--no-browser", "--no-reload"]
    config = json.loads((ROOT / "langgraph.json").read_text(encoding="utf-8"))
    config["dependencies"] = [str(ROOT / dependency) for dependency in config["dependencies"]]
    config["graphs"] = {name: (ROOT / entry).as_posix() for name, entry in config["graphs"].items()}
    config["env"] = str(ROOT / config["env"])
    with TemporaryDirectory(prefix="studio-", dir=TEMP) as directory:
        path = Path(directory) / "langgraph.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        return run_server([*command, "--config", str(path)], values)


if __name__ == "__main__":
    sys.exit(launch())
else:
    prepare_workspace()
    from tools.application_configuration import apply_settings
    apply_settings()
    configuration = settings()
    graph = mediplan(ApiyiModel.from_agent_config(configuration), Store(studio_db(configuration))).with_config(
        recursion_limit=DEFAULT_RECURSION_LIMIT,
    )
