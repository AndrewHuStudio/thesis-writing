"""Check the selected plan's change authority and the support rooms that move."""

from tools.layout12.local import revise

from .bench import OUT, dump, read
from .draw import render


def run():
    src = OUT / "runs/open/Base"
    case, parent = read(src / "input.json"), read(src / "r01.json")
    dest = OUT / "local"
    dest.mkdir(exist_ok=False)
    spec = next(r for r in case["schedule"] if r["kind"] == "storage")
    dump(dest / "parent.json", parent)
    receipt = {"authority": spec, "parent": parent["digest"]}
    try:
        revise(case, parent, spec["key"], 500)
    except ValueError as exc:
        receipt["rejected"] = str(exc)
    else:
        raise RuntimeError("Unpermitted change")
    kid = revise(case, parent, spec["key"], spec["area"] + 1)
    dump(dest / "revision.json", kid)
    if kid["plan"]:
        child = kid["plan"]
        render(child, dest / "revised.png", code="Base +1", width=1500)
        differences = [
            a["id"] for a, b in zip(parent["rooms"], child["rooms"], strict=True) if a["box"] != b["box"]
        ]
        if child["parent"] != parent["digest"] or differences != ["brief:" + spec["key"] + ":1"]:
            raise RuntimeError("Neighbour modified or missing lineage")
        receipt.update(changed=differences, child=child["digest"], metrics=child["metrics"]["patient_m"])
    else:
        receipt["failures"] = kid["attempts"]
    dump(dest / "check.json", receipt)
    print(receipt)


if __name__ == "__main__":
    run()
