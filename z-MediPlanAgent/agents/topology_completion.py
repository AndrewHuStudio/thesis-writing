"""Verify that a Topology assignment produced a current shared deliverable."""

from core.completion import CompletionCheck, CompletionStandard
from core.tools import REVISION, object_schema
from tools.design_brief import BRIEF_KEY
from tools.publish_topology import PUBLISH_TOPOLOGY
from tools.spatial_topology import SCHEMA_VERSION, TOPOLOGY_KEY


TASK_TYPE = "topology"
SCOPE = object_schema(operation={"enum": ["design", "revise"]}, brief_revision=REVISION | {"minimum": 1})
SCOPE["required"] = ["operation"]


def check_topology(context):
    state = context.read([TOPOLOGY_KEY, BRIEF_KEY, "project"])
    revision, topology = state[TOPOLOGY_KEY]
    brief_revision, brief = state[BRIEF_KEY]
    ref = {"key": TOPOLOGY_KEY, "revision": revision}
    initial = context.scope["operation"] == "design"
    publications = [item for item in context.evidence if item["agent"] == "topology"
                    and item["tool"] == PUBLISH_TOPOLOGY.name and item["receipt"]["ok"]]
    if not any(item.get("artifact") == ref and (initial or item["arguments"]["expected_revision"] > 0)
               for item in publications) or (initial and not any(
                   item["arguments"]["expected_revision"] == 0 for item in publications)):
        return CompletionCheck("Missing a Topology publication of the current artifact for this operation")
    if topology["brief_revision"] != brief_revision or brief["project_revision"] not in (None, state["project"][0]):
        return CompletionCheck("The formal brief or its project source changed after publication")
    if context.scope.get("brief_revision", brief_revision) != brief_revision:
        return CompletionCheck("The current topology does not use the formal brief pinned for this task")
    if topology["schema_version"] != SCHEMA_VERSION:
        return CompletionCheck("Publish a topology version with independently identified space instances")
    return CompletionCheck(result={"artifact": ref, "brief": {"key": BRIEF_KEY, "revision": brief_revision},
                                   "node_count": len(topology["nodes"]),
                                   "instance_count": len(topology["instances"]),
                                   "unresolved_node_count": sum(node["quantity"] is None for node in topology["nodes"]),
                                   "open_question_count": len(topology["open_questions"])})


TOPOLOGY_COMPLETION = CompletionStandard(
    "For design, publish an initial spatial topology; for revise, publish a new version over a prior one. "
    "Topology must publish the current artifact based on the current formal brief during this task. "
    "Structural validation supports concept design and leaves design or regulatory questions open.",
    SCOPE, check_topology,
)
