"""Analyst chooses the next permitted moves for an evidence-backed user handoff."""
from shared.knowledge import catalog_terms


def waiting_tools(state):
    tools = {name: {} for name in state.available}
    planning = "plan_demand" in tools
    if planning and state.last_tool == "plan_demand":
        return {"report_planning_gaps": {
            ("properties", "gaps", "items"): state.last_output["open_categories"]}}

    if state.evidence == state.hits:
        tools.pop("search_knowledge", None)
    elif planning and state.last_tool == "search_knowledge" and state.last_output["status"] == "no_match":
        terms = catalog_terms(state.evidence - state.hits)
        if terms:
            tools["search_knowledge"][("properties", "query")] = terms
    unread = sorted(state.hits - state.consulted)
    if unread:
        tools["read_evidence"][("properties", "id")] = unread
    else:
        tools.pop("read_evidence", None)
    if planning and state.consulted:
        path = ("properties", "proposals", "items", "properties", "room_rate_evidence")
        tools["plan_demand"][path] = sorted(state.consulted)
    else:
        tools.pop("plan_demand", None)
    if not state.consulted or planning:
        tools.pop("report_planning_gaps", None)
    return tools
