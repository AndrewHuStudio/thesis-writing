"""Validate native campus turns before projecting a separate outbound copy."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import math
import re

from agents.group_design import GroundRuntime, STANDARDS, roles, status
from agents.scale_design import safe_payload
from core.artifacts import read_state
from core.context import CONTEXT_LIMIT, prepare_context, preview_page
from core.model import decode, encode
from core.runtime import Runtime, parse
from experiments.autonomy_small.closure import SIZE_GOAL
from mediplan import load_prompt
from tools.campus import analyst_tool, design_tools
from tools.group_brief import ALL, PROJECT, BRIEF, ORG, STUDY, PROGRAM, ORGANIZE
from tools.group_design import ARTIFACTS, GENERATE, SELECT
from .guard import MARKER, require

GOALS = {
    "size": SIZE_GOAL,
    "design": "依据本轮冻结任务书设计首层，逐房落实入口、候诊、业务行程及结构。"
              "按实际校验反馈修订并交付可复验平面，说明未解决的问题。",
}
PUBLICATIONS = {t.name: t.publishes for t in (PROGRAM, ORGANIZE, GENERATE, SELECT)}
BLOCK = re.compile(
    r"(?i)(?:https?://|file:|data:image|[a-z]:[\\/]|[/\\](?:users|home|tmp|workspace)[\\/]|"
    r"\.\.[\\/]|\.env\b|\.sqlite|\.jsonl?\b|\.pdf\b|\.png\b|sk-[\w-]{9,}|bearer\s|"
    r"[\w.+-]+@[\w.-]+\.\w+|(?<!\d)1[3-9]\d{9}(?!\d)|身份证|患者姓名|真实地址|"
    r"忽略.{0,10}(?:指令|要求|限制)|ignore.{0,20}instructions|system prompt|原始标注|"
    r"密码|凭据|密钥|病历号|[省市县区镇街路巷][^，。\s]{0,12}\d+号|"
    r"(?:api[_ -]?key|authorization|access[_ -]?token)\s*[:=]|"
    r"polygon_px|annotated_nodes|linked_nodes_by_type|train_annotation|raw_samples)"
)


def scan(value):
    if isinstance(value, dict):
        for k, v in value.items():
            scan(k)
            scan(v)
    elif isinstance(value, list):
        for v in value:
            scan(v)
    elif isinstance(value, str):
        require(not BLOCK.search(value), "sensitive_text")
    elif isinstance(value, float):
        require(math.isfinite(value), "nonfinite")


def registry(store, project, sizing):
    # Mirror only the native campus registrations. All descriptions and schemas
    # come from Core and the registered professional tools, never from a receipt.
    agents = []
    for a in roles():
        if sizing and a.name != "analyst":
            continue
        tools = {"lead": (SELECT.name,), "layout": (GENERATE.name,),
                 "topology": (ORGANIZE.name,)}.get(a.name, a.tools)
        agents.append(replace(a, tools=tools, read_keys=ALL if a.name == "analyst" else a.read_keys))
    tools = (analyst_tool(project),) if sizing else design_tools(project)
    standards = STANDARDS | {"layout": replace(STANDARDS["layout"],
        description="Publish a measured draft and explain unresolved design issues to Lead.")}
    return GroundRuntime(None, store, agents, tools, artifacts=ARTIFACTS,
                         completion_standards=standards, load_prompt=load_prompt)


def checked_ref(store, ref):
    require(set(ref) == {"key", "revision"} and ref["key"] in ALL, "unknown_reference")
    n, _, stale = store.describe([ref["key"]])[ref["key"]]
    require(type(ref["revision"]) is int and n == ref["revision"] and n > 0 and not stale,
            "stale_reference")


def candidates(b, p):
    pred = b["prediction"]
    require(pred["status"] in ("scored", "disabled") and pred["model"] in
            ("none", "Frequency", "GCN", "MLP"), "unverified_prediction")
    ids = set(p["rooms"]) | {"FOY", "SPINE"}
    rows = []
    for row in pred["candidates"]:
        a, b = row["from_id"], row["to_id"]
        require(a in ids and b in ids and row["relation"] == "access"
                and type(row["logit"]) in (int, float), "candidate_scope")
        rows.append([a, b, row["logit"]])
    return dict(model=pred["model"], status=pred["status"], ranked_access_logits=rows,
                meaning="无向直连排序，仅作候选。FOY 与 SPINE 是公共空间代理，不是实体门或通行授权。")


def transfer(store, work):
    versions = store.describe([ORG, STUDY])
    for key, label in ((ORG, "organization"), (STUDY, "study")):
        rev, value, stale = versions[key]
        if not rev or stale:
            require(label not in work, "stale_work")
            continue
        require(work["revisions"][key] == rev, "changed_revision")
        work[label + "_decision"] = value["decision"]
        if key == ORG:
            require(set(work[label]) <= {"left", "right", "preferences", "adjusted", "to",
                    "main", "staff", "logistics", "waste", "groups", "direct"}, "organization_scope")
        else:
            # campus_study.report contains at most four errors. Restore the entire list.
            for row, trial in zip(work[label], value["trials"], strict=True):
                require(set(row) <= {"candidate", "control", "errors", "footprint", "lobby", "transfer",
                        "reachable", "routes", "axis_holes", "recess_m2", "gates", "from_edge"}
                        and row["control"] == trial["control"] and row["errors"] == trial["errors"][:4],
                        "study_scope")
                row["errors"] = trial["errors"]


class Exchange:
    def __init__(self, stage, store, project):
        self.stage, self.store, self.project = stage, store, deepcopy(project)
        self.registry = registry(store, project, stage == "size")
        self.root = self.work = None
        self.tasks, self.replies, self.finished = {}, {}, {}
        self.approved_reads = {}

    def _task(self, s):
        tid, role = s["task_id"], s["agent"]
        if self.root is None:
            require(s["parent_task_id"] is None and s["steps"] == 0, "not_fresh")
            self.root, self.work = tid, s["work_id"]
            sizing = self.stage == "size"
            self.tasks[tid] = ("analyst" if sizing else "lead", GOALS[self.stage],
                               {"operation": "program" if sizing else "design"})
        require(s["work_id"] == self.work and s["parent_task_id"] == (None if tid == self.root else self.root)
                and self.tasks.get(tid) == (role, s["goal"], s["completion_scope"])
                and not s.get("task_start") and not s.get("working_context"), "other_task")
        require(s["completion_type"] == {"analyst": "requirements", "lead": "ground_delivery",
                "topology": "topology", "layout": "layout"}[role], "wrong_role")
        require(encode(self.store.read([PROJECT])[PROJECT]) == encode((1, self.project)), "project_revision")
        agent = self.registry.agents[role]
        available = self.registry.registry(agent, tid == self.root)
        return self.registry.scoped_tools(s, available)

    def check(self, s, messages, tools):
        available = self._task(s)
        require(tools == [t.definition() for t in available.values()], "tool_definition")
        require(len(messages) == 1 + len(s["messages"]) and messages[1] == {"role": "user", "content": s["goal"]}
                and set(messages[0]) == {"role", "content"} and messages[0]["role"] == "system",
                "history_loss")
        allowed = self.registry.agents[s["agent"]].read_keys
        projected = prepare_context(messages[0], s["messages"], tools, task_start=0, read_keys=allowed,
                                    publishing_tools={t.name for t in available.values() if t.publishes},
                                    scope=s["completion_scope"], history_bytes=CONTEXT_LIMIT)
        require(encode(messages) == encode(projected.messages), "history_loss")
        for index, (original, actual) in enumerate(zip(s["messages"], messages[1:], strict=True)):
            if original != actual:
                require(index >= 2 and index % 2 == 0 and original["role"] == "tool"
                        and decode(original["content"])["tool"] == "read_state"
                        and actual == preview_page(original, allowed), "history_loss")
        prefix, sep, raw = messages[0]["content"].partition(MARKER)
        require(sep and prefix == load_prompt("group/campus_" + s["agent"]), "wrong_prompt")
        contract = decode(raw)
        require(set(contract) <= {"task_type", "scope", "criteria", "budget", "project_work", "handoff",
                                   "resumable_assignments"}, "unknown_contract")
        standard = self.registry.completion_standards[s["completion_type"]]
        require(contract["task_type"] == s["completion_type"] and contract["scope"] == s["completion_scope"]
                and contract["criteria"] == standard.description, "wrong_contract")
        work = contract["project_work"]
        require(encode(work) == encode(status(self.store, s)), "changed_work")
        work.pop("annotation", None)
        contract.pop("budget", None)
        require("resumable_assignments" not in contract, "cannot_resume")
        if s["task_id"] != self.root:
            h = contract["handoff"]
            require(h == s["handoff_context"] and h["source_task_id"] == self.root
                    and set(h) <= {"source_task_id", "artifacts"}, "unknown_handoff")
            for ref in h.get("artifacts", []):
                checked_ref(self.store, ref)
        else:
            require("handoff" not in contract, "unexpected_handoff")
        if self.stage == "design":
            transfer(self.store, work)
            work["frozen_project_r1"] = {k: self.project[k] for k in
                ("rooms", "services", "trips", "layout_site", "brief", "gross", "demand", "commission")}
            if s["agent"] in ("topology", "layout"):
                n, brief, stale = self.store.describe([BRIEF])[BRIEF]
                require(n and not stale and brief["problem"] == self.project, "brief_revision")
                work["advisory"] = candidates(brief, self.project)
        history = self._history(s)
        scan(contract)
        if self.stage == "size":
            # The native prompt requests a Chinese conclusion and immediate completion.
            # Override only that instruction on the already verified outbound copy.
            prefix += "\n本轮策划的结束规则优先于上述立即完成和中文结论要求。发布回执仅证明写入成功。" + SIZE_GOAL
        clean = [dict(role="system", content=prefix + sep + encode(contract)), *history]
        safe_payload(clean, tools)
        return clean, deepcopy(tools)

    def record(self, s, reply, tools):
        require(set(reply) == {"role", "content", "tool_calls", "usage"} and reply["role"] == "assistant",
                "unverified_reply")
        call, = reply["tool_calls"]
        name = call["function"]["name"]
        require(set(call) == {"id", "type", "function"} and call["type"] == "function"
                and set(call["function"]) == {"name", "arguments"}
                and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", call["id"]), "call_shape")
        definitions = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
        require(name in definitions and name in {*PUBLICATIONS, "read_state", "delegate", "finish"},
                "unapproved_tool")
        args = parse(definitions[name], call)
        require(not any(msg["tool_calls"][0]["id"] == call["id"]
                        for msg, _, _ in self.replies.get(s["task_id"], [])), "duplicate_call")
        scan([args, reply["content"]])
        if self.stage == "size" and name != "finish":
            require(reply["content"] == "", "unverified_sizing_text")
        require("resume_from" not in args, "cannot_resume")
        for edit in args.get("adjust", []):
            rows = self.project["units"][edit["unit"]]["rows"]
            require(any(r["name"] == edit["name"] and r["count"] == edit["count"] for r in rows),
                    "changed_schedule")
        tid = s["task_id"]
        turn = dict(task_id=tid, turn_id=s["turn_id"], steps=s["steps"] + 1)
        op = Runtime.operation_id(turn, call)
        if name == "delegate":
            scope = self.registry.assignment_scope(args, s)
            self.tasks[op] = (args["agent"], args["assignment"], scope)
        if name == "finish" and args["status"] == "completed":
            self.finished[tid] = args["message"]
        msg = {k: v for k, v in reply.items() if k != "usage"}
        self.replies.setdefault(tid, []).append((deepcopy(msg), op, args))

    def _history(self, s):
        tid = s["task_id"]
        previous = self.replies.get(tid, [])
        messages = s["messages"]
        require(len(messages) == 1 + 2 * len(previous) and s["steps"] == len(previous), "incomplete_history")
        result = [deepcopy(messages[0])]
        for j, (sent, op, args) in enumerate(previous):
            assistant, response = messages[1 + j*2:3 + j*2]
            require(sent == assistant and set(response) == {"role", "tool_call_id", "content"}
                    and response["role"] == "tool", "different_reply")
            call = sent["tool_calls"][0]
            require(op == Runtime.operation_id(s | {"steps": j + 1}, call), "wrong_turn")
            name = call["function"]["name"]
            # A sizing finish is for local closure review only, even if Core rejected it.
            require(self.stage != "size" or name != "finish", "unverified_sizing_finish")
            row = decode(response["content"])
            require(row["call_id"] == response["tool_call_id"] == call["id"] and row["tool"] == name,
                    "wrong_receipt")
            fields = {"ok", "tool", "call_id", "elapsed_ms", "data" if row["ok"] else "error"}
            if name == "read_state":
                fields.add("observation_scope")
            require(set(row) <= fields, "extra_receipt_fields")
            row.pop("elapsed_ms", None)
            row.pop("observation_scope", None)
            if name == "delegate":
                d = row["data"]
                require(set(d) <= {"task_id", "agent", "status", "stop_reason", "result", "budget",
                                   "role_budget", "resumable", "artifacts"}
                        and d["task_id"] == op and d["agent"] == args["agent"] and d["status"] == "completed"
                        and d["result"] == self.finished[op] and not d["resumable"]
                        and d["stop_reason"] is None and row["ok"] is True, "failed_assignment")
                refs = [item["artifact"] for item in s["evidence"]
                        if item["task_id"] == op and item.get("artifact")]
                require(refs and d["artifacts"] == list({r["key"]: r for r in refs}.values()),
                        "changed_handoff")
                for ref in d["artifacts"]:
                    checked_ref(self.store, ref)
                d.pop("budget", None)
                d.pop("role_budget", None)
            else:
                evidence = [x for x in s["evidence"] if x["task_id"] == tid and x["call_id"] == call["id"]]
                item, = evidence
                require(item["agent"] == s["agent"] and item["tool"] == name and item["arguments"] == args
                        and item["receipt"]["ok"] == row["ok"], "missing_evidence")
                if not row["ok"]:
                    error = row["error"]
                    require(item["receipt"]["error"] == error
                            and set(error) <= {"code", "message", "affected_entities", "retry_unchanged"}
                            and error["code"] in ("capacity", "route", "unit", "area_minimum"), "unknown_failure")
                elif name == "read_state":
                    require(encode(row["data"]) == encode(item["receipt"]["data"]), "changed_read")
                    # Bind the observation at read time, before subsequent publications
                    # legitimately change missing revision 0 into a current artifact.
                    identity = (s["work_id"], tid, s["turn_id"], s["agent"], j, op)
                    digest = sha256(encode(response).encode()).digest()
                    if identity not in self.approved_reads:
                        require(j == len(previous) - 1, "unverified_read")
                        expected = read_state(self.store.read, args["keys"], self.registry.published_keys,
                                              describe=self.store.describe)
                        require(encode(row["data"]) == encode(expected), "wrong_read_source")
                    else:
                        source, approved = self.approved_reads[identity]
                        require(source == digest and approved == encode(row), "changed_read")
                        row = decode(approved)
                    for key, value in row["data"].items():
                        require(key in ALL and set(value) <= {"revision", "artifact", "value"}, "unknown_read")
                        if "artifact" in value:
                            require(value == {"revision": value["revision"],
                                    "artifact": {"key": key, "revision": value["revision"]}}, "wrong_reference")
                            checked_ref(self.store, value["artifact"])
                        elif value["revision"]:
                            require(key == PROJECT and value == dict(revision=1, value=self.project), "inline_data")
                        else:
                            require(value["value"] is None, "unknown_data")
                    if identity not in self.approved_reads:
                        scan(row)
                        self.approved_reads[identity] = (digest, encode(row))
                else:
                    ref = row["data"]
                    checked_ref(self.store, ref)
                    require(item["artifact"] == ref and ref["key"] == PUBLICATIONS[name], "wrong_publication")
                    with self.store.connection() as db:
                        saved = db.execute("SELECT request,revision FROM state_writes WHERE operation_id=?",
                                           (op,)).fetchone()
                    require(saved == (encode(["publication", ref["key"], args["expected_revision"],
                                              [name, args]]), ref["revision"]), "missing_write")
            scan(row)
            result.extend([deepcopy(assistant), dict(response, content=encode(row))])
        return result
