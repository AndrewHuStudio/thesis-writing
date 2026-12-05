"""Local runtime paths shared by the CLI and Studio."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "workspace"
LOGS = WORKSPACE / "logs"
STATE = WORKSPACE / "state"
ACCEPTANCE = WORKSPACE / "acceptance"
TEMP = WORKSPACE / "temp"


def prepare_workspace():
    for directory in (LOGS, STATE, ACCEPTANCE, TEMP):
        directory.mkdir(parents=True, exist_ok=True)
