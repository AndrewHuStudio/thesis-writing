"""Export the same Lead graph for local LangGraph Studio and launch its API."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from agents.lead import mediplan
from core.model import ApiyiModel
from core.observability import PROJECT, ROOT, settings
from core.store import Store


def launch():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=2024)
    parser.add_argument("--trace", action="store_true", help="Enable redacted Studio traces in MediPlan-V2")
    args = parser.parse_args()
    values = dict(os.environ) | settings()
    if args.trace and not values.get("LANGSMITH_API_KEY"):
        parser.error("set LANGSMITH_API_KEY before enabling Studio traces")
    values.update(LANGSMITH_PROJECT=PROJECT, LANGSMITH_HIDE_INPUTS="true", LANGSMITH_HIDE_OUTPUTS="true",
                  LANGSMITH_TRACING="true" if args.trace else "false", LOG_COLOR="false", PYTHONUTF8="1")
    binary = Path(sys.executable).with_name("langgraph.exe" if sys.platform == "win32" else "langgraph")
    command = [str(binary), "dev", "--host", "127.0.0.1", "--port", str(args.port), "--no-browser", "--no-reload"]
    return subprocess.call(command, cwd=ROOT, env=values)


if __name__ == "__main__":
    sys.exit(launch())
else:
    configuration = settings()
    path = Path(configuration.get("MEDIPLAN_STUDIO_DB", ROOT / ".studio.sqlite3"))
    graph = mediplan(ApiyiModel.from_env(configuration), Store(path))
