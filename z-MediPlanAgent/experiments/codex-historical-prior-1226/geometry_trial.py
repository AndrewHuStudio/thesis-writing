"""Independent 16-room comparison using the other experiment's unmodified public sampler."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

from candidate import HERE, verify as verify_checkout
from trial import check, FREE

DEST = HERE/"geometry"
OTHER = FREE.parent
SPEC = json.loads((HERE/"geometry_protocol.json").read_bytes())


def gate():
    verify_checkout()
    path = OTHER/"accepted/comparison.json"
    if sha256(path.read_bytes()).hexdigest() != SPEC["comparison"]:
        raise ValueError("Changed acceptance, inspect before running")
    result = json.loads(path.read_bytes())
    check(SPEC["gate"] and result["passed"] and len(result["pairs"]) == 3 and all(
        not x["isomorphic"]["trunk"] and x["passed"] for x in result["pairs"]), "free design not admitted")
    for file, pin in SPEC["files"].items():
        check(sha256((OTHER/file).read_bytes()).hexdigest() == pin, "Changed upstream "+file)


def load_sampler():
    gate()
    sys.path.append(str(OTHER))
    spec = importlib.util.spec_from_file_location("independent_sampling",OTHER/"trial.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    import verify, compare, polish, portals
    for name in ("embed","polish","portals","relations","compare","verify"):
        check(Path(sys.modules[name].__file__).resolve() == OTHER/(name+".py"), "unexpected import "+name)
    return module.trials, verify


class ObservedTypes(dict):
    """Record the sampler's actual history reads without changing the returned values."""
    def __init__(self, payload):
        super().__init__(payload)
        self.calls = []

    def get(self, key, default=None):
        value = super().get(key, default)
        self.calls.append([key,value])
        return value


def save(path, value):
    with path.open("x",encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, separators=(",",":"))
