"""Opt-in tools for the existing Topology and Layout roles. No model service or store of their own."""

from copy import deepcopy
from dataclasses import replace
from core.tools import object_schema, ToolError, REVISION
from layout_engine.concept_solver import solve
from layout_engine.floor_concept import compile_mass
from layout_engine.study import summary
from layout_engine.validation import fingerprint, measure
from .cluster import check_prediction
from .floor_input import checked_graph
from .group_brief import BASE, NAME, POS, BRIEF, FLOOR, ORG, STUDY, current, make, seq
from .group_design import GENERATE, number
from .traffic_claims import commitments
from .traffic_design import organize, topology_tools

SPACE = object_schema(
    node=NAME,
    rank=REVISION,
    aspect=number(1, 20),
    clear_span=dict(type="boolean"),
    direction={"enum": ["free", "x", "y"]},
    length=number(0, 150),
)
CATCHMENT = object_schema(gate=NAME, groups=seq(NAME, 1, 50))
COURT = object_schema(fronts=seq(NAME, 4, 30), minimum=number(7.6, 30), maximum=number(7.6, 40))
OPTION = object_schema(
    waiting=NAME,
    rooms=seq(NAME, 1, 30),
    via=NAME,
    name=NAME,
    minimum=number(8, 160),
    maximum=number(8, 250),
    short=number(2.4, 10),
)
PROGRAMME = object_schema(
    public=seq(SPACE, 1, 30),
    catchments=seq(CATCHMENT, 1, 10),
    near=seq(seq(NAME, 2, 2), 0, 40),
    outline={"enum": ["compact", "axial", "perimeter"]},
    axis={"enum": ["x", "y"]},
    pitch=number(6, 9),
    court=seq(COURT, 0, 1),
    flexible=seq(OPTION, 0, 30),
)


def prepare(intent, request):
    """Defer explicit direct/via alternatives only. Never weaken a clinical or accepted prediction edge."""
    g, sizes = deepcopy(intent["graph"]), deepcopy(intent["sizes"])
    protected = {k for item in intent["review"] for k in item["relations"]}
    spaces = request["public"]
    c = dict(
        version="building/1",
        pitch=request["pitch"],
        outline=request["outline"],
        axis="xy".index(request["axis"]),
        near=request["near"],
        alternatives=[],
        hierarchy={x["node"]: x["rank"] for x in spaces},
        orientation={},
        min_length={},
        clear_span=[],
        catchments={v["gate"]: v["groups"] for v in request["catchments"]},
    )
    if len(c["catchments"]) != len(request["catchments"]) or len(c["hierarchy"]) != len(spaces):
        raise ToolError("concept", "重复入口或公共节点")
    for x in spaces:
        k = x["node"]
        if k not in g["nodes"] or g["nodes"][k]["group"] != "public":
            raise ToolError("concept", "未知公共节点 " + k)
        sizes[k]["aspect"] = min(x["aspect"], sizes[k].get("aspect", 20))
        if x["clear_span"]:
            c["clear_span"].append(k)
        if x["direction"] != "free":
            c["orientation"][k] = "xy".index(x["direction"])
            c["min_length"][k] = x["length"]
        elif x["length"]:
            raise ToolError("concept", "自由方向的 length 填 0")
    if request["court"]:
        spec = request["court"][0]
        c["court"] = dict(min=spec["minimum"], max=spec["maximum"], fronts=spec["fronts"])
    used = set()
    for item in request["flexible"]:
        a, via = item["waiting"], item["via"]
        u = g["nodes"].get(a, {}).get("group")
        targets = set(item["rooms"])
        if (
            not u
            or u in used
            or u in ("public", "back")
            or not g["nodes"][a].get("transit")
            or via in sizes
            or via.startswith("@")
            or len(targets) != len(item["rooms"])
            or item["maximum"] < max(item["minimum"] + 1, item["short"] ** 2)
        ):
            raise ToolError("alternative", "每个单元一项，须为已授权中转空间、新诊廊与有效尺寸")
        used.add(u)
        direct = []
        for room in item["rooms"]:
            pairs = [
                e
                for e in g["relations"]
                if {a, room} == {e["a"], e["b"]}
                and e["type"] == "door"
                and e["level"] == "must"
                and set(e["roles"]) == {"patient", "staff"}
            ]
            if (
                len(pairs) != 1
                or g["nodes"][room]["group"] != u
                or pairs[0]["id"] in protected
                or pairs[0].get("requirements")
                or pairs[0]["source"] != "topology"
            ):
                raise ToolError("alternative", f"{a}→{room} 只能选未承诺的科内患者直门")
            direct.extend(pairs)
        g["relations"] = [e for e in g["relations"] if e not in direct]
        corridor = dict(
            group=u,
            name=item["name"],
            kind="traffic",
            transit=True,
            size=dict(area=item["minimum"], cap=item["maximum"], short=item["short"], aspect=8),
        )
        links = [
            dict(
                id=f"via/{via}/{k}",
                a=via,
                b=k,
                level="must",
                type="door",
                roles=["patient", "staff"],
                source="topology",
                basis="已声明的科内经廊选择",
            )
            for k in [a, *item["rooms"]]
        ]
        c["alternatives"].append(
            dict(
                unit=u,
                options=[
                    dict(id="direct", aspect=1.12, nodes={}, links=direct),
                    dict(id="gallery", aspect=1.54, nodes={via: corridor}, links=links),
                ],
            )
        )
    try:
        compile_mass(g, sizes, c)
    except (ValueError, KeyError) as exc:
        raise ToolError("concept", str(exc)) from exc
    return dict(graph=g, sizes=sizes, concept=c, internal=intent["internal"])


def publish(a, read):
    org = organize(a, read)
    intent = org["intent"]
    data = prepare(intent, a["concept"])
    # Keep the submitted graph with all declarations. Resolve only the explicitly flexible doors in Layout.
    intent["building"] = a["concept"]
    intent["binding"] = fingerprint(data)
    return org


def study(a, read, *, revision_feedback=False):
    n, last = read([STUDY])[STUDY]
    if n and not revision_feedback:
        raise ToolError("budget", "局部研究限一次求解，按实际结果交还")
    org = current(read, ORG, a["organization_revision"])
    if n and (n >= 2 or any(not row["errors"] for row in last["trials"])
              or last["sources"][ORG] == a["organization_revision"]
              or last["intent"]["binding"] == org["intent"]["binding"]):
        raise ToolError("budget", "只能在首次失败后，以确有变化的另版组织反馈试排一次")
    b = current(read, BRIEF)
    intent = org["intent"]
    if "building" not in intent or intent["project"] != fingerprint(b["problem"]):
        raise ToolError("version", "需要同版概念与任务书")
    data = prepare(intent, intent["building"])
    if fingerprint(data) != intent["binding"]:
        raise ToolError("binding", "请重新发布概念")
    data["brief"] = b
    c = data["concept"]
    control = dict(
        seed=a["seed"],
        local=a["local"],
        rounds=a["rounds"],
        phases=2 if c["alternatives"] else 1,
        keep=2,
        stretch=a["stretch"],
        clearance=a["clearance"],
        pitch=c["pitch"],
        macro=6,
    )
    control["global"] = a["global"]
    result = solve(data, control, checked_graph)
    feedback = [
        dict(
            phase=e["phase"],
            turn=e["turn"],
            choices=e["selected"],
            errors=e["errors"],
            units=[x["spaces"] for x in e.get("initial", {}).get("gaps", [])][:3],
        )
        for e in result["events"]
    ]
    report = dict(errors=result["errors"], control=control, steps=feedback, coarse=result["coarse"]["status"])
    trial = dict(errors=result["errors"], control=control, seconds=result["seconds"])
    if not result["errors"]:
        best = result["candidates"][0]  # Report a witness, never select a floor in this experiment.
        keep = best["intent"]
        g = keep["graph"]
        check_prediction(g, b, intent["review"])
        intent = (
            intent
            | keep
            | dict(
                concept=c,
                resolved=best["selected"],
                claims=[
                    dict(id=e["id"], a=e["a"], b=e["b"], type=e["type"])
                    for e in g["relations"]
                    if e["source"] == "topology" and e["level"] == "must"
                ],
            )
        )
        check = measure(b["problem"], intent, best["plan"])
        if check["errors"]:
            raise ToolError("recheck", str(check["errors"][:5]))
        trial.update(plan=best["plan"], check=check, metrics=summary(check), claims=commitments(intent, check))
        report.update(
            actual=check["public"], chosen=best["selected"], geometry=summary(check), posts=check["posts"]
        )
    return make(
        org["sources"] | {ORG: a["organization_revision"]},
        intent=intent,
        decision=a["decision"],
        trials=[trial],
        report=[report],
        base=read([FLOOR])[FLOOR][0],
        edit=0,
        search=dict(coarse=result["coarse"], events=result["events"]),
    )


def tools(store):
    consult, edit, issue = topology_tools(store)
    params = object_schema(**issue.parameters["properties"], concept=PROGRAMME)
    layout = object_schema(
        **BASE,
        organization_revision=POS,
        seed=REVISION,
        stretch=number(0.75, 1.4),
        local=number(0.2, 4),
        rounds=dict(type="integer", minimum=1, maximum=8),
        clearance=number(0, 8),
        **{"global": number(1, 20)},
    )
    return (
        consult,
        edit,
        replace(
            issue,
            parameters=params,
            run=publish,
            description=(
                "在当前版本发布构思。public 列全部公共节点、主次 rank 从0起、长短比上限、短向受柱跨控制与否，"
                "方向 free 时 length=0，x/y 填轴线最短长度米。catchments 逐入口列服务组号。near 是组号对偏好。"
                "court 无则 []，有则列至少四个围院公共节点及净空范围。flexible 可显式授权某组原患者直门改经新诊廊，"
                "给出候诊房号、目标房号、新廊 ID 名称和尺寸，已承诺或已采纳的直门不可更改。"
            ),
        ),
        replace(
            GENERATE,
            parameters=layout,
            run=study,
            description=(
                "按构思整楼粗排后协调科内接入，检查返回的实际层级、候选与局部失败。"
                "局部/全局确定性预算 local/global，轮数 rounds，尺度 stretch，粗排留缝 clearance，随机种子 seed。"
            ),
        ),
    )
