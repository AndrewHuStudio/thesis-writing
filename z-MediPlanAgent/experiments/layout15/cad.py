"""Preserve native dimension objects in optional layers. Overview opens with sparse annotations."""

from hashlib import sha256

from experiments.layout14.batch import write
from experiments.layout14.cad import audit, export, library, measurements

from .audit import issued
from .survey import BASE


def main():
    out = BASE / "cad"
    out.mkdir(exist_ok=True)
    reports = {}
    for label in (
        "Base-fold",
        "Base-bay",
        "Base-court",
        "Medium-fold",
        "Medium-cross",
        "Medium-linked",
        "Mixed-fold",
        "Campus-fold",
        "Campus-linked",
        "Regional-fold",
    ):
        plan = issued(label)["plan"]
        path = out / (label + ".dxf")
        export(plan, path)
        ez = library()
        doc = ez.readfile(str(path))
        for item in doc.modelspace().query('TEXT[layer=="A-KEY"]'):
            item.dxf.text = item.dxf.text.replace("MEDIPLAN 14", "MEDIPLAN 15")
        for layer in ["A-DIM-ROOM", "S-GRID"]:
            doc.layers.get(layer).off()
        doc.saveas(path)
        result = audit(plan, path, measurements(plan))
        result["sha256"] = sha256(path.read_bytes()).hexdigest()
        reports[label] = result
        print(label, result["dimension_entities"], flush=True)
    write(out / "verified.json", reports)


if __name__ == "__main__":
    main()
