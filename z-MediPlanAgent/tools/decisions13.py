"""Design decisions for brief09. No inference of spatial intent from a typology label."""

from copy import deepcopy
from jsonschema import Draft202012Validator

from core.tools import ToolError, SHORT_TEXT, object_schema
from .demand13 import verified
from .group_brief import BRIEF, STUDY, ORG, POS, NAME, current, seq
from .organization11 import STRUCTURE, routes
from .traffic_design import candidates


def fields(original, concept, review):
    """Expose only choices. Extra form controls retain the full Layout vocabulary."""
    s = STRUCTURE["properties"]
    passage = s["returns"]["items"]["properties"]
    loop = object_schema(**passage, between=seq(NAME, 2, 2))
    geometry = object_schema(**{k: v for k, v in s.items() if k not in ("routes", "returns", "scoring")}) | {
        "required": []
    }
    geometry["description"] = (
        "只填写确定的形体约束。order 要求前段整段位于后段之前，同轴投影不可重叠。"
        "wings 相对于指定节点限制整层所有单元的双侧延伸，depth 仅限制服务组。"
        "exterior 保护整条边，不允许穿过或遮挡。未限定则省略。"
    )
    schema = object_schema(
        **concept["properties"],
        network={"enum": ["parent_links", "explicit"]},
        links=s["routes"],
        loops=seq(loop, 0, 8),
        geometry=geometry,
    )
    schema["required"] = ["public", "back", "pitch", "outline", "waiting", "network"]
    base = {k: v for k, v in original["properties"].items() if k != "respond_to"}
    result = object_schema(**(base | dict(concept=schema, review=seq(review, 1, 8))))
    result["properties"]["feedback"] = object_schema(study=POS, receipt=SHORT_TEXT)
    return result


def check_public(concept, services):
    """Report independent failures together. Never insert a path or discard an invalid edge."""
    issues = []
    affected = set()
    try:
        routes(concept)
    except ToolError as exc:
        issues.append(str(exc))
        affected.update(exc.affected_entities)
    public = {x["id"] for x in concept["public"]}
    config = concept["structure"]
    nodes = public | {x["id"] for x in config["returns"]}
    assigned = {}
    for row in concept["public"]:
        for group in row["services"]:
            if group not in services or group in assigned:
                issues.append(f"{row['id']} 引用未定义或重复分区 {group}，可选 {sorted(services)}")
                affected.update((row["id"], group))
            assigned[group] = row["id"]
    for key, attr in (
        ("bands", "trunk"),
        ("exterior", "node"),
        ("axes", "node"),
        ("depth", "node"),
        ("wings", "node"),
    ):
        for item in config[key]:
            if item[attr] not in nodes:
                issues.append(f"{key}.{attr}={item[attr]} 仅允许公共节点，后台保留在 back")
                affected.add(item[attr])
    for band in config["bands"]:
        for group in band["services"]:
            if group not in services:
                issues.append(f"bands {band['trunk']} 未知分区 {group}")
                affected.add(group)
    if issues:
        raise ToolError(
            "public_design",
            "。".join(issues),
            affected_entities=sorted(affected),
            retry_unchanged=False,
            precondition="public_design",
        )


def network(raw, services):
    data = deepcopy(raw)
    mode = data.pop("network")
    geo = data.pop("geometry", {})
    public = {r["id"] for r in data["public"]}
    links = data.pop("links", [])
    if mode == "parent_links":
        # Only a designer's express election of these public links allows the derivation.
        for item in data["public"]:
            k, parent = item["id"], item["parent"]
            if parent == "main" and (k == "main" or "main" not in public):
                continue
            links.append([parent, k])
    elif mode != "explicit":
        raise ToolError("network", "请选择公共父子接通或独立连线")
    loops = data.pop("loops", [])
    implied = set()
    for loop in loops:
        name = loop["id"]
        a, b = loop.pop("between")
        if a == b or name in (a, b):
            raise ToolError("route", f"{name} 回路两端须不同且不能自接", affected_entities=[name, a, b])
        for end in (a, b):
            if (end, name) not in implied:
                links.append([name, end])
                implied.add((name, end))
    config = dict(
        routes=links,
        returns=loops,
        axes=[],
        order=[],
        depth=[],
        wings=[],
        bands=[],
        court=[],
        exterior=[],
        batch=2,
        limit=6,
        scoring=True,
    )
    config.update(geo)
    invalid = next(Draft202012Validator(STRUCTURE).iter_errors(config), None)
    if invalid:
        raise ToolError("structure", f"展开后 {invalid.json_path} 不符合 {invalid.validator} 限制")
    data.setdefault("near", [])
    data["structure"] = config
    check_public(data, services)
    return data


def acknowledgment(a, read):
    n, _ = read([STUDY])[STUDY]
    if not n:
        if "feedback" in a:
            raise ToolError("feedback_source", "尚未试排。删除 feedback，工具退回不产生 Layout 回执。")
        return dict(study=0, organization=0, receipt="none")
    ack = a.get("feedback")
    if not ack or ack["study"] != n:
        raise ToolError("feedback_source", f"须核对当前 Layout r{n} 的版本与回执")
    current(read, STUDY, n)
    return dict(study=n, organization=a["expected_revision"], receipt=ack["receipt"])


def proposal(a, read):
    b = verified(current(read, BRIEF, a["brief_revision"]))
    if read([ORG])[ORG][0] != a["expected_revision"]:
        raise ToolError("revision_mismatch", "组织版本已变化，请重新读取")
    ack = acknowledgment(a, read)
    concept = network(a["concept"], set(b["problem"]["services"]))
    pool = candidates(b)
    notes = []
    for item in a["review"]:
        label = item["id"]
        if label not in pool:
            raise ToolError("endpoints", f"{label} 不在本版候选", affected_entities=[label])
        x, y, _ = pool[label]
        notes.append(dict(**item, a=x, b=y))
    return {k: v for k, v in a.items() if k != "feedback"} | dict(
        concept=concept, review=notes, respond_to=ack
    )
