"""Identify the Python source tree actually selected for a recorded Rhino invocation."""
from hashlib import sha256
import json
from pathlib import Path
import os
import sys

from integrations.review_trace import observe


def record_model_request(event, args):
    if event == "urllib.Request" and args[0] == "https://api.apiyi.com/v1/chat/completions":
        body = json.loads(args[1])
        observe("model_request", model=body.get("model"), stream=bool(body.get("stream")))


def record_runtime():
    sys.addaudithook(record_model_request)
    root = Path(__file__).resolve().parents[1]
    digest = sha256()
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        if relative.parts[0] not in {"agents", "domain", "integrations", "orchestration", "tools", "run.py", "review_turn.py"}:
            continue
        digest.update(relative.as_posix().encode() + b"\0" + sha256(path.read_bytes()).digest())
    observe("runtime", pid=os.getpid(), parent_pid=os.getppid(), python=sys.executable,
            entry=str(root / "run.py"), backend=str(root), backend_sha256=digest.hexdigest())
