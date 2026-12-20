"""Read the vocabulary shared by the design artifacts and MediGraph."""

import json

from core.tools import Tool, ToolError, object_schema
from tools.design_brief import entries
from tools.medigraph import TAXONOMY_PATH


TAXONOMY_VERSION = "0.4.0"
FIELDS = ("type", "level", "known", "scope", "functional_zone")
SEMANTICS = object_schema(**{field: {"type": "string", "maxLength": 64} for field in FIELDS})


def read_taxonomy(args):
    try:
        taxonomy = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8-sig"))
        if taxonomy["version"] != TAXONOMY_VERSION:
            raise ValueError(f"Expected taxonomy version {TAXONOMY_VERSION}, got {taxonomy['version']}")
        fields = args.get("fields", FIELDS)
        codes = {field: taxonomy[taxonomy["semantic_fields"][field]["vocabulary"]] for field in fields}
    except (OSError, ValueError, KeyError) as error:
        raise ToolError("taxonomy_unavailable", f"The MediGraph taxonomy could not be loaded: {error}") from error
    return {"version": TAXONOMY_VERSION, "fields": codes}


READ_TAXONOMY = Tool(
    "read_topology_taxonomy",
    "Read the exact MediGraph vocabulary and Chinese labels for five independent spatial semantic fields. "
    "Use unknown for an unresolved field. The level field also accepts unknown for a zero encoding.",
    object_schema(fields=entries({"enum": list(FIELDS)}, 1) | {"uniqueItems": True}) | {"required": []},
    read_taxonomy,
)
