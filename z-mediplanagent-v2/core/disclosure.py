"""Closed, per-role projection of the current turn at the last JSON boundary."""
from dataclasses import dataclass
import re
import unicodedata

from .authority import Permissions
from .contracts import ROLES, Role
from .data import Denied, decode, encode, fingerprint, require
from .engine import CORRECTABLE, ReadState, delegation_goals, describe
from .site import check_boundaries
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
           "turning_and_equipment_access", "professional_code_review"}
PRIVATE = re.compile(
    r"[\x00-\x08\x0b-\x1f\\@{}]|https?:|file:|www\.|://|[A-Za-z]:/|(?:^|\s)/\w|"
    r"\.(?:dwg|dxf|3dm|pdf|sqlite|db|json|env|png|jpg)\b|"
    r"langsmith|traceback|stacktrace|bearer|password|secret|token|api[_ -]?key|cookie|"
    r"latitude|longitude|GPS|定位(?!置)|地理位置|位置(?:坐标|分享|链接|信息)|经纬度?|经度|纬度|坐标系|"
    r"地址|街道|路\d+号|省.{0,12}市|市.{0,12}区|"
    r"身份证|住址|病历号|手机号?|联系方式|联系人|姓名|电话|邮箱|患者名|微信|"
    r"(?:\d[\s-]*){7}|[+-]?\d+\.\d{4,}\s*[,，]\s*[+-]?\d+\.\d{4,}|"
    r"\[\s*[-\d.]+\s*[,，]\s*[-\d.]+|[a-z0-9+/]{80,}", re.I)
HASH = re.compile("[0-9a-f]{64}")
TASK = re.compile("[0-9a-f]{32}")
ISSUES = {
    "numeric_range", "positive_number", "nonnegative_number", "missing", "nonnegative_integer",
    "missing_or_duplicate_department", "missing_evidence", "share_above_one", "share_mismatch",
    "reciprocal_mismatch", "hourly_shortage", "outside_one_day", "daily_shortage",
    "unassigned_positions", "total_mismatch", "duplicate", "inverted_area", "duplicate_access",
    "unavailable_station", "repeated_station", "invalid_pair", "unauthorized_passage",
    "unknown_or_repeated_candidate", "review_door_disagreement", "entrance_mismatch", "entrance_access",
}


def allow(condition):
    require(condition, "disclosure_denied")


def exact(obj, fields):
    allow(type(obj) is dict and obj.keys() == set(fields.split()))


def subset(obj, fields):
    allow(type(obj) is dict and obj.keys() <= set(fields.split()))


def text_issue(value):
    if type(value) is not str or not value.strip():
        return "blank"
    if len(value) > 8000:
        return "length"
    normalized = unicodedata.normalize("NFKC", value)
    if PRIVATE.search(normalized) or any(unicodedata.category(c) == "Cf" for c in value):
        return "restricted"
    return None


def text(value):
    allow(text_issue(value) is None)


def clean_strings(value):
    if type(value) is str:
        text(value)
    elif type(value) is list:
        for item in value:
            clean_strings(item)
    elif type(value) is dict:
        for item in value.values():
            clean_strings(item)


def coordinates(pair):
    allow(type(pair) is list and len(pair) == 2
          and all(type(v) in (int, float) and abs(v) < 10000 for v in pair))


def commissioning(project):
    exact(project, "commission layout_site")
    text(project["commission"])
    site = project["layout_site"]
    exact(site, "units redline buildable entrances")
    allow(site["units"] == "m")
    for ring in (site["redline"], site["buildable"]):
        require(type(ring) is list and len(ring) == 7, "seven_points_required")
        for point in ring:
            coordinates(point)
        require(ring[-1] == ring[0], "closure_required")
    check_boundaries(site)
    for entry in site["entrances"]:
        coordinates(entry["point"])
        text(entry["id"])
        text(entry["role"])
    return project


def candidate(item):
    exact(item, "candidate_id checks pending")
    allow(HASH.fullmatch(item["candidate_id"]) and type(item["checks"]) is dict
          and item["checks"].keys() == CHECKS and all(v is True for v in item["checks"].values())
          and type(item["pending"]) is list and set(item["pending"]) <= PENDING)


def layout_summary(item):
    exact(item, "project_version brief_version topology_version status blocked candidates conflicts")
    allow(item["status"] == "feasible" and item["blocked"] is False and item["conflicts"] == []
          and type(item["candidates"]) is list and item["candidates"])
    for key in ("project_version", "brief_version", "topology_version"):
        allow(type(item[key]) is int and item[key] > 0)
    for row in item["candidates"]:
        candidate(row)
    return item


def predictions(data):
    subset(data, "method implementation run_sha256 seed split_sha256 taxonomy_version training_pairs "
           "training_plans asset_sha256 relation candidates spaces brief_version brief_digest")
    allow(data["method"] == "Frequency" and data["relation"] == "same_floor_direct_person_access")
    allow(type(data["candidates"]) is list and type(data["brief_version"]) is int)
    for row in data["candidates"]:
        exact(row, "a b score type_support signature_support")
        text(row["a"])
        text(row["b"])
        allow(type(row["score"]) in (int, float) and 0 <= row["score"] <= 1)
        allow(all(type(row[k]) is int and row[k] >= 0 for k in ("type_support", "signature_support")))
    return {key: data[key] for key in ("method", "relation", "candidates", "brief_version")}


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


def issue_codes(issues):
    allow(type(issues) is list)
    codes = []
    for issue in issues:
        subset(issue, "path code owner expected actual difference department rooms required_positions "
               "shortfall actor room available id a b required")
        allow(issue["code"] in ISSUES)
        if issue["code"] not in codes:
            codes.append(issue["code"])
    return codes


def issue_details(issues, schema, role):
    """Only fixed schema positions and bounded deltas from the issuing tool."""
    rows = {}
    for issue in issues:
        path, code = issue["path"], issue["code"]
        allow(declared_path(path, schema) and issue.get("owner", role) == role)
        row = dict(path=path, code=code)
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
    if category in {"invalid_input", "invalid_journey", "invalid_organization", "unbalanced_program"}:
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

    @property
    def tools(self):
        return describe(self.role, self.permissions.tools)

    def document(self, key, data):
        allow(key in READS[self.role.name] and key in self.role.reads)
        if key == "project":
            allow(fingerprint(data) == self.project)
            return commissioning(data)
        if key == "layout":
            exact(data, "brief_version topology_version rationale status candidates conflicts measurements "
                  "project_version task_id blocked summary")
            summary = layout_summary(data["summary"])
            allow(all(data[k] == summary[k] for k in summary if k != "candidates")
                  and [c["id"] for c in data["candidates"]]
                  == [c["candidate_id"] for c in summary["candidates"]])
            for raw, visible in zip(data["candidates"], summary["candidates"]):
                allow(all(encode(raw["receipt"][k]) == encode(v) for k, v in visible.items()))
            return summary
        if key == "predictions":
            return predictions(data)
        if key in ("draft", "brief"):
            fields = "project_version basis rooms assumptions audit"
            exact(data, fields + (" journeys draft_version" if key == "brief" else ""))
            result = {k: v for k, v in data.items() if k != "audit"}
            self.arguments("audit_program", {k: result[k] for k in fields.split()[:-1]})
            if key == "brief":
                self.arguments("publish_brief", {k: result[k] for k in ("draft_version", "journeys")})
            return result
        if key == "topology":
            exact(data, "brief_version predictions_version reviews strategy links entrances "
                  "project_version brief_digest method")
            allow(type(data["project_version"]) is int and data["method"] == "Frequency")
            result = {k: v for k, v in data.items() if k not in ("brief_digest", "method", "project_version")}
            self.arguments("publish_topology", result)
            return result | {"project_version": data["project_version"], "method": data["method"]}
        if key == "revision":
            exact(data, "target source source_version reason affected target_key replace_version")
            self.arguments("request_revision", {k: data[k] for k in (
                "target", "source", "source_version", "reason", "affected")})
            return {k: data[k] for k in ("target", "source", "source_version", "affected")}
        raise Denied("disclosure_denied")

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
            exact(result, "role task published")
            allow(self.role.name == "Lead" and result["role"] in ROLES[1:] and TASK.fullmatch(result["task"]))
            self.permissions.check(result["role"], ())
            published = result["published"]
            allow(type(published) is dict and published.keys() <= set(self.writes[result["role"]])
                  and published.keys() <= set(self.role.reads)
                  and all(type(v) is int and v > 0 for v in published.values()))
            allow(self.reads is not None and self.reads.confirms(task, result))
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
            brief.update(correction(result["error"], output))
            if brief.get("issues"):
                allow(output.get("owner", self.role.name) == self.role.name)
                brief.update(self.details(name, result, output["issues"], task, versions))
            return brief
        if name == "solve_layout":
            brief["summary"] = layout_summary(output)
        elif name == "inspect_candidate":
            exact(output, "layout_version candidate_id checks pending")
            allow(type(output["layout_version"]) is int)
            candidate({k: v for k, v in output.items() if k != "layout_version"})
            brief["summary"] = output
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
        elif name == "publish_topology":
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
            subset(source, "goal data versions task validation receipts")
            text(source["goal"])
            allow(TASK.fullmatch(source["task"]) and "project" in source["data"])
            data = {key: self.document(key, item) for key, item in source["data"].items()}
            if self.role.name == "Lead":
                allow(source["goal"] == data["project"]["commission"])
            else:
                # Standalone previews use the approved commission. Live child turns
                # are bound to the same role-specific choices offered to Lead.
                allow(source["goal"] in self.goals or
                      (self.reads is None and source["goal"] == data["project"]["commission"]))
            versions = source["versions"]
            allow(versions.keys() <= set(self.role.reads + self.role.writes)
                  and all(type(v) is int and v >= 0 for v in versions.values())
                  and all(versions[k] > 0 for k in data))
            if self.reads is not None:
                allow(versions.keys() == set(self.role.reads + self.role.writes))
                self.reads.check_task(self.role.name, source["task"], source["goal"], outbound=True)
                self.reads.check_scope(self.role.name, source["task"], self.permissions)
            context = dict(goal=source["goal"], data=data, versions=versions, task=source["task"])
            expected = describe(self.role, self.permissions.tools, reads=self.reads, context=context)
            allow(encode(tools) == encode(expected))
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
            return [messages[0], {"role": "user", "content": encode(context).decode()}]
        except (TypeError, ValueError, AttributeError, KeyError, IndexError, RecursionError) as exc:
            raise Denied("disclosure_denied") from exc


def policies(roles, prompts, permissions, project, *, reads=None):
    schemas = {t.name: t.schema for role in roles.values() for t in role.tools}
    writes = {name: role.writes for name, role in roles.items()}
    goals = delegation_goals(roles["Lead"], permissions.tools)
    clean_strings(goals)
    return {name: Disclosure(roles[name], prompts[name], permissions, fingerprint(project), schemas,
                             writes, reads, tuple(goals.get(name, ())))
            for name in permissions.tools}
