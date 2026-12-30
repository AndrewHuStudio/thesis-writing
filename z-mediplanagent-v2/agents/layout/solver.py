"""Layout-only adapter for native search. Failures must not become candidates."""
from core.contracts import Result
from shared.geometry import failure


def solve(problem, *, method="rectangle", decisions=()):
    try:
        if method == "rectangle":
            from .layout_engine import solve as native_solve
        else:
            from .layout_engine.study import explore as native_solve
    except ImportError:
        return failure("missing_dependency")
    try:
        if method == "rectangle":
            result = native_solve(**problem, decisions=decisions)
        else:
            result = native_solve(**problem, method=method)
    except (ValueError, TypeError, KeyError, ArithmeticError, OSError, RuntimeError):
        return failure("solver_failed")
    if (not isinstance(result, dict)
            or result.get("status") not in ("feasible", "infeasible", "invalid", "unknown")
            or not isinstance(result.get("candidates"), list)
            or not isinstance(result.get("conflicts"), list)
            or not isinstance(result.get("measurements"), dict)
            or (result["status"] == "feasible") != bool(result["candidates"])
            or (result["status"] == "feasible") == bool(result["conflicts"])):
        return failure("invalid_solver_result")
    return Result(result)
