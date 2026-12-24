"""Round-trip the full research intent through public tools without any geometry hints."""

from collections import defaultdict
import pytest
from core.tools import ToolError
from experiments.campus.run import frozen
from experiments.campus.whole_intent import commission
from experiments.campus.staff_revision import revise
from tools.clinical import conditions
from tools.traffic_sections import PARTS, adjust, upsert, issues
from tools.traffic_intent import MODES
from tools.group_brief import BRIEF, PROJECT, make
from tools.cluster import organize


def sections(g, sizes):
    parts = defaultdict(
        lambda: dict(
            groups=[], hubs=[], links=[], entrances=[], waiting="", through="", distribution=""
        )
    )
    by = defaultdict(list)
    for k, v in g["nodes"].items():
        group = v["group"]
        part = parts[group]
        if v["kind"] == "traffic":
            spec = sizes[k]
            part["hubs"].append(
                dict(
                    id=k,
                    group=group if group in {"public", "back"} else "u" + group,
                    name=v["name"],
                    minimum=spec["area"],
                    maximum=spec["cap"],
                    short=spec["short"],
                )
            )
        else:
            by[group].append(k)
            if v["kind"] == "waiting":
                part["waiting"] += k + " "
                if v["transit"]:
                    part["through"] += k + " "
                if v.get("distribution"):
                    part["distribution"] += k + " "
    for group, keys in by.items():
        parts[group]["groups"].append("u" + group + " " + " ".join(keys))
    for e in g["relations"]:
        a, b, t = e["a"], e["b"], e["type"]
        part = parts[g["nodes"][a]["group"]]
        if t == "interface":
            part["entrances"].append(dict(node=a, gate=b[1:]))
            continue
        if t == "door":
            t = next(key for key, v in MODES.items() if v == e["roles"])
        part["links"].append(" ".join((a, t, b)))
    return parts


def test_full_offline_publication_and_targeted_revision():
    p = frozen("M")
    g, sizes = revise(*commission(p, True))
    b = make(
        {PROJECT: 1},
        problem=p,
        clinical=conditions(p, [], "capacity") | dict(requirements=[]),
        prediction=dict(candidates=[dict(from_id="Z01", to_id="Z06")]),
    )
    data = {PROJECT: (1, p), BRIEF: (1, b), PARTS: (0, None)}

    def read(keys):
        return {k: data[k] for k in keys}

    for i, (name, a) in enumerate(sections(g, sizes).items(), 1):
        data[PARTS] = (
            i,
            upsert(dict(section=name, brief_revision=1, decision="actual research intent", **a), read),
        )
    assert not issues(data[PARTS][1]["sections"], b)
    args = dict(
        brief_revision=1,
        sections_revision=i,
        restore=0,
        decision="review",
        prior="test",
        claims=[dict(id="A01-different_group/A02", a="A01", b="A02", type="different_group")],
        review=[dict(a="Z01", b="Z06", action="adopt", reason="access")],
    )
    org = organize(args, read)
    assert len(org["intent"]["graph"]["relations"]) == len(g["relations"])
    assert org["intent"]["review"][0]["relations"] == ["Z06-patient/Z01"]

    def patch(name, add, remove):
        return adjust(
            dict(
                section=name,
                expected_revision=i,
                decision="correction",
                waiting="-",
                through="-",
                distribution="-",
                add=add,
                remove=remove,
            ),
            read,
        )

    original = data[PARTS][1]
    with pytest.raises(ToolError, match="B08"):
        patch("B", ["B01 patient B08"], [])
    data[PARTS] = (i, original)
    with pytest.raises(ToolError, match="窗口"):
        patch("G", ["G01 window G09"], [])
