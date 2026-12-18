"""Development rounds on the published 08 commissions. Write only in temporary project batches."""

from concurrent.futures import ProcessPoolExecutor
import sys
import pymupdf as pdf
from experiments.layout07bf.run import get, experiment
from experiments.layout08.atlas import draw, data
from . import BASE, TMP


def old(k):
    return BASE / ("validation" if k.startswith("X0") else "final") / k / "08"


def draft(task):
    name, k = task
    folder = TMP / name / k / "08"
    c = get(old(k) / "input.json")
    c["project"]["joint_program"]["generator"] = "layout09"
    if not (folder / "result.json").exists():
        experiment(folder, c, all_candidates=False)
    opt = get(folder / "options.json")
    if not opt["comparison"]:
        print(
            "failed",
            k,
            opt["journal"]["tested"],
            opt["journal"]["rejected"],
            str([(t["status"], t.get("issues", t.get("error"))) for t in opt["journal"]["attempts"]])[
                :590
            ],
            flush=True,
        )
        return
    bundle = data(TMP / name, k)
    doc = pdf.open()
    draw(
        doc,
        bundle,
        k + "   /  " + name,
        "建筑整体性与多层级空间协同生成",
        "开发阶段首案，室内空间按科室和通行权限着色。",
    )
    doc[0].get_pixmap(matrix=pdf.Matrix(0.80, 0.80)).save(folder.parent / "preview.png")
    v = opt["comparison"][0]
    note = opt["alternatives"][v["candidate"] - 1]["design"]
    print(
        name,
        k,
        len(opt["comparison"]),
        note["north"],
        note["south"],
        note["turn_in"],
        note["outline"],
        v["longest_m"],
        v["traffic_share"],
        v["external_clinics"],
        bundle[-1]["row4"],
        flush=True,
    )


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(draft, [(sys.argv[1], k) for k in sys.argv[2:]]))
