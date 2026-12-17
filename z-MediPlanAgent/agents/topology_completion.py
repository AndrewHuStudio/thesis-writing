"""Verify that a Topology assignment produced a current shared deliverable."""

from core.completion import CompletionCheck, CompletionStandard
from core.tools import REVISION, object_schema
from tools.design_brief import BRIEF_KEY
from tools.design_issues import ISSUE_IDS, ISSUES_KEY
from tools.layout07 import ADOPT
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.topology_access_network import PUBLISH_NETWORK
from tools.spatial_topology import INSTANCE_SCHEMA_VERSIONS, SCHEMA_VERSION, TOPOLOGY_KEY


TASK_TYPE = "topology"
SCOPE = object_schema(operation={"enum": ["design", "revise"]}, brief_revision=REVISION | {"minimum": 1},
                      recheck_issue_ids=ISSUE_IDS,
                      require_geometry_ready={"type": "boolean",
                                              "description": "Require an explicit, verified instance plan for Layout."})
SCOPE["required"] = ["operation"]


def check_topology(context):
    state = context.read([TOPOLOGY_KEY, BRIEF_KEY, "project"])
    revision, topology = state[TOPOLOGY_KEY]
    brief_revision, brief = state[BRIEF_KEY]
    ref = {"key": TOPOLOGY_KEY, "revision": revision}
    initial = context.scope["operation"] == "design"
    publications = [item for item in context.evidence if item["agent"] == "topology"
                    and item["tool"] in (PUBLISH_TOPOLOGY.name, PUBLISH_NETWORK.name, ADOPT.name) and item["receipt"]["ok"]]
    if not any(item.get("artifact") == ref and (initial or item["arguments"]["expected_revision"] > 0)
               for item in publications) or (initial and not any(
                   item["arguments"]["expected_revision"] == 0 for item in publications)):
        return CompletionCheck("Missing a Topology publication of the current artifact for this operation")
    if topology["brief_revision"] != brief_revision or brief["project_revision"] not in (None, state["project"][0]):
        return CompletionCheck("The formal brief or its project source changed after publication")
    if context.scope.get("brief_revision", brief_revision) != brief_revision:
        return CompletionCheck("The current topology does not use the formal brief pinned for this task")
    if topology["schema_version"] not in INSTANCE_SCHEMA_VERSIONS:
        return CompletionCheck("Publish a topology version with independently identified space instances")
    readiness = topology.get("geometry_readiness")
    geometry_status = readiness["status"] if readiness else "blocked"
    blockers = sorted({row["code"] for row in readiness["blockers"]}) if readiness else ["missing_instance_plan"]
    if topology["schema_version"] != SCHEMA_VERSION:
        geometry_status = "blocked"
        blockers.append("topology_schema_upgrade_required")
    if context.scope.get("require_geometry_ready") and geometry_status != "ready":
        return CompletionCheck("The current topology is not ready for geometry: " + ", ".join(blockers))
    rechecks = {}
    if identifiers := context.scope.get("recheck_issue_ids"):
        ledger_revision, ledger = context.read([ISSUES_KEY])[ISSUES_KEY]
        issue_rows = (ledger or {}).get("issues", {})
        for identifier in identifiers:
            record = issue_rows.get(identifier, {}).get("verification")
            if not record:
                return CompletionCheck(f"Missing current recheck evidence for issue {identifier}")
            if ref not in record["artifact_refs"]:
                return CompletionCheck(f"Recheck issue {identifier} against the current topology version")
            rechecks[identifier] = record["outcome"]
        rechecks = {"issue_rechecks": rechecks, "issue_register": {"key": ISSUES_KEY, "revision": ledger_revision}}
    return CompletionCheck(result={"artifact": ref, "brief": {"key": BRIEF_KEY, "revision": brief_revision},
                                   "topology_schema_version": topology["schema_version"],
                                   "concept_topology": "completed", "geometry_readiness": geometry_status,
                                   "geometry_blocker_codes": blockers,
                                   "geometry_review": "not_reviewed",
                                   "node_count": len(topology["nodes"]),
                                   "instance_count": len(topology["instances"]),
                                   "unresolved_node_count": sum(node["quantity"] is None for node in topology["nodes"]),
                                   "open_question_count": len(topology["open_questions"]), **rechecks})


TOPOLOGY_COMPLETION = CompletionStandard(
    "For design, publish an initial spatial topology; for revise, publish a new version over a prior one. "
    "Topology must publish the current artifact based on the current formal brief during this task. "
    "Structural validation supports concept design and leaves design or regulatory questions open. "
    "If require_geometry_ready is true, the current publication must have a verified instance plan.",
    SCOPE, check_topology,
)
