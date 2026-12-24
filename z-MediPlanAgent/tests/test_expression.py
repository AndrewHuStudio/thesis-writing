"""Test the registered areas, complete labelled subgraphs and actual paths."""

import pytest
from experiments.campus.expression import inputs, audit
from layout_engine.orthogonal import embed


@pytest.mark.parametrize(
    "sid,spaces,openings", [("69", 4, 4), ("28", 6, 10), ("44", 7, 9), ("107", 8, 9), ("70", 10, 11)]
)
def test_training_unit(sid, spaces, openings):
    d = inputs(sid)
    d["result"] = embed(d["graph"], d["rooms"], d["site"], budget=0.45, attempts=10)
    proof = audit(d)
    assert proof["status"] == "verified"
    assert proof["nodes"] == spaces and proof["openings"] == openings
    assert proof["max_relative_error"] <= 0.08001
    if sid == "70":
        assert proof["routes"]["patient"]["S026"] == ["@public", "S029", "S022", "S021", "S026"]
    if sid == "28":
        assert proof["routes"]["staff"]["S049"] == ["@staff", "S057", "S049"]
