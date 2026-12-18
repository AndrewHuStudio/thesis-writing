"""The service counter experiment may remove choices, never modify the travel network."""

from collections import defaultdict
from copy import deepcopy

import pytest

from experiments.layout12.commissions import request
from experiments.layout14.counterfactual import compare, replay, restrict
from tools.layout14.generate import generate


def test_removing_satellite_choices_only_replaces_the_two_service_lists():
    kinds = defaultdict(
        list,
        registration=["a", "b"],
        pharmacy_counter=["c", "d"],
        examination=["e"],
        hall=["f"],
        triage=["g"],
    )
    original = deepcopy(kinds)
    services = {k: {"central": k in {"a", "c"}} for k in "abcd"}
    changed = restrict(kinds, services)
    assert kinds == original
    assert changed == original | {"registration": ["a"], "pharmacy_counter": ["c"]}
    assert changed["hall"] is kinds["hall"] and changed["examination"] is kinds["examination"]
    services["a"]["central"] = False
    with pytest.raises(ValueError, match="No primary registration"):
        restrict(kinds, services)


def test_negative_effects_and_missing_routes_are_not_counted_as_benefits():
    result = compare(
        {"actual": {"full_m": 120, "extended_m": None}, "central_only": {"full_m": 100, "extended_m": None}}
    )
    assert result == {"full_m": -20, "extended_m": None}


def test_replay_matches_every_reference_trip_and_counts_payment_visits_separately():
    generated = generate(request("Counter", 5, 7, access="multi"), form="forum", mode="fixed")
    assert generated["ok"], generated["issues"]
    case, plan, report = [generated[k] for k in ("case", "plan", "report")]
    frozen = deepcopy(generated)
    result = replay(case, plan, report)
    assert generated == frozen
    assert result["actual"]["full_m"] == report["metrics"]["full_m"]
    assert len(result["paired"]) == 35
    assert result["geometry_and_network_unchanged"]
    counters = list(result["services"].values())
    assert len(counters) == 4
    satellite = [s for s in counters if not s["central"]]
    assert not any(v for s in satellite for v in s["central_only"].values())
    for scenario in ("actual", "central_only"):
        assert sum(s[scenario]["full_visits"] for s in counters if s["kind"] == "registration") == 70
        assert sum(s[scenario]["full_visits"] for s in counters if s["kind"] == "pharmacy_counter") == 35
    for row in result["paired"]:
        for scenario in ("actual", "central_only"):
            stops = row[scenario]["extended_stops"]
            assert stops[0] == stops[-1] == row["origin"]
            assert stops[2:4] == [row["waiting"], row["clinic"]]
    plan["rooms"][0]["name"] = "changed"
    with pytest.raises(ValueError, match="fingerprint"):
        replay(case, plan, report)
