"""Band-based control experiment."""
from dataclasses import replace
from core.tools import SHORT_TEXT, ToolError, object_schema
from layout_engine.ranges import sections
from layout_engine.site import anchors
from layout_engine.packing import Conflict
from .group_brief import BASE, BRIEF, PROJECT, POS, ORGANIZE, current, make, seq
from .group_design import GENERATE, SELECT, number
from .campus import gate_services, advice
from .clinical import interfaces
from .clinical_program import program_tool
from .unit_study import restored
from .campus_study import run_study


def draft(a, read):
    from layout_engine.weave import detail
    return run_study(a, read, detail, "weave")


def band_context(obs, data):
    p = data[PROJECT][1]
    obs["sizing"] = sizing_advice(p)
    obs["band_check"] = (
        "每带要计入大厅和各跨接点，主厅另占约%d平方米。参考带数%d，尽量使每带含公共节点后的总量靠近%d平方米。相邻跨接轴位取整会落在整个科室的两侧，过度错位会导致长折返。"
        % (p["brief"]["lobby"], obs["sizing"]["balance_count"], obs["sizing"]["typical_net_per_range"])
    )
    if "organization" in obs:
        obs["net_per_band"] = [
            sum(obs["services_m2"][s][1] for g in r["parts"] if isinstance(g, list) for s in g)
            + (p["brief"]["lobby"] if "@main" in r["parts"] else 0)
            for r in obs["organization"]["sections"]
        ]
    left = obs["sizing"]["facing_in_left"]
    compass = "西南东北"
    obs["gate_side"] = {
        key: ["左端", "前缘", "右端", "后缘"][(compass.index(v[2]) - compass.index(left)) % 4]
        for key, v in obs["arrival"].items()
    }
    obs["frontage_note"] = (
        "左端靠该带 units 开头，右端靠该带末尾。后缘可用后排单侧布房。请让到达目标留有对应朝向。"
    )
    obs["usable_rows"] = (
        "先核算进深与单翼长度，每个伸出翼需额外进深约该翼净面积÷(2×depth)×1.15米。若不足，取消伸出翼，将科室并回主体各带。"
    )
    return obs


def sizing_advice(p):
    a = advice(p)
    a["balance_count"] = a.pop("approx_banks_per_side")
    del a["target_net_per_bank"]
    a["reserve_for_courts"] = round(a["span"][1] * 0.9 - a["balance_count"] * (2 * a["depth"] + 2.8))
    a["total_double_length"] = round(p["brief"]["room_net"] * 1.13 / (2 * (a["depth"] - 0.2)))
    a["typical_net_per_range"] = round(p["brief"]["room_net"] / a["balance_count"])
    a["max_recommended_net"] = round(a["span"][0] * 0.83 * (a["depth"] - 0.2) * 2 / 1.14)
    return a


def arrange(a, read):
    b = current(read, BRIEF, a["brief_revision"])
    p = b["problem"]
    sources = b["sources"] | {BRIEF: a["brief_revision"]}
    if a.get("restore"):
        intent = restored(read, a["restore"], b, a["brief_revision"])
        return make(sources, intent=intent, decision=a["decision"], restored=a["restore"])
    try:
        sizing = sizing_advice(p)
        ranges, joins, rays = sections(p, a, sizing)
        w, h = sizing["span"]
        length = sum(
            r["area"]
            for r in p["rooms"].values()
            if any(r["service"] in g for row in ranges for g in row["parts"] if isinstance(g, list))
        )
        capacity = sum((2 if t["load"] == "both" else 1) * w for t in ranges)
        if length * 1.05 > capacity * min(8.4, sizing["depth"] + 1.5):
            raise Conflict("总面宽不足，请增带或改单侧为双侧。参考带数", sizing["balance_count"])
        wing_span = sum(
            max(
                [0]
                + [
                    sum(r["area"] for r in p["rooms"].values() if r["service"] in ray["units"]) * 1.08 / 16
                    for ray in rays
                    if ray["edge"] == edge
                ]
            )
            for edge in ("front", "back")
        )
        required = (
            sum(1 if t["load"] == "both" else 0.6 for t in ranges) * (sizing["depth"] * 1.65 + 2.4)
            + sum(max(0.7 * t["gap"], 5.3) for t in joins if t["gap"])
            + wing_span
        )
        if required > h:
            raise Conflict(
                "纵向超限，估计总深/其中翼长/场地深",
                round(required),
                round(wing_span),
                h,
                "请缩短或取消外伸翼、减少庭距或带数。无翼参考带数与总留空",
                sizing["balance_count"],
                sizing["reserve_for_courts"],
            )
    except Conflict as e:
        raise ToolError("network", str(e)) from e
    o = dict(
        sections=ranges,
        joins=joins,
        rays=rays,
        concept={k: a[k] for k in ("bands", "wings", "lobby")},
        to=a["to"],
        groups=[],
        direct=[],
        **{k: k for k in anchors(p)},
    )
    if "clinical" in b:
        lobby_doors = a.get("lobby_doors", [])
        if lobby_doors:
            parts = ranges[0]["parts"]
            index = parts.index("@main")
            services = {
                s for i, g in enumerate(parts) if abs(i - index) == 1 and isinstance(g, list) for s in g
            }
            if len(set(lobby_doors)) != len(lobby_doors) or any(
                p["rooms"].get(k, {}).get("service") not in services or k in a["windows"]
                for k in lobby_doors
            ):
                raise ToolError("lobby", "第二道厅门须属于主厅相邻段的非窗口房间，请重审首带与厅的位置")
        for req in b["clinical"].get("requirements", []):
            if req["level"] == "must" and req["mode"] in {"work", "supply", "disposal", "patient"}:
                if not any(
                    e["mode"] == req["mode"] and {e["a"], e["b"]} == {req["a"], req["b"]}
                    for e in a["links"]
                ):
                    raise ToolError("requirement", f"保留必须联系 {req}")
        spec = b["clinical"] | dict(align=a["align"], centre=a["centre_waiting"], lobby_doors=lobby_doors)
        o.update(interfaces(p, spec, a["links"], a["windows"]))
        from layout_engine.packing import chains

        for row in ranges:
            if row["load"] != "both":
                continue
            for g in row["parts"]:
                if not isinstance(g, list):
                    continue
                keys = [k for k, r in p["rooms"].items() if r["service"] in g]
                if len(chains(keys, o["care"]["chains"])) < 2:
                    raise ToolError(
                        "faces",
                        f"{g} 只有一个不可拆分房组，无法分布在两侧。请重审非必要共墙、减少切分节点或改为单侧。",
                    )
        choices = {frozenset((e["a"], e["b"])): e["mode"] for e in a["links"]}
        # A necessary bound on the two fronts. Even the deepest supported face cannot
        # contain the chain if the opposite rooms cannot reach its minimum width.
        from layout_engine.packing import widths

        for row in ranges:
            if row["load"] != "both":
                continue
            for g in row["parts"]:
                if not isinstance(g, list):
                    continue
                keys = [k for k, r in p["rooms"].items() if r["service"] in g]
                turns = {e["a"] for e in a["links"] if e["mode"] == "return"}
                if turns.intersection(keys):
                    continue
                for block in chains(keys, o["care"]["chains"]):
                    if len(block) < 2:
                        continue
                    spans = [
                        (k, [w for d in range(36, 117) if (w := widths(p["rooms"][k], d))]) for k in keys
                    ]
                    if any(not values for _, values in spans):
                        raise ToolError("faces", f"{g} 存在无可行面宽的房间，核对面积与最小短边")
                    minimum = sum(min(w[0] for w in values) for k, values in spans if k in block)
                    maximum = sum(max(w[1] for w in values) for k, values in spans if k not in block)
                    if minimum > maximum:
                        raise ToolError(
                            "faces",
                            f"{block} 共墙链最短{minimum/10}m，另一侧最多{maximum/10}m。请与相邻单元共享同一段科廊，或把非必要共墙改为 near。",
                        )
        o["care"]["candidate_matches"] = [
            choices.get(frozenset((e["from_id"], e["to_id"])), "unselected")
            for e in b.get("prediction", {}).get("candidates", [])
        ]
    return make(sources, intent=o, decision=a["decision"])


def design_tools(p):
    program = program_tool(p)
    room = dict(type="string", pattern="^[A-Z]+[0-9]+$")
    link = object_schema(
        a=room,
        b=room,
        mode={"enum": ["work", "supply", "disposal", "patient", "wall", "near", "avoid", "return"]},
    )
    targets = {k: {"enum": v} for k, v in gate_services(p).items() if k != "main"}
    axis = {"type": "integer", "minimum": 0, "maximum": 100}
    unit = {"enum": list(p["services"])}
    band = object_schema(
        units=seq(unit, 1, 30),
        axis=axis,
        load={"enum": ["both", "front", "back"]},
        gap=number(0, 30),
        gardens=seq(object_schema(name=SHORT_TEXT, axis=axis), 0, 3),
        centre={"enum": ["none", "hall", "sky"]},
    )
    ray = object_schema(edge={"enum": ["front", "back"]}, axis=axis, units=seq(unit, 1, 8))
    organize = replace(
        ORGANIZE,
        run=arrange,
        description="每个服务代号出现一次。links 只选关键工作联系，通常3到8对。windows 从 counter_candidates 选服务房间。",
        parameters=object_schema(
            **BASE,
            brief_revision=POS,
            lobby=axis,
            bands=seq(band, 1, 15),
            wings=seq(ray, 0, 8),
            to=object_schema(**targets),
            windows=seq(room, 0, 12),
            links=seq(link, 0, 32),
            lobby_doors=seq(room, 0, 4),
            align={"enum": ["both", "left", "right", "free"]},
            centre_waiting=dict(type="boolean"),
            restore=dict(type="integer", minimum=0),
        ),
    )
    control = object_schema(
        balance={"enum": ["fit", "split", "compact"]},
        depth=number(3.6, 8),
        pitch=number(6, 9),
        street=number(2.8, 6),
        branch=number(2.4, 5),
        hub=number(5, 14),
        spacing=number(0.7, 1.4),
    )
    solve = replace(
        GENERATE,
        run=draft,
        description="按每组尺度联合求解组团相对位置、庭院边界、逐间排布、门柱与接入权限。反馈用于改构思。",
        parameters=object_schema(**BASE, organization_revision=POS, controls=seq(control, 1, 3)),
    )
    return program, organize, solve, SELECT
