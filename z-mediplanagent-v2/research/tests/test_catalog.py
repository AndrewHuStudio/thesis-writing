from research.knowledge.catalog import group_tables, nearby_text, text_index


def source_table(page, number, continuation=False):
    return {"evidence": {"page": page, "id": f"{page:04d}-0001"},
            "captions": [{"text": f"{'续' if continuation else ''}表 {number}"}],
            "continues_previous": continuation}


def test_table_continuation_keeps_both_sources_without_guessing():
    first, other = source_table(59, "6.4.1"), source_table(59, "6.4.5")
    other["evidence"]["id"] = "0059-0002"
    next_page = source_table(60, "6.4.1", continuation=True)
    unlinked = source_table(62, "6.4.5", continuation=True)
    assert group_tables([first, other, next_page, unlinked]) == [[first, next_page], [other], [unlinked]]
    appendix_first = source_table(112, "1D")
    appendix_next = source_table(113, "1d", continuation=True)
    assert group_tables([appendix_first, appendix_next]) == [[appendix_first, appendix_next]]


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
