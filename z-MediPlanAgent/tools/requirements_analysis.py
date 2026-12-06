"""Produce a structured Analyst response without publishing a project artifact."""

from core.tools import SHORT_TEXT, Tool, object_schema


NOTE = SHORT_TEXT | {"maxLength": 360}


def bounded_array(item, minimum, maximum):
    return {"type": "array", "items": item, "minItems": minimum, "maxItems": maximum}


MEASUREMENT = object_schema(label=NOTE, value={"type": "number"},
                            unit={"enum": ["m2", "rooms", "people", "percent", "m"]})
FINDING = object_schema(
    conclusion=NOTE, basis=NOTE,
    status={"enum": ["confirmed", "inferred", "conflict", "pending"]},
    measurements=bounded_array(MEASUREMENT, 0, 6),
)
REPORT_ANALYSIS = Tool(
    "report_requirements_analysis",
    "Return professional findings to the caller as a structured response. Use for consultation, site "
    "observations or feasibility and conflict analysis. This tool does not save a project artifact.",
    object_schema(summary=NOTE, findings=bounded_array(FINDING, 1, 8),
                  open_questions=bounded_array(NOTE, 0, 6)),
    dict,
)
