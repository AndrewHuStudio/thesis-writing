"""Render only publicly verifiable drawings. No model or database calls."""

import argparse
from .atlas import outside
from .analysis import all_cases, compare
from .atlas import DEST, inputs, cover, overview, graph_page, crops, flows
from .compare import pharmacy, chart, audits
from experiments.phase19.drawing import setup
from experiments.phase19.plates import floor


def render(vs, records, path):
    c = setup(path)
    c.phase = "2.0"
    c.setTitle("MediPlan 2.0 | 门诊首层的通道与门")
    c.setAuthor("MediPlan V2  /  Phase 2.0")
    old_names = ["全科前置", "门厅分段", "候诊与换乘集中"]
    for i, v in enumerate(vs[:3]):
        v["cost"] = dict(
            requests=[59, 44, 46][i],
            total_tokens=[418669, 298401, 293580][i],
            seconds=[242.39, 166.34, 213.90][i],
        )
        v["title"] = old_names[i]
    for i, v in enumerate(vs[3:]):
        v.update(records["notes"][i])
        v["letter"] = f"{i + 1:02}"
        v["cost"] = next(r for r in records["runs"] if r["label"] == v["label"])
    for v in vs:
        v["m"] = compare(v)
    new = vs[3:]
    cover(c, new)
    overview(c, new)
    graph_page(c, vs)
    for v in new:
        floor(c, v)
    for k in ("arrival", "consult"):
        crops(c, new, k)
    flows(c, new, ["patient", "main_counter"], "预约患者和现场挂号")
    flows(c, new, ["staff"], "医护从哪里进入诊区")
    flows(c, new, ["logistics", "waste"], "洁物供给与污物外运")
    outside(c, new)
    pharmacy(c, new)
    chart(c, vs)
    chart(c, vs, True)
    audits(c, new)
    c.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=type(DEST), default=DEST / "MediPlan-Phase2.0.pdf")
    data = inputs()
    render(all_cases(data["designs"]), data, parser.parse_args().out)
