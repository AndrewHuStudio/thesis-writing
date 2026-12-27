"""Replay the previous offline regression manifest plus affected and new tests."""
import ast
import os
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))


def offline(event, args):
    if event in ("socket.connect","socket.getaddrinfo","http.client.connect","urllib.Request"):
        raise PermissionError("offline tests")


if __name__ == "__main__":
    sys.addaudithook(offline)
    os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false", MEDIPLAN_SCALE_RUN="denied")
    manifest = Path("workspace/acceptance/codex-cleanup-1226/final-regression.log")
    args = ast.literal_eval(manifest.read_text(encoding="utf-8-sig").splitlines()[0])
    assert len(args) == 60 and all(s.startswith("tests/test_") and s.endswith(".py") for s in args[4:])
    if len(sys.argv) == 2:
        assert sys.argv[1] in ("phase19_replay", "frozen_study")
        args = args[:4] + ["tests/test_" + sys.argv[1] + ".py"]
    else:
        args.extend(["tests/test_"+name+".py" for name in (
            "receiver_cycles", "clinical_routes", "relation_permissions", "traffic", "campus_revision")])
    print(args, flush=True)
    sys.exit(pytest.main(args))
