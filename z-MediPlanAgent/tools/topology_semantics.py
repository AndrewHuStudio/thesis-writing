"""Read the vocabulary shared by the design artifacts and GCN V2 research."""

import json
from pathlib import Path

from core.tools import Tool, ToolError, object_schema
from tools.design_brief import entries


TAXONOMY_VERSION = "0.4.0"
TAXONOMY_PATH = Path(__file__).resolve().parents[2] / "m-GCN模型" / "datasets" / "taxonomy.json"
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
        raise ToolError("taxonomy_unavailable", f"The GCN V2 taxonomy could not be loaded: {error}") from error
    return {"version": TAXONOMY_VERSION, "fields": codes}


READ_TAXONOMY = Tool(
    "read_topology_taxonomy",
    "Read the exact GCN V2 vocabulary and Chinese labels for five independent spatial semantic fields. "
    "Use unknown for an unresolved field. The level field also accepts unknown for a zero encoding.",
    object_schema(fields=entries({"enum": list(FIELDS)}, 1) | {"uniqueItems": True}) | {"required": []},
    read_taxonomy,
)
