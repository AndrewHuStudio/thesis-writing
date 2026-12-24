"""Deterministic unit cases, independent of the archived medical projects."""

from inspect import signature
from agents.layer_design import study
from layout_engine.form_lines import edges, spans
from layout_engine.form_refit import partition, shell
from layout_engine.form_front import flank
from experiments.campus.form_sources import rounded, axis_support
from shapely import box


def test_exposed_run_not_a_department_box():
    r = {"a": [0, 0, 5, 6], "b": [5, 2, 9, 4], "c": [5, 4, 8, 6]}
    exposed, joined = edges(r)
    assert exposed["a", 2] == 2
    assert ("b", 0) not in exposed
    assert ("b", "c", 1, 3) in joined
    assert shell(r).area < shell(r).envelope.area


def test_parallel_room_envelope_is_exact():
    r = dict(a=[0, 0, 5, 4], b=[5, 0, 8, 4], c=[8, 0, 12, 4])
    spec = dict(area=8, short=2.3, name="全科诊室", cap=120, programme_target=14)
    g = {
        "relations": [
            dict(a="a", b="b", type="door", level="must"),
            dict(a="b", b="c", type="window", level="must"),
        ]
    }

    def worker():
        return partition(
            ["a", "b"], r, g, dict(a=spec, b=spec), [[0, 4, 8], [0, 4]], dict(consult=[1, 1.3, 1.5]), 7
        )

    result = worker()
    assert result == worker()
    assert result["boxes"]["a"][2] == 4 and result["boxes"]["b"][0] == 4
    assert shell(result["boxes"]).equals(box(0, 0, 8, 4))
    assert spans(r)["c"] == [80, 0, 120, 40]


def test_back_interface_cannot_reassign_windows():
    gate = dict(id="entry", a="link", b="@staff", type="interface")
    keys = ["a", "b", "c", "d"]
    graph = dict(
        nodes={k: dict(group=k) for k in keys} | {"link": dict(group="back")},
        relations=[gate] + [dict(a="link", b=k, type="door") for k in keys] + [dict(a="b", b="d", type="window")],
    )
    boxes = dict(a=[0, 4, 3, 7], b=[3, 4, 6, 7], c=[12, 4, 18, 7], d=[9, -1, 18, 2], link=[0, 2, 18, 4])
    pos = dict(boxes=boxes, gates={"entry": [9, 3]})
    assert flank(dict(rooms={}), graph, pos, gate) is None
    assert boxes["link"] == [0, 2, 18, 4]


def test_axes_are_repeated_support_not_a_scale():
    rooms = [box(4 * i, 0, 4 * i + 4, 4) for i in range(3)]
    assert axis_support(rooms, 4) == [[], [0, 4]]
    assert rounded([1, 2, 3]) == [1.5, 2, 2.5]
    assert signature(study).parameters["solver"].default is None


def test_exchange_supply_gate_never_grants_new_contact():
    from layout_engine.form_front import return_wall

    gate = dict(a="link", b="@logistics", id="entry", type="interface", width=1.6)
    pos = dict(
        boxes=dict(link=[0, 5, 13, 8], stock=[10.8, 0, 14, 5], store=[0, 0, 8, 5]), gates={"entry": [9.4, 1]}
    )
    graph = dict(
        nodes={k: dict(group="back" if k == "link" else k) for k in pos["boxes"]},
        relations=[gate, dict(a="stock", b="link", type="door")],
    )
    result = return_wall(graph, pos, gate)
    assert result["boxes"]["stock"] == [8, 0, 11.2, 5]
    assert result["gates"]["entry"] == [12.6, 1]
    graph["relations"].append(dict(a="stock", b="store", type="window"))
    assert return_wall(graph, pos, gate) is None
