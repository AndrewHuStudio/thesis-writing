"""Explicit researcher decisions for the frozen M comparison. Never read a plan or a model draft."""

from copy import deepcopy
from layout_engine.validation import fingerprint
from .run import frozen


def opening(a, b, roles=("patient", "staff"), kind="door", **kwargs):
    return dict(
        id="design/" + a + "/" + b,
        type=kind,
        a=a,
        b=b,
        roles=list(roles),
        level="must",
        source="research",
        basis="04 研究者指定联系",
        **kwargs,
    )


def hub(group, title, low, high, short, aspect):
    return dict(
        group=group,
        kind="traffic",
        name=title,
        transit=True,
        size=dict(area=low, cap=high, short=short, aspect=aspect),
    )


def case(base, name):
    data = deepcopy(base)
    g, sizes = data["graph"], data["sizes"]
    assert data["brief"]["problem"] == frozen("M")
    c = dict(
        version="building/1",
        pitch=9,
        clear_span=["hall"],
        outline=name,
        axis=0,
        court=None,
        hierarchy=dict(hall=0, clinic=1, diagnostics=1, treatment=1),
        orientation={},
        min_length={},
        near=[["B", "H"], ["D", "G"]],
        catchments=dict(
            main=["intake", "return", "B", "C", "D", "E", "G", "H", "J", "K", "Z"],
            staff=["U", "B", "K"],
            logistics=["W", "J"],
            waste=["dirty", "H", "K"],
        ),
        alternatives=[],
    )
    data["concept"] = c
    data["source"] = dict(graph=fingerprint(base["graph"]), origin="research/03A-B", decision=name)

    def add(k, spec):
        sizes[k] = spec.pop("size")
        g["nodes"][k] = spec

    def drop(*ids):
        assert set(ids) <= {e["id"] for e in g["relations"]}
        g["relations"] = [e for e in g["relations"] if e["id"] not in ids]

    def connect(a, b):
        g["relations"].append(opening(a, b, kind="open", width=3))

    # Keep the frozen programme, service duties and windows. Replace research-only staff contacts.
    drop(
        "floor-01",
        "floor-02",
        "floor-03",
        "access-hall-J02",
        "access-hall-J03",
        "access-clinic-K04",
        "floor-117",
        "floor-126",
        "access-support-worklink",
    )
    add("pharm", hub("J", "药房后场", 16, 52, 2.4, 8))
    staff, delivery, waste = ["staff"], ["staff", "logistics"], ["staff", "waste"]
    g["relations"].extend(
        [
            opening("pharm", "J02", staff),
            opening("pharm", "J03", staff),
            opening("pharm", "J04", delivery),
            opening("support", "pharm", delivery),
            opening("worklink", "K04", staff),
            opening("worklink", "K02", waste),
            opening("support", "worklink", waste),
        ]
    )
    for unit in ("B", "C", "D", "E"):
        # Two consulting rooms can also be served via a local gallery.
        wait = unit + "01"
        rooms = [unit + "02", unit + "03"]
        direct = [e for e in g["relations"] if e["a"] == wait and e["b"] in rooms and e["type"] == "door"]
        drop(*(e["id"] for e in direct))
        gallery = unit + "_exam"
        c["alternatives"].append(
            dict(
                unit=unit,
                options=[
                    dict(id="direct", aspect=1.12, nodes={}, links=direct),
                    dict(
                        id="gallery",
                        aspect=1.54,
                        nodes={gallery: hub(unit, "诊廊", 14, 39, 2.4, 7)},
                        links=[opening(wait, gallery)] + [opening(gallery, k) for k in rooms],
                    ),
                ],
            )
        )
    if name == "compact":
        sizes["hall"].update(short=8.5, aspect=2.65)
        for branch in ("clinic", "diagnostics", "treatment"):
            connect("hall", branch)
    elif name == "axial":
        sizes["hall"].update(short=8, aspect=3)
        sizes["clinic"].update(area=155, cap=265, short=4.2)
        c.update(orientation={"clinic": 0}, min_length={"clinic": 34})
        c["hierarchy"].update(clinic=0, diagnostics=2)
        connect("hall", "clinic")
        connect("clinic", "diagnostics")
        connect("hall", "treatment")
    elif name == "perimeter":
        sizes["hall"].update(short=8, aspect=2.8)
        c.update(court=dict(min=8, max=14, fronts=list(c["hierarchy"])))
        c["hierarchy"].update(diagnostics=2)
        for a, b in [
            ("hall", "clinic"),
            ("clinic", "diagnostics"),
            ("diagnostics", "treatment"),
            ("treatment", "hall"),
        ]:
            connect(a, b)
    else:
        raise ValueError(name)
    return data
