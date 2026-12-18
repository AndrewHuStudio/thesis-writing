"""Full-journey service assignment uses the issued patient graph and the actual column footprints."""

from copy import deepcopy
from itertools import product

import pytest
import shapely as sh

from experiments.layout12.commissions import request
from tools.layout12.review_routes import build_networks
from tools.layout14.generate import generate
from tools.layout14.service import best, column_review, counters, optimize


@pytest.fixture(scope="module")
def issued():
    result = generate(request("Service", 5, 7, access="multi"), form="forum", mode="fixed")
    assert result["ok"], result["issues"]
    plan, report = result["plan"], result["report"]
    rooms = {r["id"]: r for r in plan["rooms"]}
    networks = build_networks(plan["project"], rooms, plan["doors"], plan["furniture"], report["entries"])
    return plan, report, networks["patient"], counters(rooms, plan["doors"])


def test_full_cost_is_minimal_for_every_clinic_without_moving_other_stops(issued):
    plan, report, graphs, services = issued
    original = deepcopy((plan, report))
    selection = optimize(plan, report)
    assert (plan, report) == original
    assert selection["column_review"]["ok"]
    assert selection["column_review"]["column_routes"] == 0
    assert selection["full_count"] == len(report["routes"]["full"])
    registration = [k for k, v in services.items() if v["kind"] == "registration"]
    pickups = [k for k, v in services.items() if v["kind"] == "pharmacy_counter"]
    for ref, route, trial in zip(
        report["routes"]["full"], selection["routes"], selection["trials"], strict=True
    ):
        assert trial["valid"] + trial["unreachable"] + trial["column_blocked"] == 4
        assert [k for k in ref["stops"] if k not in services] == [
            k for k in route["stops"] if k not in services
        ]
        assert len({k for k in route["stops"] if k in registration}) == 1
        assert sum(k in registration for k in route["stops"]) == 2
        graph = graphs[route["stops"][0]]
        feasible = []
        for reg, pickup in product(registration, pickups):
            stops = [reg if k in registration else pickup if k in pickups else k for k in ref["stops"]]
            candidate = graph.itinerary(stops, ref["target"])
            if candidate and column_review(plan, report, [candidate])["ok"]:
                feasible.append(candidate["length_m"])
        assert route["length_m"] == min(feasible) <= ref["length_m"]
        assert route["points"] and route["rooms"] and route["doors"]


def test_all_combinations_crossing_a_column_are_refused(issued):
    plan, report, graphs, services = issued
    original = report["routes"]["full"][0]
    x, y = original["points"][0]
    footprint = sh.box(x - 0.16, y - 0.16, x + 0.16, y + 0.16)
    blockers = sh.STRtree([footprint])
    with pytest.raises(ValueError, match="collision-free"):
        best(graphs[original["stops"][0]], original, services, blockers)
    blocked = deepcopy(plan)
    blocked["grid"]["columns"].append({"id": "at_entry", "box": list(footprint.bounds)})
    check = column_review(blocked, report, [original])
    assert not check["ok"] and check["column_routes"] == 1


def test_missing_clinic_or_different_billing_window_is_rejected(issued):
    plan, report, graphs, services = issued
    broken = deepcopy(report)
    broken["routes"]["full"].pop()
    with pytest.raises(ValueError, match="coverage"):
        optimize(plan, broken, graphs=graphs)
    route = deepcopy(report["routes"]["full"][0])
    regs = [k for k, v in services.items() if v["kind"] == "registration"]
    indices = [i for i, stop in enumerate(route["stops"]) if stop in regs]
    route["stops"][indices[-1]] = next(k for k in regs if k != route["stops"][indices[0]])
    with pytest.raises(ValueError, match="counter visits"):
        best(graphs[route["stops"][0]], route, services, sh.STRtree([]))
