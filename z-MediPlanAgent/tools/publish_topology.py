"""Publish an initial topology or an ID-based revision through the Core store."""

from core.tools import REVISION, Tool, ToolError, object_schema
from tools.design_brief import merge_rows
from tools.spatial_topology import COLLECTIONS, FIELDS, IDS, SCHEMA_VERSION, TOPOLOGY_KEY
from tools.topology_semantics import TAXONOMY_VERSION


REMOVALS = {f"remove_{key}_ids": IDS | {"minItems": 1} for key in COLLECTIONS}
PATCH = object_schema(**FIELDS, **REMOVALS) | {"required": []}


def build_topology(args, read):
    revision, current = read([TOPOLOGY_KEY])[TOPOLOGY_KEY]
    if revision and (not isinstance(current, dict) or
                     (current.get("schema_version"), current.get("taxonomy_version")) !=
                     (SCHEMA_VERSION, TAXONOMY_VERSION)):
        raise ToolError("unsupported_topology_version", "Migrate the current topology before editing")
    patch = args["patch"]
    updated = current.copy() if current else {**{key: [] for key in COLLECTIONS}, "open_questions": []}
    for key in ("summary", "open_questions"):
        if key in patch:
            updated[key] = patch[key]
    for key in COLLECTIONS:
        removal = f"remove_{key}_ids"
        if key in patch or removal in patch:
            updated[key] = merge_rows(updated[key], patch.get(key, []), patch.get(removal, []))
    updated.update(schema_version=SCHEMA_VERSION, taxonomy_version=TAXONOMY_VERSION,
                   brief_revision=args["brief_revision"])
    if updated == current:
        raise ToolError("no_changes", "The patch does not change the topology or its source revision")
    return updated


PUBLISH_TOPOLOGY = Tool(
    "publish_spatial_topology",
    "Publish a structurally validated topology from the exact current formal brief. For an initial design use "
    "expected_revision 0 and provide summary, complete nodes, groups and basis, plus applicable relationships, "
    "circulation, constraints and open questions. For a revision use the latest topology revision (even if "
    "stale) and send only edited or new complete rows; unchanged IDs are preserved. Use explicit remove_*_ids "
    "for deletions. Reconcile changed brief conditions and references before rebasing. An empty patch can "
    "rebase an unchanged design onto a newer formal brief.",
    object_schema(expected_revision=REVISION, brief_revision=REVISION | {"minimum": 1}, patch=PATCH),
    build_topology, publishes=TOPOLOGY_KEY,
)
