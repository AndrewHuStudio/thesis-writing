from email.message import Message
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4


from core.model import ApiyiModel, decode, encode
from core.store import Store
import pytest
from core.repeated_calls import reject_duplicate_assignment
from core.tools import ToolError
from test_requirements import BriefCheck, example_brief
from test_runtime import ToolCheck, runtime_for


def test_duplicate_assignment_rejected_only_while_publication_current(tmp_path):
    store = Store(tmp_path / "probe.sqlite3")
    draft = BriefCheck(store)
    draft.create(patch=example_brief())
    ref = draft.publish(0, 1)
    args = encode(dict(agent="analyst", assignment="Draft", task_scope=dict(operation="draft")))
    history = [(args, dict(ok=True, data=dict(status="completed", task_id="prior", artifacts=[ref])))]
    with pytest.raises(ToolError, match="prior") as failure:
        reject_duplicate_assignment(store, history, args, ("design_brief",))
    assert failure.value.code == "duplicate_assignment"
    store.commit("next", key="design_brief", expected_revision=1, value=example_brief())
    reject_duplicate_assignment(store, history, args, ("design_brief",))


def test_rejected_payload_is_cached_only_until_the_register_changes(tmp_path):
    store = Store(tmp_path / "probe.sqlite3")
    draft = BriefCheck(store)
    draft.create(patch=example_brief())
    responses = [dict(issue_id=str(uuid4()), change="Check the registered issue")]
    with patch.object(store, "publish", wraps=store.publish) as publish:
        first = draft.reject_publication("invalid_issue_response", 0, 1, issue_responses=responses)
        draft.reject_publication("repeated_tool_error", 0, 1, issue_responses=responses)
        assert publish.call_count == 1
        store.seed({"design_issues": {"issues": {}}})
        second = draft.reject_publication("invalid_issue_response", 0, 1, issue_responses=responses)
        assert publish.call_count == 2
        assert [error["scope"]["design_issues"]["revision"] for error in (first, second)] == [0, 1]
        draft.publish(0, 1)
        assert draft.completion()["artifact"]["revision"] == 1


def test_changed_parameters_report_same_precondition_failure(tmp_path):
    draft = BriefCheck(Store(tmp_path / "probe.sqlite3"))
    draft.create(patch=example_brief())
    receipts = []
    for i in range(3):
        if i == 1:
            draft.accepted("read_state", keys=["design_issues"])
        receipts.append(draft.execute("publish_design_brief", expected_revision=0, draft_revision=1,
                                      issue_responses=[dict(issue_id=str(uuid4()), change="Unknown")]))
    assert all(r["error"]["code"] == "invalid_issue_response" for r in receipts)
    assert all("execution_feedback" not in r for r in receipts[:2])
    feedback = receipts[-1]["execution_feedback"]
    assert feedback["kind"] == "repeated_precondition_failure"
    assert feedback["evidence_call_ids"] == [r["call_id"] for r in receipts]
    assert feedback["occurrences"] == 3 and feedback["scope"]["design_brief_draft"]["revision"] == 1
    draft.publish(0, 1)
    draft.completion()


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


def test_schema_rejection_feedback_allows_corrected_input_and_enforces_budget(tmp_path):
    lead = ToolCheck(runtime_for(Store(tmp_path / "probe.sqlite3")), "lead", "read_state", keys=["area_memo"])
    lead.state["task_step_limit"] = 3
    budget = lead.runtime.task_budget
    for code in ("invalid_input", "repeated_tool_error", "repeated_tool_error"):
        assert budget.claim(lead.state)[0]
        receipt = lead.execute("read_state", keys=[])
        assert receipt["error"]["code"] == code
    assert receipt["error"]["original_call_id"] == "1"
    assert receipt["execution_feedback"]["error_code"] == "invalid_input"
    assert budget.claim(lead.state) == (False, {"limit": 3, "used": 3, "remaining": 0})
    budget.extend(lead.state, 1)
    assert budget.claim(lead.state)[0]
    lead.accepted("read_state", keys=["area_memo"])
    lead.completion()
