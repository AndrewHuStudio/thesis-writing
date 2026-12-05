"""Correlate wire events. Each instance belongs to exactly one backend request."""

import hashlib
from integrations.crew_events import CrewToolEvents
from domain.floor_draft import fingerprint as content_version


def output_version(result):
    if not isinstance(result, dict):
        return None
    for key in ("draft", "topology", "handoff", "report", "research", "cases", "standards", "agent_analysis"):
        if isinstance(value := result.get(key), dict):
            return value.get("checksum") or content_version(value)
    return content_version(result) if result else None


class ExecutionEvents:
    def __init__(self, output, ids, raw_request, mode=None):
        keys = ("session_id", "turn_id", "invocation_id", "parent_task_id")
        if not isinstance(ids, dict) or not all(isinstance(ids.get(k), str) and 0 < len(ids[k]) <= 200 for k in keys):
            raise ValueError("任务标识无效。")
        self.ids = {k: ids[k] for k in keys}
        self.ids["input_version"] = hashlib.sha256(raw_request.encode()).hexdigest()
        self.output = output
        self.calls = {}
        self.tools = CrewToolEvents(mode)
        self.sequence = 0

    def active_invocation(self, agent):
        return next((call for call, (role, _) in reversed(self.calls.items()) if role == agent), None)

    def __call__(self, item):
        self.sequence += 1
        trace = dict(self.ids, sequence=self.sequence)
        item = dict(item, execution=trace)
        edge = item.get("handoff")
        owner = self.ids["invocation_id"]
        if edge and "from" in edge:
            call = edge.get("invocation_id", edge["id"])
            returning = item.get("event") in ("returned", "failed") or edge["to"] == "plan_workflow"
            agent = edge["from" if returning else "to"]
            if returning:
                owner = call
                _, version = self.calls.pop(call, (None, None))
            else:
                version = edge.get("input_version")
                self.calls[call] = (agent, version)
            item["handoff"] = dict(edge, invocation_id=call, parent_task_id=self.ids["invocation_id"])
            if not returning:
                parent = self.active_invocation(edge["from"]) or self.ids["invocation_id"]
                item["handoff"]["parent_invocation_id"] = edge.get("parent_invocation_id") or parent
            if version:
                item["handoff"]["input_version"] = version
            if returning and (version := output_version(item.get("result"))):
                item["handoff"]["output_version"] = version
        elif item.get("kind") == "stage":
            agent = "requirements" if item.get("stage") == "task" else item.get("stage")
            call = item.get("task_ref") or self.active_invocation(agent)
            if call in self.calls:
                _, version = self.calls[call]
                version = item.get("specialist_input_version", version)
                self.calls[call] = (agent, version)
                item.update(task_ref=call)
                owner = call
                if version:
                    item["task_input_version"] = version
            if event := item.pop("crew_tool", None):
                item.update(kind="crew_tool", crew_tools=[dict(event, owner_id=event.get("owner_id") or owner)])
        if tool_events := self.tools.observe(item, owner):
            item["crew_tools"] = tool_events
        if item["kind"] == "result":
            trace["output_version"] = output_version({k: v for k, v in item.items() if k != "execution"})
        self.output(item)
