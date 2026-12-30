from unittest.mock import patch

import pytest
from research.verify_mlp import predict_rooms


def test_only_declared_semantics_reach_prediction():
    fields = dict(type="hall", level="open_space", scope="outpatient", known="confirmed", functional_zone="Z01")
    room = dict(id="room", semantics=dict(fields, answer="exclude"), relations=["target"], bounds=[1, 2, 3, 4])
    with patch("research.verify_mlp.predict") as run:
        predict_rooms([room])
        run.assert_called_once_with("MLP", ["room"], [dict(id="room", **fields)])


def test_no_invention_or_partial_prediction_when_semantics_are_missing():
    with patch("research.verify_mlp.predict") as run:
        with pytest.raises(ValueError, match="missing room semantics"):
            predict_rooms([dict(id="unknown", semantics=None)])
        run.assert_not_called()
