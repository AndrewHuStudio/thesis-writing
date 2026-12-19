"""Independent check after the blind run. No changes to the frozen search or the first result."""

from hashlib import sha256

import shapely as sh

from core.workspace import ROOT
from experiments.layout14.batch import read, write

from .batch import execute
from .blind import CONFIG, verify
from .survey import BASE


def main():
    verify()
    # Image coordinates on 底图.jpg (960 x 1290), approximate road-side gates.
    # Project the observed fractions, preserving the registered metric 3DM boundary.
    raw = read(BASE / "holdout.json")["request"]
    coordinates = raw["boundary"]["polygon"]["exterior"]
    source = ROOT.parent / "b-任务书/底图.jpg"
    gates = []
    mapping = []
    for key, role, i, j, pixels, at in [
        ("west", "patient", 0, 1, [(210, 662), (104, 1000)], (171, 793)),
        ("east", "emergency", 3, 4, [(730, 1030), (775, 768)], (758, 930)),
    ]:
        fraction = sh.LineString(pixels).project(sh.Point(at), normalized=True)
        a = sh.LineString([coordinates[i], coordinates[j]]).interpolate(fraction, normalized=True)
        mapping.append({"source_segment": pixels, "picked": at, "fraction": fraction, "segment": [i, j]})
        gates.append({"id": key, "point": list(a.coords[0]), "primary": role == "patient", "role": role})
    raw["entrance_anchors"] = gates
    write(
        BASE / "marked.json",
        {"input_sha256": sha256(source.read_bytes()).hexdigest(), "mapping": mapping, "request": raw},
    )
    execute("marked", [("Marked", raw, CONFIG)], 1)


if __name__ == "__main__":
    main()
