"""Anonymous shared waiting halls. Hold each load fixed, protect occupants and instructions."""

from copy import deepcopy

import pytest


def test_refine_shared_halls_preserves_every_load_and_unites_specialties():
    from experiments.layout07bf.cohesion import anonymous, study
    case = anonymous("L")
    before = deepcopy(case)
    plain, grouped, stats = study(case)
    assert case == before and plain["brief"] == grouped["brief"]
    assert stats["plain"]["loads"] == stats["grouped"]["loads"]
    assert stats["grouped"]["split"] == []
    assert stats["grouped"]["mixed"] == []
    assert sum(stats["grouped"]["loads"].values()) == 39


def test_shared_halls_share_when_more_specialties_than_halls():
    from experiments.layout07bf.cohesion import anonymous, study
    _, _, stats = study(anonymous("X"))
    assert len(stats["grouped"]["loads"]) == 3
    assert sum(stats["grouped"]["loads"].values()) == 27
    assert stats["grouped"]["mixed"]
    assert stats["grouped"]["excess"] <= stats["plain"]["excess"]


def test_reject_named_or_explicit_hall_contracts():
    from experiments.layout07bf.cohesion import study
    from experiments.layout07bf.run import commission
    from experiments.layout07bf.cases import job
    for case in (commission("L"), job("L")):
        with pytest.raises(ValueError):
            study(case)
