"""Bounded reservation search must preserve the hard CP model and the fallback budget."""
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from layout_engine import coordination_graph as cg

cp = cg.cp


def test_reservation_model_unchanged_and_final_status_respected():
    model = cp.CpModel()
    x = model.new_int_var(1, 3, "span")
    model.add(x == 2)
    before = str(model.proto)
    solver, status, log = cg.reservation_search(model, 1, 1, 1)
    assert status == cp.OPTIMAL and solver.value(x) == 2
    assert len(log) == 1 and log[0]["linearization"] == 0 and str(model.proto) == before
    model.add(x == 3)
    _, status, log = cg.reservation_search(model, 1, 1, 1)
    assert status == cp.INFEASIBLE and len(log) == 1
    model.minimize(x)
    with pytest.raises(ValueError, match="satisfaction"):
        cg.reservation_search(model, 1, 1, 1)


def test_unknown_retries_exact_model_with_remaining_budget_only():
    model = cp.CpModel()
    seen = []

    class Probe:
        def __init__(self):
            self.parameters = SimpleNamespace(linearization_level=1)
            self.num_branches = self.num_conflicts = 0
            self.response_proto = SimpleNamespace(deterministic_time=1.0002, num_lp_iterations=0)

        def solve(self, m):
            seen.append((m, self.parameters))
            return cp.UNKNOWN if len(seen) == 1 else cp.OPTIMAL

        def status_name(self, status):
            return "UNKNOWN" if status == cp.UNKNOWN else "OPTIMAL"

    with patch.object(cp, "CpSolver", Probe):
        _, status, phases = cg.reservation_search(model, 4, 11, 1)
    assert status == cp.OPTIMAL and len(seen) == 2
    assert all(m is model and p.random_seed == 11 and p.num_search_workers == 1 for m,p in seen)
    assert [p["linearization"] for p in phases] == [0,1]
    assert [p["limit"] for p in phases] == pytest.approx([1,2.9998])
