"""Rebuild the vector atlas from the compact input block in the study README."""

import argparse
from pathlib import Path
from .drawing import setup, REPORT
from .replay import inputs, verify
from .plates import overview, floor, flow_page, triptych, colored
from .analysis_plates import cover, method, site, graph, pharmacy, experiment, drug_factor

NOTES = [
    dict(
        letter="01",
        title="全科前置",
        intro="公共服务与全科共用入口组团，取药在对侧。预约患者均程最短，分开的后勤组团却让医护走得最远。",
        arrival="挂号、预约、结算、用药咨询和全科候诊先接入同一服务段，再接四间诊室。少一次跨组转移，也把叫号和收费等候集中在门口。",
        consult="全科诊室与检查、治疗同段。全科候诊留在入口侧，分诊与候诊分段。办公、洁物和污物另组，需关注回到诊室的距离。",
        drug="取药和调剂在同一组团，隔着窗口厅分居两侧。空间距离短，但工作人员仍缺一扇直通门。",
    ),
    dict(
        letter="02",
        title="门厅分段",
        intro="到达确认与药窗服务串联，全科另居一翼。医护与洁物后勤均程较短，北侧调剂与南侧药窗距离过大。",
        arrival="问询、挂号、结算与便民服务归入到达确认厅。药窗前厅承担用药咨询与取药，回程人群需经过到达区。选择该组团做局改。",
        consult="候诊、分诊和卫生间在靠街一段。四间诊室、治疗与检查共享内段。全科医护和洁污用房另成一组。",
        drug="用药咨询与取药窗口有直通门。远处的调剂室接入工作廊，药品交接距离是本案最突出的功能问题。",
    ),
    dict(
        letter="03",
        title="候诊与换乘集中",
        intro="同一前厅服务两科。全科与儿科候诊分别成室，共享楼电梯前的交通空间。污物与供给在室内分离，室外接近点仍共用。",
        arrival="挂号、预约、结算、问询、取药与亲子便民空间围绕同一厅布置。患者容易识别服务点，高峰排队可能集中在一段。",
        consult="全科诊室、分诊与辅助用房接入靠街一段，医护工作在内段。两科的候诊房间另接候诊交通厅，需要核查候诊至叫号的折返。",
        drug="药品储存、收发暂存均与调剂直接相通，患者在入口服务厅取药。前后场分开后仍需补全药品交接。",
    ),
]


def render(data, path):
    items = list(data.values())
    cases = [v | note for v, note in zip(items[:3], NOTES, strict=True)]
    c = setup(path)
    cover(c, cases)
    method(c, cases)
    site(c, cases)
    overview(c, cases)
    for v in cases:
        floor(c, v)
    colored(c, cases)
    graph(c, cases)
    triptych(c, cases, "arrival")
    triptych(c, cases, "consult")
    pharmacy(c, cases)
    for roles in [["patient"], ["staff"], ["waste", "logistics"]]:
        flow_page(c, cases, roles)
    from .conclusions import approaches

    approaches(c, cases)
    if len(items) > 3:
        from .conclusions import revision

        revision(c, cases[1], items[3:])
    experiment(c, cases[0])
    drug_factor(c, cases[0])
    if len(items) > 3:
        from .conclusions import compare, results

        compare(c, cases)
        results(c, cases)
    c.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=REPORT.with_name("MediPlan-Phase1.9.pdf"))
    args = parser.parse_args()
    render(verify(inputs()), args.out)
