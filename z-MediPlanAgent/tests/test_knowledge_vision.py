import hashlib
import json

from PIL import Image

from knowledge.ingestion.vision.catalog import Candidate, group_tables, nearby_text, text_index
from knowledge.ingestion.vision.pipeline import VisionRun, check_extraction, decisions, repair_review_keys


def source_table(page, number, continuation=False):
    return {"evidence": {"page": page, "id": f"{page:04d}-0001"},
            "captions": [{"text": f"{'续' if continuation else ''}表 {number}"}],
            "continues_previous": continuation}


def candidate(root, ID, page=4):
    image = root / f"{ID}.png"
    Image.new("RGB", (200, 200)).save(image)
    return Candidate(
        id=ID, source={"path": "books/sample.pdf", "sha256": "pdf-hash",
                       "profile": "room", "foundation_build": "build"},
        kind="drawing", policy="policy", units=({"unit_id": "unit"},),
        evidence=({"id": "0004-0001", "page": page, "bbox": [0, 0, 1, 1], "page_image": None,
                   "captions": [], "footnotes": [],
                   "crop": {"path": image.name, "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}},),
        context=({"id": "0004-0002", "text": "source text"},), table=None,
    )


def response():
    return {"semantic_summary": "图中有入口。",
            "image_facts": [{"statement": "左侧为入口", "evidence_ids": ["0004-0001"]}],
            "text_facts": [{"statement": "说明称为诊室", "evidence_ids": ["0004-0002"]}],
            "inferences": [], "uncertain_items": []}


def test_table_continuation_keeps_both_sources_without_guessing():
    first, other = source_table(59, "6.4.1"), source_table(59, "6.4.5")
    other["evidence"]["id"] = "0059-0002"
    next_page = source_table(60, "6.4.1", continuation=True)
    unlinked = source_table(62, "6.4.5", continuation=True)
    assert group_tables([first, other, next_page, unlinked]) == [[first, next_page], [other], [unlinked]]
    appendix_first = source_table(112, "1D")
    appendix_next = source_table(113, "1d", continuation=True)
    assert group_tables([appendix_first, appendix_next]) == [[appendix_first, appendix_next]]


def test_selection_rejects_contradictory_or_ambiguous_decision():
    results = decisions({"items": [
        {"id": "use", "grade": "A", "action": "enhance", "reason": "plan"},
        {"id": "miss", "grade": None, "action": "skip", "reason": "empty"},
        {"id": "bad", "grade": "C", "action": "enhance", "reason": "photo"},
        {"id": "dup", "grade": "B", "action": "skip", "reason": "first"},
        {"id": "dup", "grade": "B", "action": "enhance", "reason": "second"},
    ]}, {"use", "miss", "bad", "dup"})
    assert set(results) == {"use"}


def test_extraction_rejects_wrong_evidence_class(tmp_path):
    selected = candidate(tmp_path, "room")
    data = response()
    assert check_extraction(selected, data, {"semantic_summary"}) is None
    data["image_facts"][0]["evidence_ids"] = ["0004-0002"]
    assert check_extraction(selected, data, {"semantic_summary"}) == "invalid_image_facts_evidence"


def test_review_repairs_whitespace_only_for_known_evidence_ids():
    raw = {"text_ facts": [{"statement": "source", "evidence_ ids": ["0030-\n0001", "X Y"]}]}
    actual = repair_review_keys(raw, set(), {"0030-0001"})
    assert actual["text_facts"][0]["evidence_ids"] == ["0030-0001", "X Y"]


def test_guide_figure_uses_its_own_page_even_when_segmented_under_previous_case():
    wrong_case = {"unit_id": "previous_case", "kind": "section", "blocks": [
        {"kind": "text", "text": "Previous hospital", "evidence": {"id": "0172-0002", "page": 172}},
    ]}
    own_page = {"unit_id": "next_section", "kind": "section", "blocks": [
        {"kind": "text", "text": "Actual hospital", "evidence": {"id": "0174-0002", "page": 174}},
    ]}
    index = text_index({"previous_case": wrong_case, "next_section": own_page})
    assert [item["text"] for item in nearby_text(index, wrong_case, {"page": 174})] == ["Actual hospital"]
    assert nearby_text(index, wrong_case, {"page": 173}) == []


def test_checkpoint_reuses_identical_request_across_runs(tmp_path, monkeypatch):
    selected = candidate(tmp_path, "room")
    out = tmp_path / "vision"
    config = {"value": "value", "drawing": "- semantic_summary：", "table": "table", "evidence": "evidence"}
    calls = []

    def fake_request(base, key, model, payload):
        calls.append(model)
        system = payload["messages"][0]["content"]
        result = ({"items": [{"id": "S01", "grade": "A", "action": "enhance", "reason": "plan"}]}
                  if system == "value" else response())
        return {"ok": True, "status": 200}, json.dumps(result), json.dumps({"result": result})

    monkeypatch.setattr("knowledge.ingestion.vision.pipeline.request", fake_request)
    first = VisionRun(tmp_path, out, "https://example.test/v1", "key", "qwen4-max", "gemini-4-carbon",
                      1, 0, 5, config)
    screen = first.screen([selected])["room"]
    item = first.enhance(selected, screen)
    assert item["status"] == "enhanced"
    assert item["units"][0]["unit_id"] == "unit"
    assert len(calls) == 2
    resumed = VisionRun(tmp_path, out, first.base, first.key, first.model, first.review_model, 1, 0, 5, config)
    assert resumed.screen([selected])["room"] == screen
    assert resumed.enhance(selected, screen) == item
    assert len(calls) == 2
    revised = VisionRun(tmp_path, out, first.base, first.key, first.model, first.review_model, 1, 0, 5,
                        {**config, "evidence": "revision"})
    assert revised.screen([selected])["room"] == screen
    assert revised.cached_enhancement(selected, screen) is None


def test_transport_retry_preserves_each_attempt(tmp_path, monkeypatch):
    replies = iter([
        ({"ok": False, "status": 429}, None, '{"error":"rate_limit"}'),
        ({"ok": True, "status": 200}, '{"items":[]}', '{"choices":[]}'),
    ])
    monkeypatch.setattr("knowledge.ingestion.vision.pipeline.request", lambda *args: next(replies))
    monkeypatch.setattr("knowledge.ingestion.vision.pipeline.time.sleep", lambda seconds: None)
    out = tmp_path / "vision"
    run = VisionRun(tmp_path, out, "https://example.test/v1", "key", "qwen4-max", "gemini-4-carbon",
                    1, 1, 5, {})
    output, receipt = run.call("screen", run.model, {})
    assert output == '{"items":[]}'
    files = sorted((out / receipt).glob("*.json"))
    assert [json.loads(file.read_text("utf-8"))["event"]["status"] for file in files] == [429, 200]
