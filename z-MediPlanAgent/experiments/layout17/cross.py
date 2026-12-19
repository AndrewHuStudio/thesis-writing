"""Sensitivity after the holdout. Report separately from the frozen result."""

from experiments.layout14.batch import read

from .batch import execute
from .blind import CONFIG, verify
from .cases import inputs
from .survey import BASE


def main():
    verify()
    raw = read(BASE / "marked.json")["request"]
    main_only = raw | {"entrance_anchors": raw["entrance_anchors"][:1]}
    case = inputs()["Medium"]
    explicit = case | {
        "project": {"layout_site": raw | {"units": "m"}, "fixed_objects": []},
        "id": "MarkedBrief",
    }
    execute("cross", [("MarkedMain", main_only, CONFIG), ("MarkedBrief", explicit, CONFIG)], 2)


if __name__ == "__main__":
    main()
