from email.message import Message
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.model import ApiyiModel, decode, encode
from core.store import Store
from mediplan import graph_config, mediplan
from test_requirements import create, delegate, example_brief, publish
from test_runtime import ScriptedModel, call, finish, reply


def execute(tmp_path, model, goal, **options):
    path = tmp_path / "probe.sqlite3"
    config = graph_config(str(uuid4()))
    store = Store(path)
    with SqliteSaver.from_conn_string(str(path)) as saver, tracing_context(enabled=False):
        graph = mediplan(model, store, checkpointer=saver, **options)
        events = [event for _, event in graph.stream(goal, config, stream_mode="custom", subgraphs=True, version="v1")]
        return graph.get_state(config).values, events


def test_exact_duplicate_publishing_assignment_does_not_start_second_child(tmp_path):
    model = ScriptedModel(delegate("draft"), create(0, 0, example_brief()), publish(0, 1), finish(),
                          delegate("draft"), finish())
    goal = {"goal": "Create and deliver formal brief", "task_type": "requirements", "task_scope": {"operation": "draft"}}
    state, events = execute(tmp_path, model, goal)
    assert state["status"] == "completed"
    assert len([event for event in events if event["kind"] == "delegated"]) == 1
    receipts = [decode(item["content"]) for item in state["messages"] if item["role"] == "tool"]
    assert receipts[1]["error"]["code"] == "duplicate_assignment"
    assert str(receipts[0]["data"]["task_id"]) in receipts[1]["error"]["message"]
    assert state["completion_result"]["artifact"]["revision"] == 1


def test_rejected_payload_is_not_resent_and_a_changed_payload_can_publish(tmp_path, monkeypatch):
    original = Store.publish
    publications = []

    def observe(self, operation_id, **options):
        if options["key"] == "design_brief":
            publications.append(options["request"])
        return original(self, operation_id, **options)

    monkeypatch.setattr(Store, "publish", observe)
    invalid = {"expected_revision": 0, "draft_revision": 1, "issue_responses": [
        {"issue_id": "00000000-0000-0000-0000-000000000000", "change": "Unknown issue"},
    ]}
    rejected = reply(call("publish_design_brief", invalid, "reject-first"))
    repeat = reply(call("publish_design_brief", dict(reversed(list(invalid.items()))), "reject-repeat"))
    model = ScriptedModel(delegate("draft"), create(0, 0, example_brief()), rejected, repeat,
                          publish(0, 1), finish(), finish())
    goal = {"goal": "Deliver an ordinary new brief", "task_type": "requirements", "task_scope": {"operation": "draft"}}
    state, events = execute(tmp_path, model, goal)
    assert state["status"] == "completed"
    assert len(publications) == 2
    results = [event["receipt"] for event in events
               if event.get("receipt", {}).get("tool") == "publish_design_brief"]
    assert [item.get("error", {}).get("code") for item in results] == [
        "invalid_issue_response", "repeated_tool_error", None]


def test_changed_invalid_parameters_report_the_same_precondition_failure(tmp_path):
    rejected = [
        reply(call("publish_design_brief", {
            "expected_revision": 0, "draft_revision": 1,
            "issue_responses": [{"issue_id": str(uuid4()), "change": "Respond to issue"}],
        }, f"unknown-{index}"))
        for index in range(3)
    ]
    read_issues = reply(call("read_state", {"keys": ["design_issues"]}, "check-issue-register"))
    model = ScriptedModel(delegate("draft"), create(0, 0, example_brief()), rejected[0], read_issues, *rejected[1:],
                          publish(0, 1), finish(), finish())
    goal = {"goal": "Deliver an ordinary brief", "task_type": "requirements", "task_scope": {"operation": "draft"}}
    state, events = execute(tmp_path, model, goal)
    rejected_receipts = [event["receipt"] for event in events
                         if event.get("receipt", {}).get("error", {}).get("code") == "invalid_issue_response"]
    first, second, last = rejected_receipts
    assert "execution_feedback" not in first and "execution_feedback" not in second
    feedback = last["execution_feedback"]
    assert feedback["kind"] == "repeated_precondition_failure"
    assert feedback["evidence_call_ids"] == ["unknown-0", "unknown-1", "unknown-2"]
    assert feedback["occurrences"] == 3
    assert feedback["scope"]["design_brief_draft"]["revision"] == 1
    sent = [decode(message["content"])["execution_feedback"] for messages, _ in model.requests
            for message in messages if message.get("tool_call_id") == "unknown-2"]
    assert sent and all(item == feedback for item in sent)
    assert state["status"] == "completed"
    assert state["completion_result"]["artifact"]["revision"] == 1


def test_an_updated_issue_register_allows_exact_arguments_to_be_checked_again(tmp_path):
    invalid = {"expected_revision": 0, "draft_revision": 1, "issue_responses": [
        {"issue_id": str(uuid4()), "change": "Check the registered issue"},
    ]}

    def update_register(_):
        Store(tmp_path / "probe.sqlite3").seed({"design_issues": {"issues": {}}})
        return reply(call("publish_design_brief", invalid, "after-register-update"))

    model = ScriptedModel(delegate("draft"), create(0, 0, example_brief()),
                          reply(call("publish_design_brief", invalid, "before-register-update")),
                          update_register, publish(0, 1), finish(), finish())
    goal = {"goal": "Draft and publish", "task_type": "requirements", "task_scope": {"operation": "draft"}}
    state, events = execute(tmp_path, model, goal)
    failures = [event["receipt"]["error"] for event in events
                if event.get("receipt", {}).get("tool") == "publish_design_brief" and not event["receipt"]["ok"]]
    assert [error["code"] for error in failures] == ["invalid_issue_response", "invalid_issue_response"]
    assert [error["scope"]["design_issues"]["revision"] for error in failures] == [0, 1]
    assert state["status"] == "completed"


def test_direct_deepseek_adapter_uses_official_model_and_token_limit():
    model = ApiyiModel.from_agent_config({"AGENT_MODEL": "deepseek-flash", "BaseURL": "https://api.deepseek.com",
                                         "API_KEY": "fixture", "AGENT_MAX_INPUT_TOKENS": "24000",
                                         "AGENT_MAX_OUTPUT_TOKENS": "3000"})
    assert model.provider == "deepseek"
    assert model.token_reservation == 27000
    usage = {"prompt_tokens": 15, "completion_tokens": 3, "total_tokens": 18, "prompt_cache_hit_tokens": 4}
    first = {"choices": [{"delta": {"content": "Ready"}, "finish_reason": None}]}
    final = {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": usage}
    response = BytesIO(("".join(f"data: {encode(packet)}\n\n" for packet in (first, final))
                        + "data: [DONE]\n\n").encode())
    response.headers = Message()
    response.headers["Content-Type"] = "text/event-stream"
    with patch("core.model.build_opener") as opener:
        transport = opener.return_value.open
        transport.return_value = response
        result = model.complete([{"role": "user", "content": "Probe"}], [], lambda _: None)
    request = transport.call_args.args[0]
    body = decode(request.data)
    assert request.full_url == "https://api.deepseek.com/chat/completions"
    assert body["model"] == "deepseek-flash" and body["max_tokens"] == 3000
    assert body["thinking"] == {"type": "disabled"}
    assert body["stream_options"] == {"include_usage": True}
    assert result["usage"] == usage


def test_repeated_schema_rejections_give_the_model_a_chance_to_recover(tmp_path):
    invalid = {"keys": []}
    attempts = [reply(call("read_state", invalid, f"invalid-{i}")) for i in range(3)]
    model = ScriptedModel(*attempts, reply(call("read_state", {"keys": ["area_memo"]}, "valid")), finish())
    goal = {"goal": "Read the area memo", "task_type": "read_state", "task_scope": {"keys": ["area_memo"]}}
    state, events = execute(tmp_path, model, goal)
    assert state["status"] == "completed"
    receipts = [event["receipt"] for event in events if event["kind"] == "tool_result"]
    assert [receipt.get("error", {}).get("code") for receipt in receipts] == [
        "invalid_input", "repeated_tool_error", "repeated_tool_error", None, None]
    assert receipts[2]["execution_feedback"]["error_code"] == "invalid_input"
    assert receipts[2]["error"]["original_call_id"] == "invalid-0"


def test_persistent_rejections_still_stop_at_the_shared_resource_boundary(tmp_path):
    model = ScriptedModel(*(reply(call("read_state", {"keys": []}, f"invalid-{i}")) for i in range(3)))
    goal = {"goal": "Read an area memo", "task_type": "conversation", "task_budget": 3}
    state, events = execute(tmp_path, model, goal)
    assert state["status"] == "limit_reached" and state["stop_reason"] == "task_budget"
    assert len(model.requests) == 3
    assert events[-1]["budget"] == {"limit": 3, "used": 3, "remaining": 0}
