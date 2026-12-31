"""Closed projections of locally checked evidence. No source content leaves this module.

knowledge_index authenticates the active record before interpretation. Keep the
full transcription hash here too: even a correction in the same PDF invalidates
a reading until it has been reviewed. Effects request checks, never compliance.
"""
from hashlib import sha256
from typing import NamedTuple


_ACCESS = "025cd0e3d9b355581d74028a5ebd13a9ecaa4451ea1ace15475642328c86b576"
_HOSPITAL = "55a48003917d9eaa2a56151b34012408e57d7599f422fd04378a8bede187b52f"
_OUTPATIENT = "c21267a6cae0e7c1a7a6cc41f7e9d845542fd176f8294af5851ffc7bb2e388da"
_ATLAS = "eb1ec073c7bee407b10fb6ec86d30d6873d891f5bade4ce6fe8f8d970e366c58"
_GUIDE = "5c370133108121785cc1525763f890f58ee160780294535f94a495a4cf3f1675"


class _Reading(NamedTuple):
    text_hash: str
    check: str
    effects: tuple[str, ...] = ()
    kind: str = "clause"


# PDF page indices, including every page of a split clause. These are original
# design review prompts, not numerical limits for the geometry solver.
_CHECKS = {
    (_ACCESS, "2.1.1", (5,)): _Reading(
        "8608a1ffd67dc6a627b3899d174947bb5363fe34cc6ed397ae6ea63f55da615e",
        "沿场地、入口和室内逐段查无障碍路线是否中断，单独核实室内外接续。"),
    (_ACCESS, "2.1.2", (5,)): _Reading(
        "d845f1efff8af4ab7c24b843eaac173794568a35c4150cc63fed37a953fb80b7",
        "把座席、标识和突出构件叠到无障碍路线，检查占道及碰撞。"),
    (_ACCESS, "2.2.2", (5,)): _Reading(
        "88c3e64efb68f7fb2451a4ec9d4aeb58a81e5b1d77ed486abe830cef5da5680d",
        "先确认场所的人群密集属性，再沿无障碍通道查最窄处的有效宽度。"),
    (_ACCESS, "2.5.3", (7,)): _Reading(
        "ffac53b5da1518e8e66b63b63736093a7a0963b733df2a1f7596b5e1b15cb1a3",
        "检查无障碍门两侧标高、门槛障碍及高差过渡做法。"),
    (_ACCESS, "2.5.4", (7,)): _Reading(
        "e5c5d827e9bddb7415f5f40cc8f0b667080e0338d4b0278a0cc091f560602233",
        "无障碍手动门须区分新扩建与既有改造。量取门扇开启后剩余净宽，另查操作条件。"),
    (_ACCESS, "2.5.5", (7,)): _Reading(
        "67a8832cc99a09aa67aaa06e9a01d7a13b1e28e9f7f99d4505fd0fbcd020c535",
        "无障碍自动门单独量取开启后的可通行宽度。设有手控装置时再查操作高度。"),
    (_ACCESS, "2.5.7", (7,)): _Reading(
        "8d863de88cf229a4c400606da6566e18849b6363ffb7f3ab3a53a2afacc2b02c",
        "连续布门时，画出前后门扇的摆动范围，扣除后量取门间可停留的净深。"),
    (_ACCESS, "3.1.1", (12,)): _Reading(
        "c03188a20bc289ee6c5a95639eeae8c099df1c8c0d54b6a07a0966b8904756a5",
        "核查通往每处无障碍服务点的路径，检查途中是否遇到不可通过的门或高差。"),
    (_ACCESS, "3.1.2", (12,)): _Reading(
        "935ea83ea4aae3216f74225414d6d4bae9886a7f1ad102d518dcc1b69db296e7",
        "对需要进入内部使用的无障碍设施，连续检查轮椅进门、通行和室内转向条件。"),
    (_ACCESS, "3.2.3", (15,)): _Reading(
        "65ccd7faf663f61dd210ba563d591fa6c675f311f49915232f469f82f2508b60",
        "独立无障碍厕所需核对门的开启方式、洁具布局、内部转向余地和救助设施。"),
    (_ACCESS, "3.6.1", (16, 17)): _Reading(
        "f8cccc43a73e4107bf17dd91f371147c78457a84f17299b7ab4e2d58155446ed",
        "逐处检查公众使用的接待、咨询或收费柜台是否有坐姿可用的低位服务点。",
        ("low_counter",)),
    (_ACCESS, "3.6.3", (17,)): _Reading(
        "63a445032db84fe336ba20875005a15fc9e4ac9b6f3d76e823e39687518e529f",
        "在低位服务点前校核轮椅回转。画出家具及排队范围，确认转向余地未被占用。",
        ("turning_clearance",)),
    (_ACCESS, "3.6.4", (17,)): _Reading(
        "7fba7ed3f5fd12850db534bca15188db1a6f8f22043bef70f9eb02851d37caa6",
        "检查低位台面的完成面高度和台下膝足空间，需结合剖面判断。"),
    (_HOSPITAL, "5.2.2A", (25,)): _Reading(
        "58e902f6ebb1a465c93c196761d729c17a0b5acb96513d6f2b0a2499f85a7aa4",
        "核对公共服务、诊疗、医辅和交通的空间分配，检查入口处能否及时分流。"),
    (_HOSPITAL, "5.2.3", (25, 26)): _Reading(
        "831f8e59bbcef782ae0ee5c09bb60e591595e0ffcca4b3793f69af0184618643",
        "根据服务范围和门诊量判断是否共享候诊。若座席沿走道布置，分单侧和双侧量取净宽。"),
    (_HOSPITAL, "5.2.3A", (26,)): _Reading(
        "c2a3d38a6a46befb55f830309b728bc8fe7e282703737a427c8641811934cc49",
        "按诊疗单元检查业务归属及跨单元穿行，核实可否在本单元内完成就诊。"),
    (_HOSPITAL, "5.2.4", (26,)): _Reading(
        "11e6bc5eebed8d3c08b380ae4cc9547347c38dbf06e00a8b771ef806d1528ca1",
        "普通诊室按单人或双人使用方式分别检查开间净尺寸和使用面积。"),
    (_HOSPITAL, "5.2.5", (26, 27)): _Reading(
        "2d3339c8c52034c75a944d09d0d220826d7b7cb0dddceada733bd9074832998b",
        "仅针对妇产专科。先核对诊疗项目，勿将专科配置套用在普通治疗空间。", kind="specialized"),
    (_OUTPATIENT, "8.1.1", (6,)): _Reading(
        "98c6600d88b12fbce6fd2118ea35355e8b4968eb1cc03f66701582a972d8c5fe",
        "逐间核查诊室的手卫生点位。结合建设性质和操作风险复核洗手、干手设备与使用空间。"),
    (_OUTPATIENT, "10.1", (8,)): _Reading(
        "6335c29ff184846bae9d363eb724b558feef9352c4f085d32373d6efc641be75",
        "核对医废分类收集和封闭转运条件。具体路径、交接点和门位需另据项目要求确定。"),
    (_OUTPATIENT, "10.3", (8,)): _Reading(
        "a3286d7a90575accc5372ff752af92901fbe44857392459b9940e9f1ce548bdc",
        "根据实际诊疗操作和污染风险识别医废产生处，逐间检查收集容器点位。"),
}

_CAUTION = {
    _ACCESS: "无障碍设计参考，版次待核，适用条件须专业复核。",
    _HOSPITAL: "综合医院门诊资料，已定位本地版本，项目适用性须专业复核。",
    _OUTPATIENT: "门急诊院感资料，版次待核，适用条件须专业复核。",
}

# Distinguish known specialty examples without using user-supplied titles or
# keyword matches as a basis for professional decisions.
_EXAMPLES = {
    ((55, 56, 229), "ec663a024c1f9060a62b536b1d9dd9240eb18c43c4b03c5352043821aabd61cc"):
        "图集示例涉及特定康复评估，不能据此规定普通治疗空间的面积或设备。",
    ((205, 206, 232), "a40690bd68a00c7a27159cc175743b207347e2f93a0851966030b0955737c660"):
        "图集示例含照护洗浴活动，不能套用为普通无障碍如厕空间的定额。",
}


def _result(kind, interpretation, effects=()):
    return dict(kind=kind, interpretation=interpretation, effects=list(effects))


def _verified_reading(row, version, pages, digest):
    if (row.get("clause_status") != "transcribed" or row.get("visual_unverified") is not False
            or type(row.get("title")) is not str):
        return None
    reading = _CHECKS.get((version, row["title"], pages))
    if not reading or reading.text_hash != digest:
        return None
    pinned = version == _HOSPITAL
    expected = ("GB 51039-2014（2024年版）", "pinned_local_edition") if pinned else (
        "版次待核", "source_identity_only")
    if (row.get("edition"), row.get("edition_status")) != expected or row.get("normative") is not pinned:
        return None
    return _result(reading.kind, _CAUTION[version] + reading.check, reading.effects)


def interpret(row: dict) -> dict:
    """Only reviewed, source-bound body facts may suggest a concrete design check."""
    unknown = _result("unknown", "未能确认资料类型或来源，暂不采用。")
    if type(row) is not dict or type(row.get("kind")) is not str:
        return unknown
    kind, scope = row["kind"], row.get("scope")
    if kind == "clause" and row.get("clause_status") == "deleted":
        return _result("withdrawn", "此条已删除，须另查当前适用依据。")
    if kind == "drawing":
        return _result("illustration", "图例仅供比较，图像观察须回查原图、比例和使用场景。")
    if kind == "table":
        return _result("table", "表格须核对原页表头、单位、附注和适用对象，暂不采用数值。")
    if kind == "page_context" or scope in ("context", "commentary", "appendix"):
        return _result("context", "背景、说明或附录仅供定位，不能单独推导设计要求。")
    version, text, pages = row.get("version"), row.get("text"), row.get("pages")
    if (type(version) is not str or type(text) is not str or type(pages) is not list
            or not pages or any(type(p) is not int or p <= 0 for p in pages)):
        return unknown
    if kind == "section" and version == _GUIDE and scope == "reference":
        return _result("guide", "指南仅作设计参考，须对照项目规模、服务对象与场景后再评议。")
    try:
        digest = sha256(text.encode("utf-8")).hexdigest()
    except UnicodeEncodeError:
        return unknown
    if kind == "room" and version == _ATLAS and scope == "catalog":
        example = _EXAMPLES.get((tuple(pages), digest))
        if example:
            return _result("specialized", example)
        return _result("atlas", "图集案例需比较实际用途、设备和操作条件，不直接沿用图示尺寸。")
    if kind == "clause" and scope == "body":
        return _verified_reading(row, version, tuple(pages), digest) or _result(
            "unreviewed_clause", "正文尚无匹配的已核释义。须在本地复核版次、全文与适用对象，暂不作设计依据。")
    return unknown
