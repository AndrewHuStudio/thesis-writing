"""Publish an initial topology or an ID-based revision through the Core store."""

from core.tools import REVISION, Tool, ToolError, object_schema
from tools.design_brief import merge_rows
from tools.space_instances import expand_instances
from tools.spatial_topology import (COLLECTIONS, FIELDS, IDS, SCHEMA_VERSION, SUPPORTED_VERSIONS,
                                    TOPOLOGY_KEY, instance_handoff, source_brief)
from tools.topology_connectivity import access_connectivity
from tools.topology_entrances import ENTRANCE_ASSIGNMENTS
from tools.topology_instance_plan import READINESS_FIELDS
from tools.topology_semantics import TAXONOMY_VERSION


REMOVALS = {f"remove_{key}_ids": IDS | {"minItems": 1} for key in COLLECTIONS}
PATCH = object_schema(**FIELDS, **REMOVALS, instance_plan=READINESS_FIELDS["instance_plan"]) | {"required": []}


def build_topology(args, read):
    revision, current = read([TOPOLOGY_KEY])[TOPOLOGY_KEY]
    if revision and (not isinstance(current, dict) or current.get("schema_version") not in SUPPORTED_VERSIONS
                     or current.get("taxonomy_version") != TAXONOMY_VERSION):
        raise ToolError("unsupported_topology_version", "Migrate the current topology before editing")
    patch = args["patch"]
    updated = current.copy() if current else {**{key: [] for key in COLLECTIONS}, "open_questions": []}
    updated.setdefault(ENTRANCE_ASSIGNMENTS, [])
    for key in ("summary", "open_questions"):
        if key in patch:
            updated[key] = patch[key]
    for key in COLLECTIONS:
        removal = f"remove_{key}_ids"
        if key in patch or removal in patch:
            updated[key] = merge_rows(updated[key], patch.get(key, []), patch.get(removal, []))
    updated.update(schema_version=SCHEMA_VERSION, taxonomy_version=TAXONOMY_VERSION,
                   brief_revision=args["brief_revision"])
    previous = current or {}
    if previous.get("schema_version") == 1:
        previous = expand_instances(previous["nodes"], {})
    updated.update(expand_instances(updated["nodes"], previous),
                   connectivity=access_connectivity(updated["nodes"], updated["relations"]))
    unchanged = current and all(updated[key] == current.get(key, [])
                                for key in (*COLLECTIONS, "brief_revision", "open_questions"))
    updated["instance_plan"] = patch.get("instance_plan", current.get("instance_plan") if unchanged else None)
    updated.update(instance_handoff(updated, source_brief(read, args["brief_revision"])))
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
    "rebase an unchanged design onto a newer formal brief. Publication derives independent space instances, "
    "carries forward stable identities. Supply instance_plan from active instance IDs to validate explicit access "
    "and circulation for Layout. Cover every instance of both endpoint nodes for each circulation flow. "
    "For multiple entrances, assign all non-entrance nodes to their designated entrance alternatives and "
    "allowed transit nodes in entrance_assignments. A concept or brief revision needs a new plan to regain readiness.",
    object_schema(expected_revision=REVISION, brief_revision=REVISION | {"minimum": 1}, patch=PATCH),
    build_topology, publishes=TOPOLOGY_KEY,
)
