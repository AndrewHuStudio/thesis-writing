"""Additional control: ask unchanged Layout06 to realize a Layout07 proposal verbatim."""

from experiments.layout06_trials import trial
from experiments.layout07_trials import ROOT, get, check_frozen
from experiments.layout07_cases import commission
from tools.layout07.proposal import instance_plan
from tools.space_instances import expand_instances


def transfer(k):
    patch = get(ROOT / "joint/M/options.json")["alternatives"][k - 1]["patch"]
    c = commission()
    patch["instance_plan"] = instance_plan(patch, expand_instances(patch["nodes"], {})["instances"])
    c["patch"] = patch
    trial(ROOT / "transfer" / str(k), c)


if __name__ == "__main__":
    check_frozen()
    for n in (5, 10, 4):
        transfer(n)
