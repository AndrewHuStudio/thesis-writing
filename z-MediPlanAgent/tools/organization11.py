"""Topology's opt-in public circulation proposal, independent of clinical ownership."""

import networkx as nx
from core.tools import object_schema as schema, REVISION, SHORT_TEXT, ToolError
from layout_engine.validation import fingerprint
from .group_brief import NAME, seq, STUDY, ORG
from .group_design import number

AXIS = {"enum": [0, 1]}
LIMIT = schema(node=NAME, axis=AXIS, bays=number(0.1, 20))
STRUCTURE = schema(
    routes=seq(seq(NAME, 2, 2), 0, 40),
    returns=seq(schema(id=NAME, name=SHORT_TEXT, short=number(2.4, 12), rank=REVISION), 0, 8),
    axes=seq(LIMIT, 0, 12),
    order=seq(schema(first=NAME, second=NAME, axis=AXIS), 0, 14),
    depth=seq(LIMIT, 0, 12),
    wings=seq(LIMIT, 0, 12),
    bands=seq(schema(trunk=NAME, services=seq(NAME, 1, 16), axis=AXIS, side={"enum": [-1, 1]}), 0, 18),
    court=seq(
        schema(fronts=seq(NAME, 4, 4), minimum=number(2, 50), maximum=number(2, 50), use=SHORT_TEXT), 0, 1
    ),
    exterior=seq(
        schema(
            node=NAME,
            side={"enum": [0, 1, 2, 3]},
            use={"enum": ["forecourt", "protected", "recess", "unprogrammed"]},
            depth=number(0, 30),
        ),
        0,
        10,
    ),
    batch={"enum": [2, 3]},
    limit={"type": "integer", "minimum": 0, "maximum": 6},
    scoring={"type": "boolean"},
)


def routes(concept):
    data = concept["structure"]
    primary = [e["id"] for e in concept["public"]]
    extra = [e["id"] for e in data["returns"]]
    controlled = {r["id"] for r in concept["back"]}
    hubs = set(primary)
    names = primary + extra
    ids = set(names)
    invalid = ids & (controlled | {"FOY", "SPINE"}) | {k for k in ids if names.count(k) > 1}
    if invalid or not hubs:
        raise ToolError("duplicate", f"重复或占用后台及代理节点 {sorted(invalid)}，需唯一公共节点",
                        affected_entities=sorted(invalid))
    g = nx.Graph()
    g.add_nodes_from(sorted(ids))
    base, links, issues, affected = [], [], [], set()
    for a, b in data["routes"]:
        if a == b or not {a, b} <= ids or g.has_edge(a, b):
            reason = ("受控段由 back.parent 接入，不列为公共边" if {a, b} & controlled else
                      "端点未声明" if not {a, b} <= ids else "重复或自接")
            issues.append(f"{a}—{b} {reason}")
            affected.update((a, b))
            continue
        g.add_edge(a, b)
        (base if {a, b} <= hubs else links).append([a, b])
    components = list(nx.connected_components(g.subgraph(hubs)))
    if len(components) > 1:
        issues.append(f"核心公共图分离 {[sorted(k) for k in components]}，请明确跨区公共边")
        affected.update(hubs)
    cyclic = {k for cycle in nx.cycle_basis(g) for k in cycle}
    connected = nx.node_connected_component(g, primary[0])
    for k in extra:
        if k not in connected or g.degree(k) < 2 or k not in cyclic:
            issues.append(f"回路 {k} 现接 {sorted(g[k])}，须接入公共网并有两个不同邻点形成环")
            affected.add(k)
    if issues:
        raise ToolError("route", "。".join(issues), affected_entities=sorted(affected),
                        retry_unchanged=False, precondition="public_network")
    return base, links


def specification(concept):
    data = concept["structure"]
    base, links = routes(concept)

    def groups(key):
        rows = data[key]
        r = {e["node"]: [e["axis"], e["bays"]] for e in rows}
        if len(r) != len(rows):
            raise ToolError("duplicate", key)
        return r

    spec = dict(
        axes=groups("axes"),
        before=[[e["first"], e["second"], e["axis"]] for e in data["order"]],
        depth=groups("depth"),
        plate=[[e["node"], e["axis"], e["bays"]] for e in data["wings"]],
        bands=[[e["trunk"], e["services"], e["axis"], e["side"]] for e in data["bands"]],
    )
    if data["returns"]:
        spec.update(
            passages={
                e["id"]: dict(name=e["name"], short=e["short"], rank=e["rank"]) for e in data["returns"]
            },
            connections=links,
        )
    if data["court"]:
        u = data["court"][0]
        if u["minimum"] > u["maximum"]:
            raise ToolError("interval", "庭院尺寸区间顺序错误")
        spec["court"] = dict(fronts=u["fronts"], min=u["minimum"], max=u["maximum"])
    return spec


def compile_structure(d, i):
    from layout_engine.brief_grid import prepare
    from layout_engine.form_intent import formulate, public_network

    data = i["building"]["structure"]
    prepare(d)
    compiled = formulate(d, specification(i["building"]))
    c = compiled["concept"]
    actual = public_network(compiled["graph"])
    if {frozenset(e) for e in actual.edges} != {frozenset(e) for e in data["routes"]}:
        raise ToolError("unapproved", "公共通行图与授权边不符")
    if data["court"]:
        c["court_use"] = data["court"][0]["use"]
    faces = set()
    for e in data["exterior"]:
        tag = (e["node"], e["side"])
        if tag in faces or tag[0] not in actual or (e["depth"] == 0) != (e["use"] == "unprogrammed"):
            raise ToolError("reserve", "室外预留须关联唯一公共边，给出实际保护深度")
        if e["use"] == "forecourt" and tag != (c["frontage"]["main"], c["frontage"]["face"]):
            raise ToolError("reserve", "入口前场应在主入口来向")
        faces.add(tag)
    c["exterior_uses"] = data["exterior"]
    if faces:
        c["reserve_domain"] = d["effective"]["layout_site"]["buildable_areas"][0]["polygon"]
    return compiled


def authorize(a, read):
    from .group_brief import current

    n, previous = read([STUDY])[STUDY]
    ack = a["respond_to"]
    if n:
        o = current(read, ORG, a["expected_revision"])["intent"]
        if (
            previous["sources"][ORG] != a["expected_revision"]
            or previous["intent"]["binding"] != o["binding"]
        ):
            raise ToolError("feedback_source", "原组织与反馈来源不同")
        expected = dict(
            study=n, organization=previous["sources"][ORG], receipt=fingerprint(previous["response"])
        )
    else:
        expected = dict(study=0, organization=0, receipt="none")
    if ack != expected:
        if not n:
            raise ToolError("feedback_source", "无 Layout 试排。首次发布用 0,0,none，工具校验失败不产生反馈版本。")
        raise ToolError("feedback_source", f"须引用 Layout r{n} 对组织 r{expected['organization']} 的当前回执")
    if a["typology_review"]["pattern"] == "court" and not a["concept"]["structure"]["court"]:
        raise ToolError("court", "庭廊需提供实体留院与连续环路")
    routes(a["concept"])


def rank(i, b):
    """Select a bounded list of *preferences*. Never add doors or permissions."""
    from .campus_patterns import preferences

    cfg = i["building"]["structure"]
    ordered = preferences(i, b, enabled=cfg["scoring"])
    limit = cfg.get("limit")
    if cfg["scoring"] and limit and limit < len(ordered):
        cutoff = ordered[limit]["logit"]
        if ordered[limit - 1]["logit"] == cutoff:
            tied = [e["id"] for e in ordered if e["logit"] == cutoff]
            raise ToolError(
                "contact_tie", f"接面上限 {limit} 会拆分同分候选 {tied}，请明确取舍或调整上限",
                affected_entities=tied, retry_unchanged=False,
            )
    return ordered[:limit]


def receipt(i):
    winners = {x["id"]: x for x in i["ranked"]}
    return [
        dict(
            id=x["id"],
            endpoints=[x["a"], x["b"]],
            score=x["logit"],
            disposition=(
                "reject" if x["action"] == "reject" else "selected" if x["id"] in winners else "reserve"
            ),
            weight=winners.get(x["id"], {}).get("frontage_weight", 0),
            reason=x["reason"],
        )
        for x in i["review"]
    ]
