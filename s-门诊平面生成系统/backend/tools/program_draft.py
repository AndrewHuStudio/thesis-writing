"""Draft a room program and validate the model response before returning it."""

from domain.inputs import DesignError, validate_program
from integrations import ai
from tools.requirements_prompts import DRAFT_ZONE, build_prompt


def draft_program(config, boundary_summary, brief, vocabulary, user_message=""):
    instruction = build_prompt(DRAFT_ZONE)
    room_types = {key: name for key, name in vocabulary["type_names"].items()
                  if key not in {"corridor", "courtyard", "landscape", "vertical_core"}}
    data = {"boundary_summary": boundary_summary, "brief": brief, "room_types": room_types}
    if user_message:
        data["user_message"] = user_message
    for attempt in range(2):
        raw = ai.ask_json(config, instruction, data, structured_brief=True)
        try:
            draft = validate_program(raw, room_types, draft=True)
            if not brief and (draft["required_connections"] or draft["forbidden_connections"]):
                raise DesignError("An inferred program cannot set hard connections")
            if not brief and any(draft[key] is None for key in ("corridor_width_m", "door_width_m")):
                raise DesignError("An inferred program must include circulation dimensions as proposals")
            if not brief.strip() and not user_message.strip():
                for room in draft["rooms"]:
                    room["min_area_m2"] = room["max_area_m2"] = None
        except DesignError as exc:
            detail = str(exc)
            safe_fields = ("hard connections", "room type code", "room pair", "both required and forbidden", "existing endpoints",
                           "area", "corridor_width_m", "door_width_m", "room instances", "unique", "dimensions")
            field = next((name for name in safe_fields if name in detail), "room and relation schema")
            if attempt:
                raise DesignError(f"Draft validation failed after retry: check {field}. Use a manual program.") from None
            data = data | {"validation_feedback": f"Regenerate the entire JSON object and correct: {field}."}
            continue
        draft["draft_source"] = "brief_extraction" if brief else "model_inference"
        project_type = raw.get("project_type")
        if isinstance(project_type, str) and project_type.strip():
            draft["project_type"] = project_type.strip()[:80]
        return draft
