"""Re-read the actual agent artifacts and draw the selection alongside its counterproposal."""

import argparse
from pathlib import Path

from core.model import decode
from experiments.layout10.audit_site import check
from experiments.layout10.live import write
from experiments.layout10.live_validation import validate
from tools.layout11.agents_design import measured
from tools.layout11.structure import profile

from .live import OUT


def inspect(case, artifacts):
    """Separate commissioning checks, search attempts and realized structural differences."""
    client, delivered = validate(case, artifacts)
    intents = artifacts["organization"][1]["intents"]
    study = artifacts["study"][1]
    chosen = artifacts["selection"][1]["candidate"]
    options = []
    for number, (plan, row) in enumerate(zip(study["plans"], study["comparison"], strict=True), 1):
        intent = intents[row["choice"] - 1]
        result = check(case, plan)
        metrics = plan["metrics"]
        observed = profile(plan)
        options.append(
            {
                "candidate": number,
                "choice": row["choice"],
                "audit": result,
                "matches": (
                    number == row["candidate"]
                    and plan["params"]["intent"] == intent
                    and row["measured"] == measured(plan, intent)
                    and row["structure"] == metrics["structure"][:12]
                    and all(
                        metrics[key] == observed[key] for key in ("structure", "same_wait", "direct_wait")
                    )
                ),
                "structure": metrics["structure"],
                "measured": row["measured"],
                "metrics": {
                    k: metrics[k]
                    for k in (
                        "patient_m",
                        "patient_max_m",
                        "staff_m",
                        "cycles",
                        "same_wait",
                        "direct_wait",
                        "traffic_share",
                        "clinics",
                        "area_error",
                        "rooms",
                        "collisions",
                    )
                },
            }
        )
    trials = study["method"]["trials"]
    compared = {t["choice"] for t in trials} == {1, 2}
    selected = options[chosen - 1]
    others = [o for o in options if o["choice"] != selected["choice"]]
    alternate = others[0]["candidate"] if others else None
    return {
        "client": client,
        "digest": delivered["digest"],
        "trials": trials,
        "seed": study["method"]["seed"],
        "chosen": chosen,
        "alternate": alternate,
        "two_intents_attempted": compared,
        "structures": len({o["structure"] for o in options}),
        "pair_differs": bool(others and others[0]["structure"] != selected["structure"]),
        "options": options,
        "intents": intents,
    }


def plate(folder, artifacts, result):
    import pymupdf as pdf

    from experiments.layout10.draw import GREY, INK, PALE, SEA, Canvas, bars, plan_view

    style = {"central": "中央集中", "entry": "靠近入口", "distributed": "分散组织"}
    cardinal = {"north": "北", "south": "南", "west": "西", "east": "东", "center": "中"}
    names = {"growth": "组团生长", "slicing": "递归分区"}
    with pdf.open() as doc:
        g = Canvas(doc)
        g.rect(0, 0, 1720, 8, SEA)
        g.text(48, 50, "MEDIPLAN     /     LAYOUT 11     /     V2", 17, SEA, True)
        g.text(48, 105, "同一委托下的两种空间构思", 39, INK, True)
        g.text(1672, 95, "真实模型协作     /     合成场地", 22, GREY, True, 1)
        g.line((48, 134), (1672, 134), PALE, 1.4)
        g.line((860, 165), (860, 1028), PALE, 1.4)
        for col, number in enumerate([result["chosen"], result["alternate"]]):
            x = 48 + col * 844
            if not number:
                g.text(x, 182, "另一构思未留存可比较平面", 25, GREY, True)
                continue
            row = result["options"][number - 1]
            intent = result["intents"][row["choice"] - 1]
            plan = artifacts["study"][1]["plans"][number - 1]
            feedback = row["measured"]
            label = "模型选案" if col == 0 else "另一构思的首个候选"
            g.text(x, 182, f"{label}    /    候选 {number:02d}", 24, SEA, True)
            g.text(x + 780, 182, names[feedback["method"]], 23, INK, True, 1)
            g.text(
                x,
                218,
                (
                    f"构思 {row['choice']}    ·    公共空间{style[intent['public']]}    ·    "
                    f"{intent['focus']}目标方位为{cardinal[intent['side']]}部"
                ),
                18,
                GREY,
            )
            view = plan_view(g, plan, (x, 240, x + 780, 820))
            g.text(x, 848, "北向右" if view.turn else "北向上", 15, GREY)
            bars(g, view, x + 102, 848)
            g.line((x, 871), (x + 780, 871), PALE, 1.5)
            m = row["metrics"]
            g.text(x, 920, f"患者往返中位  {m['patient_m']:.1f} m", 24, INK, True)
            g.text(x + 780, 920, f"最远  {m['patient_max_m']:.1f} m", 24, INK, True, 1)
            g.text(
                x,
                962,
                (
                    f"直达候诊厅的诊室  {m['direct_wait']} / {m['clinics']}    ·    "
                    f"交通占比  {m['traffic_share']:.1%}    ·    环路  {m['cycles']}"
                ),
                18,
                GREY,
            )
            a, b = feedback["relative_xy"]
            g.text(
                x,
                1002,
                (
                    f"{intent['focus']}质心相对位置  ({a:.2f}, {b:.2f})    ·    "
                    f"结构摘要  {row['structure'][:12]}"
                ),
                18,
                GREY,
            )
        g.line((48, 1040), (1672, 1040), PALE, 1.5)
        g.text(
            48, 1087, "各图独立缩放。质心以正北朝上的建筑包围盒左下角为原点，宽和高各计为 1。", 16, GREY
        )
        g.text(1672, 1087, "研究图    /    不作施工依据", 16, SEA, True, 1)
        g.finish()
        for scale, name in ((2, "comparison.png"), (0.85, "preview.png")):
            g.page.get_pixmap(matrix=pdf.Matrix(scale, scale)).save(folder / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    args = parser.parse_args()
    folder = OUT / args.batch
    if Path(args.batch).name != args.batch or folder.resolve().parent != OUT.resolve():
        parser.error("Select a live commission archive.")
    case = decode((folder / "input.json").read_text("utf8"))
    artifacts = decode((folder / "artifacts.json").read_text("utf8"))
    result = inspect(case, artifacts)
    write(folder / "comparison.json", result)
    plate(folder, artifacts, result)
    print({k: result[k] for k in ("chosen", "alternate", "structures", "pair_differs")})
    if not result["two_intents_attempted"]:
        raise SystemExit("The client requested two searches. Review method.trials.")
    if not result["client"]["ok"] or not all(
        o["matches"] and o["audit"]["ok"] for o in result["options"]
    ):
        raise SystemExit("Candidate integrity or geometry failed. Inspect comparison.json.")


if __name__ == "__main__":
    main()
