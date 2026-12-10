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


def test_third_consecutive_schema_rejection_stops_the_cycle(tmp_path):
    invalid = {"keys": []}
    model = ScriptedModel(*(reply(call("read_state", invalid, f"invalid-{i}")) for i in range(3)))
    goal = {"goal": "Read the area memo", "task_type": "read_state", "task_scope": {"keys": ["area_memo"]}}
    state, events = execute(tmp_path, model, goal)
    assert state["status"] == "blocked"
    assert state["stop_reason"] == "repetition_stalled"
    assert [event["receipt"]["error"]["code"] for event in events if event["kind"] == "tool_result"] == [
        "invalid_input", "repeated_tool_error", "repetition_stalled"]
