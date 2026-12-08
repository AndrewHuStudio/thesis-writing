"""Project feedback and change analysis for the topology specialist."""

from core.tools import REVISION, Tool, ToolError, object_schema
from tools.design_brief import BRIEF_KEY
from tools.design_issues import feedback_tools
from tools.spatial_topology import TOPOLOGY_KEY


COMPARE_BRIEF = "compare_design_brief"


def verify_topology_issue(_args, current, read):
    if current.keys() != {BRIEF_KEY, TOPOLOGY_KEY}:
        raise ToolError("incomplete_issue_recheck", "Recheck the current topology and its formal brief together")
    brief_revision, brief = current[BRIEF_KEY]
    _, topology = current[TOPOLOGY_KEY]
    if topology["brief_revision"] != brief_revision:
        raise ToolError("stale_feedback_source", "Publish a topology based on the current brief before rechecking")
    if brief["project_revision"] is not None and brief["project_revision"] != read(["project"])["project"][0]:
        raise ToolError("stale_feedback_source", "The brief's project conditions changed before recheck")


TOPOLOGY_FEEDBACK = feedback_tools(agent="topology", suggested_agents=("analyst", "topology", "lead"),
                                  source_keys=(BRIEF_KEY, TOPOLOGY_KEY), verify=verify_topology_issue)


def collection_changes(before, after, identity):
    old, new = ({identity(row): row for row in rows} for rows in (before, after))
    return {"added": sorted(new.keys() - old.keys()), "removed": sorted(old.keys() - new.keys()),
            "changed": sorted(key for key in old.keys() & new.keys() if old[key] != new[key])}


def compare_brief_tool(store):
    def compare(args):
        before_revision, after_revision = args["before_revision"], args["after_revision"]
        revision, brief, stale = store.describe([BRIEF_KEY])[BRIEF_KEY]
        if stale or after_revision != revision:
            raise ToolError("stale_dependency", "Compare against the current effective design brief")
        snapshot = store.read_revision(BRIEF_KEY, before_revision)
        if snapshot is None or before_revision >= after_revision:
            raise ToolError("invalid_input", "Choose an existing earlier design brief revision")
        before = snapshot[0]
        changes = {key: collection_changes(before[key], brief[key], lambda row: row["id"])
                   for key in ("groups", "rooms", "requirements")}
        changes["relationships"] = collection_changes(before["relationships"], brief["relationships"],
                                                       lambda row: ":".join(row[key] for key in
                                                                            ("from_id", "to_id", "relation")))
        return {"before": {"key": BRIEF_KEY, "revision": before_revision},
                "after": {"key": BRIEF_KEY, "revision": after_revision}, "changes": changes,
                "other_changes": [key for key in ("site", "project_revision", "open_questions", "summary")
                                  if before[key] != brief[key]], "revision_feedback": brief.get("revision_feedback", [])}

    return Tool(COMPARE_BRIEF, "Compare an earlier formal brief to the current effective revision. Use changed IDs "
                "and issue responses to reassess affected topology. Read exact rows as needed and preserve "
                "unaffected relationships and instance identities.",
                object_schema(before_revision=REVISION | {"minimum": 1}, after_revision=REVISION | {"minimum": 1}),
                compare)
