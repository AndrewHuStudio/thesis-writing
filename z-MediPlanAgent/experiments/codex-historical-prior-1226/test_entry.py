"""History grants are scoped and must never authorize standalone queries."""
import pytest

from core.tools import ToolError
from history_binding import register_history


@pytest.mark.parametrize("arm,allowed", [
    ("A", set()), ("B", {"topology", "layout"}), ("C", {"layout"}), ("D", {"topology", "layout"}),
])
def test_registered_grants_and_direct_call_rejection(arm, allowed):
    grants = {role: [] for role in ("lead", "analyst", "topology", "layout")}
    tools = register_history(grants, (None, arm))
    assert {role for role, granted in grants.items() if granted} == allowed
    assert len(tools) == int(bool(allowed))
    for tool in tools:
        assert tool.observation and all(grants[role] == [tool] for role in allowed)
        with pytest.raises(ToolError, match="current role assignment"):
            tool.run({})
