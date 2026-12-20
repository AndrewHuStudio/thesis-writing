"""Bind service organisation, verified study and selection to formal handoffs."""

from dataclasses import replace

from agents.layout_completion import LAYOUT_COMPLETION
from agents.review_completion import check_floor
from agents.topology_completion import TOPOLOGY_COMPLETION
from core.completion import CompletionCheck, CompletionStandard
from core.tools import object_schema
from tools.layout18.formal import (GENERATE, INSPECT, LAYOUT_KEY, MEASURE, ORGANIZE, ORG,
                                   POSITIVE_REVISION, RECONSIDER, SELECT, STUDY)


def matches(evidence, role, name, ref=None):
    return [r for r in evidence if r["agent"] == role and r["tool"] == name and r["receipt"]["ok"]
            and (not ref or r.get("artifact") == ref)]


def current(context, sources):
    state = context.read(list(sources))
    return all(state[k][0] == v for k, v in sources.items())


def topology(context):
    if context.scope["operation"] != "organize":
        return TOPOLOGY_COMPLETION.check(context)
    rev, org = context.read([ORG])[ORG]
    ref = dict(key=ORG, revision=rev)
    if not org or not matches(context.evidence, "topology", ORGANIZE.name, ref):
        return CompletionCheck("Publish current ground_organization via organize_ground_floor")
    if org["sources"]["design_brief"] != context.scope["brief_revision"] or not current(context, org["sources"]):
        return CompletionCheck("Recheck current design brief and project")
    return CompletionCheck(result=dict(artifact=ref, sources=org["sources"], geometry="unverified"))


def delivery(context, lead=True):
    if not lead and context.scope["operation"] != "compose":
        return LAYOUT_COMPLETION.check(context)
    rev, floor = context.read([LAYOUT_KEY])[LAYOUT_KEY]
    if not floor or floor["schema_version"] != 2 or not current(context, floor["sources"]):
        return CompletionCheck("Need a current Layout18 floor_layout")
    if context.scope.get("organization_revision", floor["sources"][ORG]) != floor["sources"][ORG]:
        return CompletionCheck("Different organization version")
    if context.scope["operation"] == "revise" and rev < 2:
        return CompletionCheck("Need a revision of a previous floor")
    ref = dict(key=LAYOUT_KEY, revision=rev)
    binding = floor["delivery"]
    study = dict(key=STUDY, revision=binding["study_revision"])
    evidence = context.evidence
    if context.scope.get("restore_revision") and binding.get("restored_from") != context.scope["restore_revision"]:
        return CompletionCheck("Need the requested historical floor remeasured and published as a new version")
    producer = RECONSIDER if binding.get("restored_from") else GENERATE.name
    if (not matches(evidence, "layout", producer, study)
            or not matches(evidence, "layout", SELECT.name, ref)
            or not any(r["arguments"]["study_revision"] == study["revision"] and any(
                row["candidate"] == binding["candidate"] for row in r["receipt"]["data"]["comparison"]
            ) for r in matches(evidence, "layout", INSPECT))):
        return CompletionCheck("Layout must generate, inspect and publish the measured selection in this task")
    for role in ("layout", "lead") if lead else ("layout",):
        if not any(r["arguments"]["revision"] == rev
                   and r["receipt"]["data"]["assessment_sha256"] == binding["assessment_sha256"]
                   for r in matches(evidence, role, MEASURE)):
            return CompletionCheck(f"{role} must measure_floor_layout revision {rev}")
    result = dict(artifact=ref, sources=floor["sources"], study=study, **binding)
    if context.scope.get("review"):
        check = check_floor(replace(context, scope={"floor_revision": rev}))
        if check.reason:
            return check
        result["review"] = check.result
    return CompletionCheck(result=result)


TOPOLOGY = replace(TOPOLOGY_COMPLETION, scope_schema={"anyOf": [
    TOPOLOGY_COMPLETION.scope_schema, object_schema(operation={"const": "organize"}, brief_revision=POSITIVE_REVISION)
]}, check=topology, description=TOPOLOGY_COMPLETION.description + " For organize publish ground_organization.")
LAYOUT = replace(LAYOUT_COMPLETION, scope_schema={"anyOf": [
    LAYOUT_COMPLETION.scope_schema, object_schema(operation={"const": "compose"}, organization_revision=POSITIVE_REVISION)
]}, check=lambda c: delivery(c, False),
                 description=LAYOUT_COMPLETION.description + " Use compose for Layout18 including repairs and reselection. explore only returns joint options.")
DELIVERY = CompletionStandard(
    "Deliver Layout18. The linked design_brief requires Analyst operation=program, which includes the "
    "room list and working assumptions. For organization use Topology operation=organize, and for design "
    "use Layout operation=compose. Reuse valid sources. Lead must measure the chosen "
    "floor_layout. If review is true, obtain independent Reviewer evidence on that floor.",
    {"oneOf": [object_schema(operation={"enum": ["design", "revise"]}, review={"type": "boolean"}),
               object_schema(operation={"const": "revise"}, review={"type": "boolean"},
                             restore_revision=POSITIVE_REVISION)]}, delivery,
)
