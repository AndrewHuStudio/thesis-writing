"""Store boundary for diagnostic relayout of a surveyed programme."""

from shapely.errors import GEOSException

from core.artifacts import Artifact
from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema
from tools.layout_contract import POSITIVE_REVISION, PROJECT_KEY, require_current
from tools.layout_geometry.audit import fingerprint
from .review import relayout

NETWORK_KEY = "measured_layout_study"
OBJECT = {"type": "object"}
STUDY = Artifact(
    object_schema(
        project_revision=POSITIVE_REVISION,
        decision=SHORT_TEXT,
        scale_basis=SHORT_TEXT,
        normalized_only={"type": "boolean"},
        input_sha256=SHORT_TEXT,
        classification_sha256=SHORT_TEXT,
        generation=OBJECT,
        geometry=OBJECT,
        assessment=OBJECT,
    ),
    dependencies=lambda row: [(PROJECT_KEY, row["project_revision"])],
)


def rebuild(args, read):
    project = require_current(read([PROJECT_KEY]), PROJECT_KEY, args["project_revision"])
    survey = project.get("measured_program") if isinstance(project, dict) else None
    if not isinstance(survey, dict) or not survey.get("scale_basis"):
        raise ToolError(
            "missing_survey", "Need measured_program and its scale_basis for a diagnostic rearrangement"
        )
    normalized = survey.get("scale_verified") is not True
    categories = survey.get("categories", {})
    kinds = survey.get("opening_kinds", {})
    data = survey.get("records")
    try:
        if len(data["brief"]["instances"]) > 250 or len(data["topology"]["relations"]) > 500:
            raise ToolError("unsupported_survey", "Diagnostic limit is 250 instances and 500 relations")
        result = relayout(
            data,
            normalized=normalized,
            categories=categories,
            opening_kinds=kinds,
            shape=args["shape"],
            reverse=args["reverse"],
            order=args["order"],
        )
    except ToolError:
        raise
    except (KeyError, ValueError, IndexError, TypeError, ZeroDivisionError, GEOSException) as error:
        raise ToolError(
            "unsupported_survey", f"Measured programme cannot be constructed: {error}", retry_unchanged=False
        ) from error
    return result | dict(
        project_revision=args["project_revision"],
        decision=args["decision"],
        scale_basis=survey["scale_basis"],
        normalized_only=normalized,
        classification_sha256=fingerprint([categories, kinds]),
    )


REBUILD = Tool(
    "study_measured_layout",
    "Diagnostic only. Reorganize an existing measured programme from "
    "project.measured_program, with a fixed shell, cores, surveyed dimensions and relation evidence. "
    "Never substitutes for a new formal floor. Inspect assessment.summary after publication.",
    object_schema(
        expected_revision=REVISION,
        project_revision=POSITIVE_REVISION,
        decision=SHORT_TEXT,
        reverse={"type": "boolean"},
        order={"enum": ["direct", "alternate", "balanced"]},
        shape={"type": "number", "minimum": 0.9, "maximum": 1.15},
    ),
    rebuild,
    publishes=NETWORK_KEY,
)
