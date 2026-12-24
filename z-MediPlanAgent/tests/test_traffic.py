"""Role and provenance contract for the independent floor experiments."""

import pytest
from layout_engine.traffic import validate_graph
from experiments.campus.traffic_cases import imaging_example


def test_imaging_graph_preserves_roles_and_rejects_untraceable_claims():
    graph = imaging_example()
    validate_graph(graph)
    edges = graph["relations"]
    assert len([e for e in edges if e["type"] == "serves"]) == 3
    assert len([e for e in edges if e["type"] == "door" and e["a"] == "back"]) == 3
    assert not any(k in node for node in graph["nodes"].values() for k in ("x", "y", "shape", "band"))
    with pytest.raises(ValueError, match="duplicate"):
        validate_graph(graph | dict(relations=edges + [edges[-1]]))
    edges[-1]["b"] = "missing"
    with pytest.raises(ValueError, match="missing"):
        validate_graph(graph)
