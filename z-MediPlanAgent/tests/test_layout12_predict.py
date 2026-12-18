"""Exercise projection, refusal and advisory screening; frozen inference is a separate experiment."""

from copy import deepcopy
from unittest.mock import patch

import pytest

from core.tools import ToolError
from tools.layout10.partition import instances
from tools.layout12.predict import predict, projection
from tools.layout12.priors import SPLITS_SHA


def commission():
    rows = [
        {"key": "desk", "kind": "triage", "name": "分诊台", "group": "A", "area": 15, "count": 1},
        {"key": "wait", "kind": "hall", "name": "候诊", "group": "A", "area": 30, "count": 1},
        {"key": "exam", "kind": "consultation", "name": "诊室", "group": "A", "area": 17, "count": 2},
        {"key": "extra", "kind": "unresolved", "name": "待核", "group": "B", "area": 17, "count": 1},
    ]
    return {"schedule": rows, "project": {"layout_interfaces": []}}


def test_same_instance_ids_and_missing_business_scope_is_not_guessed_from_name():
    case = commission()
    nodes = projection(case)["instances"]
    assert [r["id"] for r in nodes] == [r["id"] for r in instances(case["schedule"])]
    assert nodes[0]["semantics"]["level"] == "semi_open_space"
    assert nodes[1]["semantics"]["type"] == "hall" and nodes[1]["semantics"]["level"] == "open_space"
    assert nodes[-1]["semantics"]["type"] == nodes[-1]["semantics"]["known"] == "unknown"
    case["schedule"][0]["semantics"] = {"scope": "nonsense"}
    with pytest.raises(ValueError, match="scope"):
        projection(case)


def test_strongest_separation_and_service_pairs_are_not_adopted_or_backfilled():
    case = commission()
    case["project"]["layout_interfaces"] = [
        {"kind": "service", "from_id": "brief:desk:1", "to_id": "brief:wait:1"},
        {"kind": "no_direct_access", "from_id": "brief:exam:1", "to_id": "brief:exam:2"},
    ]
    case["separate"] = [["brief:exam:1", "brief:wait:1"]]
    original = deepcopy(case)
    result = {
        "model": "GCN", "checkpoint_sha256": "0"*64, "split_sha256": SPLITS_SHA,
        "taxonomy_version": "0.4.0", "candidates": [
            {"from_id": "brief:"+a, "to_id": "brief:"+b, "relation": "access", "logit": score}
            for a, b, score in [("wait:1", "exam:1", 90), ("wait:1", "desk:1", 80),
                                ("exam:2", "exam:1", 70), ("exam:2", "wait:1", -1.25)]
        ],
    }
    with patch("tools.layout12.predict.score_instances", return_value=result):
        receipt = predict(case)
    assert receipt["pairs"] == [{"a": "brief:exam:2", "b": "brief:wait:1", "score": -1.25}]
    assert {r["reason"] for r in receipt["blocked"]} == {"service", "no_direct_access", "separate"}
    assert case == original


def test_missing_prediction_propagates_and_invalid_separation_rejected_before_model():
    case = commission()
    with patch("tools.layout12.predict.score_instances", side_effect=ToolError("prediction_unavailable", "offline")):
        with pytest.raises(ToolError, match="offline"):
            predict(case)
        case["separate"] = [["bad", "brief:exam:1"]]
        with pytest.raises(ValueError, match="endpoints"):
            predict(case)
    with pytest.raises(ValueError, match="model"):
        predict(case, "invalid")
