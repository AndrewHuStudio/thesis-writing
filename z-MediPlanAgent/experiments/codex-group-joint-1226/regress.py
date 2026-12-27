"""Use exactly the two frozen manifests. No online tracing or external engines."""
import ast
import os
import sys

from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent
PREV = ROOT.parent / "codex-clinical-topology-1226"
sys.path.insert(0, str(PREV))


if __name__ == "__main__":
    os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false", MEDIPLAN_SCALE_RUN="denied")
    if sys.argv[1] == "v11":
        import v11
        v11.HERE = ROOT
        v11.main("readback")
    else:
        import regression
        sys.addaudithook(regression.offline)
        main, extra = [ast.literal_eval((PREV / ("regression-" + name + ".log"))
                       .read_text(encoding="utf-8-sig").splitlines()[0]) for name in ("08", "extra")]
        assert main[:4] == extra[:4] and len(main) == 65 and len(extra) == 8
        args = {"main": main, "extra": extra, "isolate":main[:4]+["tests/test_commission_contract.py"]}[sys.argv[1]]
        print(args, flush=True)
        sys.exit(pytest.main(args))
