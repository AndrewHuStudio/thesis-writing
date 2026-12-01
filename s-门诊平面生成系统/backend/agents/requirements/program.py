from tools.program_draft import draft_program
from domain.inputs import DesignError


def task(state, *, vocabulary, api, emit):
    emit("task", "running", boundary=state["boundary"]["summary"])
    if "program" in state:
        program = state["program"]
    elif api:
        emit("task", "running", tools=["draft_program"])
        program = draft_program(api, state["boundary"]["summary"], state.get("brief", ""), vocabulary,
                                state.get("user_message", ""))
    else:
        raise DesignError("Drafting requires --allow-api; alternatively supply a confirmed program to run")
    emit("task", "completed", room_count=len(program["rooms"]),
           rooms=[{"id": r["id"], "name": r["name"]} for r in program["rooms"]],
           required=program["required_connections"], forbidden=program["forbidden_connections"])
    return {"program": program, "brief": ""}
