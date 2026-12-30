"""Closed, per-role projection of the current turn at the last JSON boundary."""
from dataclasses import dataclass
import math
import re

from .authority import Permissions
from .contracts import ROLES, Role
from .data import Denied, decode, encode, fingerprint, require
from .diagnostics import ISSUES, SPATIAL_ISSUES
from .dialogue import participants
from .engine import CORRECTABLE, turn_tools
from .handoff import ReadState, delegation_goals
from .monitor import BREAKS
from .program_projection import checked_comparison, organization_document, program_document
from .project_view import (PRIVATE, allow, clean_strings, commissioning, exact, subset, text,
                           text_issue, verified_view)
from shared.commission_tables import daily_scope
from shared.medigraph import METHODS, RELATION, SCORE_MEANINGS
from shared.requirements import bind
from shared.spatial_program import planning_context
from .validation import CATEGORIES, SENSITIVE, validate_call

READS = {
    "Lead": {"project", "draft", "brief", "predictions", "topology", "layout", "revision"},
    "Analyst": {"project", "draft", "revision"},
    "Topology": {"project", "brief", "predictions", "revision"},
    "Layout": {"project", "brief", "topology", "revision"},
}
CHECKS = {"room_set", "area_bounds", "site_boundary", "no_overlap", "interfaces", "openings",
          "entrances", "journeys", "column_grid"}
PENDING = {"structure_and_spans", "opening_dimensions_and_clearances",
           "turning_and_equipment_access", "professional_code_review", "gross_area_review", "circulation_review",
           "outdoor_use_review"}
HASH = re.compile("[0-9a-f]{64}")
TASK = re.compile("[0-9a-f]{32}")


def evidence_fields(original, *, searching=False, received=None):
    from shared.knowledge import excerpt, locator
    expected = locator(original) if searching else excerpt(original)
    if received is not None:
        allow(encode(received) == encode(expected))
    # Only the verified empty title is omitted. Keep the immutable local row
    # and ID intact. All remaining strings still pass the same gate.
    if original["title"] == "":
        del expected["title"]
    clean_strings(expected)
    return expected


def knowledge_projection(name, output, approved):
    from shared.knowledge import read_many

    searching = name == "search_knowledge"
    if searching:
        exact(output, "status hits")
        rows = output["hits"]
        allow(type(rows) is list and len(rows) <= 5
              and output["status"] == ("found" if rows else "no_match"))
    else:
        exact(output, "evidence")
        rows = [output["evidence"]]
    keys = [row["id"] for row in rows]
    allow(len(keys) == len(set(keys)) and set(keys) <= set(approved))
    active = read_many(keys)
    visible = [evidence_fields(active[r["id"]], searching=searching, received=r) for r in rows]
    return dict(status=output["status"], hits=visible) if searching else dict(evidence=visible[0])


def candidate(item):
    exact(item, "candidate_id checks pending")
    allow(HASH.fullmatch(item["candidate_id"]) and type(item["checks"]) is dict
          and item["checks"].keys() == CHECKS and all(v is True for v in item["checks"].values())
          and type(item["pending"]) is list and set(item["pending"]) <= PENDING)


def layout_summary(item, permissions):
    exact(item, "project_version brief_version topology_version status blocked candidates conflicts")
    for key in ("project_version", "brief_version", "topology_version"):
        allow(type(item[key]) is int and item[key] > 0)
    if permissions.repair and item["status"] in ("infeasible", "unknown"):
        from shared.geometry import repair_summary, unresolved_summary
        allow(item["blocked"] is False and item["candidates"] == [] and len(item["conflicts"]) == 1)
        conflict = item["conflicts"][0]
        allow(type(conflict) is dict)
        if item["status"] == "unknown":
            allow(permissions.autonomous and unresolved_summary(conflict) == conflict)
        else:
            allow(repair_summary(conflict) == conflict)
        clean_strings(conflict)
        return item
    allow(item["status"] == "feasible" and item["blocked"] is False and item["conflicts"] == []
          and type(item["candidates"]) is list and item["candidates"])
    for row in item["candidates"]:
        candidate(row)
    return item


def predictions(data):
    allow(data["method"] in METHODS and data["relation"] == RELATION
          and data["score_meaning"] == SCORE_MEANINGS[data["method"]])
    baseline = data["score_meaning"] == "smoothed_frequency"
    metadata = ("training_pairs training_plans asset_sha256" if baseline
                else "checkpoint_sha256 epoch prior_version scored_pairs budget selection")
    subset(data, "method implementation run_sha256 seed split_sha256 taxonomy_version "
           "score_meaning relation candidates spaces brief_version brief_digest " + metadata)
    allow(type(data["candidates"]) is list and type(data["brief_version"]) is int)
    for row in data["candidates"]:
        exact(row, "a b score type_support signature_support" if baseline else "a b score")
        text(row["a"])
        text(row["b"])
        allow(type(row["score"]) in (int, float) and math.isfinite(row["score"]))
        if baseline:
            allow(0 <= row["score"] <= 1)
            allow(all(type(row[k]) is int and row[k] >= 0 for k in ("type_support", "signature_support")))
    return {key: data[key] for key in ("method", "relation", "score_meaning", "candidates", "brief_version")}


def declared_path(path, schema):
    if path == "$":
        return True
    if (type(path) is not str or len(path) > 96 or SENSITIVE.search(path)
            or not re.fullmatch(r"[a-zA-Z_]\w*(?:\[(?:0|[1-9]\d{0,3})\]|\.[a-zA-Z_]\w*)*", path, re.ASCII)):
        return False
    for part in re.findall(r"\w+|\[\d+\]", path, re.ASCII):
        schema = schema.get("items") if part.startswith("[") else schema.get("properties", {}).get(part)
        if type(schema) is not dict:
            return False
    return True


def diagnostics(info, schemas):
    exact(info, "error issues")
    allow(info["error"] == "invalid_arguments" and type(info["issues"]) is list
          and 0 < len(info["issues"]) <= 8)
    for issue in info["issues"]:
        exact(issue, "path kind")
        allow(any(declared_path(issue["path"], schema) for schema in schemas)
              and issue["kind"] in {*CATEGORIES.values(), "invalid"})


def issue_codes(issues, *, spatial=False):
    allow(type(issues) is list)
    codes = []
    for issue in issues:
        if spatial:
            subset(issue, "path code difference room_indices journey_index kind actors")
            allow(issue["code"] in SPATIAL_ISSUES)
        else:
            subset(issue, "path code owner expected actual difference department rooms required_positions "
                   "shortfall actor room available id a b required")
            allow(issue["code"] in ISSUES - SPATIAL_ISSUES)
        if issue["code"] not in codes:
            codes.append(issue["code"])
    return codes


def issue_details(issues, schema, role):
    """Only verified positions, declared enums and bounded deltas from the issuing tool."""
    rows = {}
    for issue in issues:
        path, code = issue["path"], issue["code"]
        allow(declared_path(path, schema) and issue.get("owner", role) == role)
        row = dict(path=path, code=code)
        if code in SPATIAL_ISSUES and code != "minimum_exceeds_buildable":
            indices = issue["room_indices"]
            allow(type(indices) is list and indices and all(type(i) is int and i >= 0 for i in indices))
            row["room_indices"] = indices[:8]
            if "journey_index" in issue:
                allow(type(issue["journey_index"]) is int and issue["journey_index"] >= 0)
                row["journey_index"] = issue["journey_index"]
            link = schema["properties"]["links"]["items"]["properties"]
            if "kind" in issue:
                allow(issue["kind"] in link["kind"]["enum"])
                row["kind"] = issue["kind"]
            if "actors" in issue:
                actors = issue["actors"]
                allow(type(actors) is list and len(set(actors)) == len(actors)
                      and set(actors) <= set(link["actors"]["items"]["enum"]))
                row["actors"] = actors
        for key in ("shortfall", "difference"):
            if key in issue:
                value = issue[key]
                allow(type(value) in (int, float) and abs(value) <= 999_999
                      and (key != "shortfall" or value >= 0))
                # Compare only the displayed precision, without exposing raw float tails.
                rounded = round(value, 3)
                if rounded:
                    row[key] = int(rounded) if rounded == int(rounded) else rounded
        allow(rows.setdefault((path, code), row) == row)
    allow(0 < len(rows) <= 9999)
    return dict(remaining=len(rows), details=[rows[k] for k in sorted(rows)[:8]])


def correction(category, output):
    allow(category in CORRECTABLE | {"missing_dependency"})
    result = {"category": category}
    if category == "invalid_organization" and "precheck" in output:
        exact(output, "owner issues precheck")
        allow(output["owner"] == "Topology")
        result["issues"] = issue_codes(output["issues"], spatial=True)
    elif category == "invalid_proposal" and "issues" in output:
        exact(output, "owner issues")
        allow(output["owner"] == "Analyst")
        result["issues"] = issue_codes(output["issues"])
        allow(set(result["issues"]) <= {"unknown_department", "already_specified", "duplicate", "missing_evidence"})
    elif category in {"invalid_input", "invalid_journey", "invalid_organization", "unbalanced_program"}:
        subset(output, "owner issues departments daily first_peak")
        result["issues"] = issue_codes(output["issues"])
    elif category == "pending_not_confirmed":
        candidate(output)
        result["summary"] = output
    elif category in {"stale_version", "missing_dependency"}:
        subset(output, "key requested current owner")
        allow(output["key"] in {"project", "draft", "brief", "predictions", "topology", "layout"})
        result["key"] = output["key"]
    elif category == "space_mismatch":
        subset(output, "owner missing extra")
    elif category == "invalid_semantics":
        subset(output, "owner path room allowed")
    else:
        subset(output, "owner target")
    return result


@dataclass(frozen=True)
class Disclosure:
    role: Role
    prompt: str
    permissions: Permissions
    project: str
    schemas: dict
    writes: dict
    reads: ReadState | None
    goals: tuple[str, ...]
    requirements: dict

    @property
    def tools(self):
        return turn_tools(self.role, self.permissions)

    def document(self, key, data, *, source=None):
        allow(key in READS[self.role.name] and key in self.role.reads)
        if key == "project":
            allow(fingerprint(data) == self.project)
            return verified_view(data, self.permissions.project_view)
        if key == "layout":
            exact(data, "brief_version topology_version rationale status candidates conflicts measurements "
                  "project_version task_id blocked summary")
            summary = layout_summary(data["summary"], self.permissions)
            if summary["status"] == "unknown":
                from shared.geometry import unresolved_summary
                allow([unresolved_summary(c, data["measurements"]) for c in data["conflicts"]] == summary["conflicts"])
            elif summary["conflicts"]:
                from shared.geometry import repair_summary
                allow([repair_summary(c) for c in data["conflicts"]] == summary["conflicts"])
            else:
                allow(data["conflicts"] == [])
            allow(all(data[k] == summary[k] for k in summary if k not in ("candidates", "conflicts"))
                  and [c["id"] for c in data["candidates"]]
                  == [c["candidate_id"] for c in summary["candidates"]])
            for raw, visible in zip(data["candidates"], summary["candidates"]):
                allow(all(encode(raw["receipt"][k]) == encode(v) for k, v in visible.items()))
            return summary
        if key == "predictions":
            return predictions(data)
        if key in ("draft", "brief"):
            visible = program_document(self, key, data)
            if (key == "draft" and self.role.name == "Analyst" and self.permissions.project_view
                    and self.permissions.diagnostic_scope == "role_context_tools_same_role_validation"
                    and "audit_program" in self.permissions.tools["Analyst"] and data["audit"].get("issues")):
                issues = data["audit"]["issues"]
                issue_codes(issues)
                visible["pending_review"] = issue_details(issues, self.schemas["audit_program"], "Analyst")
            return visible
        if key == "topology":
            allow(source is not None)
            return organization_document(self, data, source.get("brief"))
        if key == "revision":
            fields = "target source source_version reason affected target_key replace_version"
            if "arbitration" in data:
                fields += " arbitration"
            if "topic" in data:
                fields += " topic"
            if "unresolved" in data:
                fields += " unresolved"
            exact(data, fields + (" conflict" if "conflict" in data else ""))
            self.arguments("request_revision", {k: data[k] for k in (
                "target", "source", "source_version", "reason", "affected", "arbitration", "topic") if k in data})
            result = {k: data[k] for k in ("target", "source", "source_version", "affected")}
            if "topic" in data and self.role.name in ("Lead", data["target"]):
                result["topic"] = data["topic"]
            if "conflict" in data:
                from shared.geometry import repair_summary
                issue = data["conflict"]
                allow(self.permissions.repair and data["source"] == "layout" and type(issue) is dict
                      and issue["owner"] == data["target"] and issue == repair_summary(issue))
                clean_strings(issue)
                result["conflict"] = issue
            if "unresolved" in data:
                from shared.geometry import unresolved_summary
                issue = data["unresolved"]
                allow(self.permissions.repair and self.permissions.autonomous and data["source"] == "layout"
                      and data["target"] in ("Analyst", "Topology") and "conflict" not in data
                      and type(issue) is dict and unresolved_summary(issue) == issue)
                result["unresolved"] = issue
            return result
        raise Denied("disclosure_denied")

    def planning_view(self, output, versions):
        expected = planning_context(self.requirements)
        exact(output, "project_version departments unresolved open_categories " + " ".join(expected))
        allow(all(encode(output[k]) == encode(v) for k, v in expected.items()))
        allow(output["project_version"] == versions["project"])
        visible = dict(output)
        if self.permissions.project_view:
            _, estimates, _ = daily_scope(self.requirements)
            if estimates:
                visible["departments_for_proposals"] = [
                    dict(department=k, source=row["source"]) for k, row in estimates.items()]
        else:
            for key, private in (("demand", "name"), ("functions", "zone")):
                if key in visible:
                    visible[key] = [{k: v for k, v in row.items() if k != private} for row in visible[key]]
        clean_strings(visible)
        return visible

    def arguments(self, name, args):
        validate_call(self.schemas[name], args)
        clean_strings(args)

    def details(self, name, result, issues, task, versions):
        if self.permissions.diagnostic_scope != "role_context_tools_same_role_validation":
            return {}
        allow(self.reads is not None and self.reads.matches(
            self.role.name, task, versions, name, result, self.permissions))
        origin = "audit_program" if result["error"] == "unbalanced_program" else name
        if origin not in self.permissions.tools[self.role.name]:
            return {}
        return issue_details(issues, self.schemas[origin], self.role.name)

    def receipt(self, record, *, task=None, versions=None):
        exact(record, "name result")
        name, result = record["name"], record["result"]
        self.permissions.check(self.role.name, (name,))
        if name == "delegate":
            exact(result, "role task published" + (" gaps" if "gaps" in result else ""))
            allow(self.role.name == "Lead" and result["role"] in ROLES[1:] and TASK.fullmatch(result["task"]))
            self.permissions.check(result["role"], ())
            published = result["published"]
            allow(type(published) is dict and published.keys() <= set(self.writes[result["role"]])
                  and published.keys() <= set(self.role.reads)
                  and all(type(v) is int and v > 0 for v in published.values()))
            if "gaps" in result:
                allow(result["role"] == "Analyst")
                self.permissions.check("Analyst", ("report_planning_gaps",))
                self.arguments("report_planning_gaps", {"gaps": result["gaps"]})
            allow(self.reads is not None and self.reads.confirms(task, result, versions))
            return {"name": name, "status": "published" if published else "no_publication", **result}
        exact(result, "revision published output error")
        if self.reads is not None:
            allow(self.reads.matches(self.role.name, task, versions, name, result,
                                     self.permissions, delegated_only=True))
        allow(type(result["revision"]) is int and type(result["published"]) is dict
              and result["published"].keys() <= set(self.role.writes)
              and all(type(v) is int and v > 0 for v in result["published"].values()))
        brief = dict(name=name, revision=result["revision"], published=result["published"])
        output = result["output"]
        allow(type(output) is dict and not output.get("blocked") and "terminal" not in output)
        if result["error"] is not None:
            allow(not result["published"])
            if "precheck" in output:
                allow(self.role.name == "Topology" and name in ("publish_topology", "publish_design_organization")
                      and result["error"] == "invalid_organization")
            brief.update(correction(result["error"], output))
            if brief.get("issues"):
                allow(output.get("owner", self.role.name) == self.role.name)
                brief.update(self.details(name, result, output["issues"], task, versions))
            return brief
        if name == "solve_layout":
            brief["summary"] = layout_summary(output, self.permissions)
        elif name == "trial_layout":
            allow(self.role.name == "Layout" and self.reads is not None and not result["published"]
                  and self.reads.matches("Layout", task, versions, name, result, self.permissions))
            exact(output, "brief_version topology_version placements status attempts deepest_placed contact_mm")
            self.arguments(name, {k: output[k] for k in ("brief_version", "topology_version", "placements")})
            allow(output["brief_version"] == versions["brief"] and output["topology_version"] == versions["topology"])
            allow(output["status"] in ("feasible", "unknown", "infeasible")
                  and all(type(output[k]) is int and output[k] >= 0 for k in ("attempts", "deepest_placed")))
            lengths = output["contact_mm"]
            allow(type(lengths) is list and all(type(n) is int and n > 0 for n in lengths)
                  and len(lengths) == (len(output["placements"]) if output["status"] == "feasible" else 0))
            brief["trial"] = output
        elif name == "inspect_candidate":
            exact(output, "layout_version candidate_id checks pending")
            allow(type(output["layout_version"]) is int)
            candidate({k: v for k, v in output.items() if k != "layout_version"})
            brief["summary"] = output
        elif name == "plan_demand":
            allow(self.role.name == "Analyst" and self.reads is not None and not result["published"]
                  and self.reads.matches("Analyst", task, versions, name, result, self.permissions))
            brief["planning"] = self.planning_view(output, versions)
        elif name in ("search_knowledge", "read_evidence"):
            allow(self.role.name == "Analyst" and self.reads is not None and self.permissions.evidence
                  and self.reads.matches("Analyst", task, versions, name, result, self.permissions))
            brief.update(knowledge_projection(name, output, self.permissions.evidence))
        elif name == "prediction_dictionary":
            exact(output, "fields")
            exact(output["fields"], "type level known scope functional_zone")
            # Only the allowed argument codes, never the backing asset or its counts.
            choices = {k: list(v.keys()) for k, v in output["fields"].items()}
            allow(all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", code)
                      for codes in choices.values() for code in codes))
            brief["choices"] = choices
        elif name in ("audit_program", "journey_stations"):
            subset(output, "stations draft_version rooms audit")
            stations = output["stations"]
            subset(stations, "patient staff clean dirty specimen medicine")
            for rows in stations.values():
                allow(type(rows) is list)
                for room in rows:
                    text(room)
            brief["stations"] = stations
            if name == "audit_program" and "draft" in result["published"]:
                audit = output["audit"]
                subset(audit, "issues departments daily first_peak")
                if issue_codes(audit["issues"]):
                    allow(not stations)
                    brief.update(self.details(name, result, audit["issues"], task, versions))
        elif name in ("read_predictions", "predict_access"):
            predictions(output)
        elif name == "read_commission":
            exact(output, "project versions revision")
            self.document("project", output["project"])
            versions = output["versions"]
            allow(not result["published"] and type(versions) is dict
                  and set(versions) == {"project", "revision", *self.role.writes}
                  and all(type(v) is int and v >= 0 for v in versions.values())
                  and versions["project"] > 0)
            if output["revision"] is not None:
                self.document("revision", output["revision"])
            brief.update(status="ok", versions={k: versions[k] for k in ("project", "revision")})
        elif name == "request_revision":
            exact(output, "target source_version")
        elif name == "publish_brief":
            exact(output, "draft_version room_count journey_count")
        elif name == "compare_organizations":
            allow(self.role.name == "Topology" and self.reads is not None and not result["published"]
                  and self.reads.matches("Topology", task, versions, name, result, self.permissions))
            exact(output, "brief_version comparison")
            allow(output["brief_version"] == versions["brief"])
            brief["comparison"] = checked_comparison(output["comparison"])
        elif name in ("publish_topology", "publish_design_organization"):
            exact(output, "links reviewed unreviewed")
        else:
            raise Denied("disclosure_denied")
        return brief

    def messages(self, messages, tools):
        try:
            allow(len(messages) == 2 and messages[0] == {"role": "system", "content": self.prompt})
            exact(messages[1], "role content")
            allow(messages[1]["role"] == "user" and type(messages[1]["content"]) is str)
            source = decode(messages[1]["content"])
            subset(source, "goal data versions task validation receipts discussion recovery")
            original = source["data"]["project"]
            allow(TASK.fullmatch(source["task"]) and "project" in source["data"])
            data = {key: self.document(key, item, source=source["data"]) for key, item in source["data"].items()}
            if self.role.name == "Lead":
                allow(source["goal"] == original["commission"])
            if "source_sha256" in original and source["goal"] == original["commission"]:
                source["goal"] = data["project"]["commission"]
            text(source["goal"])
            if self.role.name != "Lead":
                # A gap check has exactly one delegated goal, even in offline preview.
                allow(source["goal"] in self.goals or
                      (self.reads is None and not self.permissions.gap_stage
                       and source["goal"] == data["project"]["commission"]))
            versions = source["versions"]
            if "supplements" in original:
                allow(versions["project"] == 1 + len(original["supplements"]))
            allow(versions.keys() <= set(self.role.reads + self.role.writes)
                  and all(type(v) is int and v >= 0 for v in versions.values())
                  and all(versions[k] > 0 for k in data))
            # Verify both documents before omitting the exact draft frozen into this brief.
            if self.role.name == "Lead" and "draft" in data and "brief" in data:
                frozen = source["data"]["brief"]
                if (frozen["draft_version"] == versions["draft"]
                        and encode(source["data"]["draft"]) == encode({
                            k: v for k, v in frozen.items() if k not in ("journeys", "draft_version")})):
                    del data["draft"]
            if self.reads is not None:
                allow(versions.keys() == set(self.role.reads + self.role.writes))
                self.reads.check_task(self.role.name, source["task"], source["goal"], outbound=True)
                self.reads.check_scope(self.role.name, source["task"], self.permissions)
            context = dict(goal=source["goal"], data=data, versions=versions, task=source["task"])
            if self.role.name == "Lead" and self.permissions.project_view:
                # The verified commission remains the sole text of the assignment.
                context["goal"] = "依据 data.project.commission 及本版补充协调设计和验收。"
            if self.permissions.service_trials and self.role.name in ("Lead", "Analyst"):
                context["service_trials"] = (
                    "用户授权自主试算缺失的开诊时长和服务效率。写明依据、适用范围和待核事项，"
                    "不得覆盖原委托。先保存有依据的首批负荷与假设，再续补房表和行程。")
            if tools and not self.permissions.parallel:
                context["tool_policy"] = "每次回复最多调用一个工具，收到回执后再决定下一步。"
            if "recovery" in source:
                allow(self.permissions.autonomous and source["recovery"] in BREAKS)
                context["recovery"] = source["recovery"]
                if tools and source["recovery"] in {"design_cycle", "handoff_loop", "no_progress",
                                                    "unresolved_feedback", "repeated_discussion"}:
                    context["tool_policy"] += "检测到重复。依据现有成果采取不同的有效行动，无法推进时说明阻断并停止。"
            discussion = source.get("discussion", [])
            if self.reads is not None:
                allow(self.reads.confirms_inbox(self.role.name, source["task"], discussion))
            if discussion:
                peers = participants(self.permissions.tools)
                allow(self.reads is not None and all(m["sender"] in peers and m["to"] in peers
                      and self.role.name in ("Lead", m["sender"], m["to"]) for m in discussion))
                context["discussion"] = discussion
            expected = turn_tools(self.role, self.permissions, reads=self.reads, context=source)
            allow(encode(tools) == encode(expected))
            for tool in expected:
                if tool["function"]["name"] == "search_knowledge":
                    query = tool["function"]["parameters"]["properties"]["query"]
                    clean_strings(query.get("enum", []))
            if "validation" in source:
                allow(self.permissions.diagnostic_scope == "role_context_tools_same_role_validation")
                diagnostics(source["validation"], [tool["function"]["parameters"] for tool in expected])
                context["validation"] = source["validation"]
            if "receipts" in source:
                allow(type(source["receipts"]) is list and len(source["receipts"]) <= 8)
                context["receipts"] = [self.receipt(rec, task=source["task"], versions=versions)
                                       for rec in source["receipts"]]
                for item in context["receipts"]:
                    for key, value in (item["published"] | item.get("versions", {})).items():
                        allow(value <= versions[key])
                if (self.reads is not None and len(source["receipts"]) == 1
                        and source["receipts"][0]["name"] != "delegate"):
                    context["receipts"].extend(self.reads.supplement(
                        self.role.name, source["task"], versions, self.permissions,
                        source["receipts"][0], context["receipts"][0]))
            if (self.role.name == "Analyst" and self.reads is not None and self.permissions.project_view
                    and "plan_demand" in self.permissions.tools["Analyst"]):
                saved = self.reads.planning(source["task"], self.project, versions["project"], self.permissions)
                if saved and saved["prior"]:
                    trials = [dict(department=k, scenario=v) for k, v in sorted(saved["prior"].items())]
                    clean_strings(trials)
                    context["prior_trials"] = trials
                if saved and not any("planning" in r for r in context.get("receipts", ())):
                    planning = self.planning_view(saved["output"], versions)
                    if "draft" in data:
                        # Current room coverage and floor facts are already in the verified draft.
                        for key in ("functions", "demand", "scenarios"):
                            planning.pop(key, None)
                    context["planning"] = planning
            return [messages[0], {"role": "user", "content": encode(context).decode()}]
        except (TypeError, ValueError, AttributeError, KeyError, IndexError, RecursionError) as exc:
            raise Denied("disclosure_denied") from exc


def policies(roles, prompts, permissions, project, *, reads=None):
    schemas = {t.name: t.schema for role in roles.values() for t in role.tools}
    writes = {name: role.writes for name, role in roles.items()}
    goals = delegation_goals(roles["Lead"], permissions.tools, replying=participants(permissions.tools))
    clean_strings(goals)
    # All projections in this session share the same immutable project and supplement history.
    version = 1 + len(project.get("supplements", ()))
    contract = bind(project, version)
    if permissions.project_view is not None:
        visible = commissioning(project, survey=True)
        if visible != project:
            # A redaction must never change a fact or reappear via a derived receipt.
            projected = bind(visible, version)
            projected["project"] = contract["project"]
            allow(encode(projected) == encode(contract))
    return {name: Disclosure(roles[name], prompts[name], permissions, fingerprint(project), schemas,
                             writes, reads, tuple(goals.get(name, ())), contract)
            for name in permissions.tools}
