import argparse
import json
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser(description="Verify F03 on the local production preview.")
parser.add_argument("width", type=int, choices=[320, 390, 400, 550, 1440])
parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[2] / "workspace/acceptance/f03-source-strip")
args = parser.parse_args()
OUTPUT = args.output
OUTPUT.mkdir(parents=True, exist_ok=True)
URL = "http://127.0.0.1:4174/"


def send(page, prompt):
    index = page.locator('.chat-turn').count()
    composer = page.get_by_role("textbox", name="询问 MediPlan")
    composer.fill(prompt)
    composer.press("Enter")
    return page.locator(".chat-turn").nth(index)


def expect_fits(page, locator):
    box = locator.bounding_box()
    width = page.viewport_size["width"]
    assert box and box["x"] >= 0 and box["x"] + box["width"] <= width + 1, box
    assert page.locator(".chat-scroll").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")


def verify_source_scroll(page, strip):
    original = page.viewport_size
    page.set_viewport_size({"width": original["width"], "height": 540})
    chat = page.locator(".chat-scroll")
    chat.evaluate("el => { el.scrollTop = 0 }")
    strip.hover()
    top = chat.evaluate("el => el.scrollTop")
    assert strip.evaluate("el => getComputedStyle(el).scrollbarWidth === 'none' && el.offsetHeight === el.clientHeight")
    bounds = strip.bounding_box()
    assert bounds
    x, y = bounds["x"], bounds["y"] + 24
    page.mouse.move(x + bounds["width"] - 20, y)
    page.mouse.down()
    page.mouse.move(x + 20, y, steps=10)
    page.mouse.up()
    assert strip.evaluate("el => el.scrollLeft") > 40
    expect(page.get_by_role("dialog", name="来源预览")).to_have_count(0)
    strip.evaluate("el => { el.scrollLeft = 0 }")
    page.keyboard.down("Shift")
    try:
        page.mouse.wheel(0, 90)
    finally:
        page.keyboard.up("Shift")
    page.wait_for_function("document.querySelector('.answer-source-strip').scrollLeft > 40")
    assert chat.evaluate("el => el.scrollTop") == top

    strip.evaluate("el => { el.scrollLeft = 0 }")
    page.mouse.wheel(1200, 0)
    page.wait_for_function("""() => {
      const el = document.querySelector('.answer-source-strip');
      return el.scrollLeft >= el.scrollWidth - el.clientWidth - 1;
    }""")
    assert chat.evaluate("el => el.scrollTop") == top

    left = strip.evaluate("el => el.scrollLeft")
    page.mouse.wheel(0, 150)
    page.wait_for_function("(top) => document.querySelector('.chat-scroll').scrollTop > top", arg=top)
    assert strip.evaluate("el => el.scrollLeft") == left
    strip.evaluate("el => { el.scrollLeft = 0 }")
    page.set_viewport_size(original)
    chat.evaluate("el => { el.scrollTop = 0 }")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": args.width, "height": 1080 if args.width == 1440 else 840}, has_touch=args.width != 1440)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("""(() => {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText: async text => { window.testClipboard = text } }
      });
      window.citationLeaks = [];
      new MutationObserver(() => {
        for (const body of document.querySelectorAll('.answer-body')) {
          if (body.textContent.includes('{{cite:')) window.citationLeaks.push(body.textContent);
        }
      }).observe(document, { childList: true, characterData: true, subtree: true });
    })()""")
    assert page.goto(URL, wait_until="networkidle").ok

    case_turn = send(page, "帮我研究一下医院门诊的空间配置，并给出设计建议。")
    case = case_turn.locator(".answer")
    cards = case.locator(".answer-source-card")
    strip = case.locator(".answer-source-strip")
    expect(cards).to_have_count(5)
    expect(case.locator(".answer-source-more")).to_have_count(0)
    expect(case.get_by_text("滚动查看更多资料", exact=False)).to_have_count(0)
    expect(case.locator(".answer-suggestions")).to_be_visible(timeout=12000)
    expect(case.locator(".answer-citation")).to_have_count(3)
    expect(case.locator(".answer-citation").nth(1)).to_have_text("建筑案例 +2")
    expect(case).to_have_attribute("aria-busy", "false")
    expect_fits(page, case)

    sizes = cards.evaluate_all("nodes => nodes.map(node => [node.offsetTop, node.offsetWidth, node.offsetHeight])")
    assert len(set(tuple(size) for size in sizes)) == 1 and sizes[0][1] == 184, sizes
    expect_fits(page, strip)
    verify_source_scroll(page, strip)
    page.mouse.move(0, 0)
    page.screenshot(path=OUTPUT / f"case-answer-{args.width}.png", animations="disabled")

    suggestions = case.locator(".answer-suggestions")
    metrics = suggestions.locator("button").evaluate_all("""buttons => buttons.map(button => ({
      height: button.offsetHeight, padding: getComputedStyle(button).paddingBlockStart
    }))""")
    assert all(row == {"height": 34, "padding": "6px"} for row in metrics), metrics
    assert suggestions.locator("ul").evaluate("el => getComputedStyle(el).rowGap") == "0px"
    if args.width == 320:
        label = suggestions.locator("button > span").first
        original = label.text_content()
        label.evaluate("(el, text) => { el.textContent = text.repeat(3) }", original)
        assert suggestions.locator("button").first.evaluate("el => el.offsetHeight > 34 && el.scrollHeight <= el.clientHeight + 1")
        expect_fits(page, suggestions)
        label.evaluate("(el, text) => { el.textContent = text }", original)
    suggestions.evaluate("el => el.scrollIntoView({block: 'center'})")
    suggestions.screenshot(path=OUTPUT / f"suggestions-{args.width}.png", animations="disabled")
    group = case.locator('.answer-citation[data-source-ids="strada,parkland,uconn"]')
    preview = page.get_by_role("dialog", name="来源预览")
    if args.width == 1440:
        group.hover()
        expect(preview).to_be_visible()
        preview.hover()
        expect(preview).to_be_visible()
        page.locator(".chat-header").hover()
        expect(preview).to_have_count(0)
    group.press("Enter")
    expect(preview).to_be_visible()
    expect(preview.locator("li")).to_have_count(3)
    expect(case.locator('.answer-source-card[data-source-id="strada"]')).to_have_attribute("data-current", "true")
    expect(case.locator('.answer-source-card[data-source-id="uconn"]')).to_have_attribute("data-current", "true")
    expect(preview.get_by_role("link", name="打开原网页").first).to_have_attribute("href", "https://www.wba-architects.com/strada")
    expect(preview.get_by_role("link", name="打开原网页").first).to_have_attribute("target", "_blank")
    expect_fits(page, preview)
    if args.width in (1440, 390):
        page.screenshot(path=OUTPUT / f"citation-preview-{args.width}.png", animations="disabled")
    if args.width == 1440:
        original = "https://www.wba-architects.com/strada"
        page.context.route(original, lambda route: route.fulfill(body="Case navigation fixture"))
        with page.expect_popup() as opened:
            preview.get_by_role("link", name="打开原网页").first.click()
        tab = opened.value
        tab.wait_for_url(original)
        tab.close()
    page.keyboard.press("Escape")
    expect(preview).to_have_count(0)
    expect(group).to_be_focused()
    paper_citation = case.locator('.answer-citation[data-source-ids="ulrich-2008"]')
    paper_citation.press("Enter")
    paper = case.locator('.answer-source-card[data-source-id="ulrich-2008"]')
    expect(paper).to_have_attribute("data-current", "true")
    expect(preview).to_contain_text("循证医疗建筑设计研究综述")
    assert paper.evaluate("""card => {
      const box = card.getBoundingClientRect();
      const viewport = card.parentElement.getBoundingClientRect();
      return box.left >= viewport.left - 1 && box.right <= viewport.right + 1;
    }""")
    page.keyboard.press("Escape")
    expect(preview).to_have_count(0)
    paper.click()
    expect(preview).to_contain_text("循证医疗建筑设计研究综述")
    page.keyboard.press("Escape")
    expect(preview).to_have_count(0)

    case.get_by_role("button", name="复制回复").click()
    expect(case.get_by_role("status")).to_have_text("已复制回复")
    clipboard = page.evaluate("window.testClipboard")
    assert "门诊空间配置与案例比较" in clipboard and "参考资料" in clipboard
    assert "https://www.wba-architects.com/strada" in clipboard
    assert "PDF 第 25 页" in clipboard and "{{cite:" not in clipboard

    composer = page.get_by_role("textbox", name="询问 MediPlan")
    composer.fill("请保留我写好的现场条件。")
    case.get_by_role("button", name="基于上述分析编制门诊设计任务书").click()
    expect(composer).to_be_focused()
    expect(composer).to_have_value(re.compile(
        r"^请保留我写好的现场条件。\n\n请基于上述分析编制门诊设计任务书"
    ))
    expect(page.locator(".chat-turn")).to_have_count(1)

    norm_turn = send(page, "请做门诊用房规范分析。")
    norm = norm_turn.locator(".answer")
    expect(norm.locator(".answer-suggestions")).to_be_visible()
    expect(norm.locator(".answer-source-card")).to_have_count(1)
    expect(norm.locator(".answer-citation")).to_have_count(1)
    norm.locator(".answer-citation").click()
    expect(preview).to_contain_text("GB 51039-2014（2024 年版）")
    expect(preview).to_contain_text("5.2.2A · PDF 第 25 页")
    expect(preview).to_contain_text("预检分诊设施应靠近门诊入口")
    expect(preview.get_by_role("link")).to_have_count(0)
    if args.width == 390:
        page.screenshot(path=OUTPUT / "standard-preview-390.png", animations="disabled")
    preview.get_by_role("button", name="关闭来源预览").click()
    expect(norm.get_by_role("link", name="门诊部用房章节")).to_have_attribute("href", "https://gf.cabr-fire.com/article-69925.htm")
    expect(case.locator(".answer-citation")).to_have_count(3)
    expect(case.locator(".answer-suggestions li")).to_have_count(2)
    expect(norm.locator(".answer-suggestions li")).to_have_count(1)

    page.locator("input[type=file]").set_input_files({
        "name": "项目条件.txt", "mimeType": "text/plain", "buffer": b"local fixture"
    })
    brief_turn = send(page, "请编制门诊设计任务书。")
    brief = brief_turn.locator(".answer")
    expect(brief.locator(".answer-suggestions")).to_be_visible()
    expect(brief.locator(".answer-source-card")).to_have_count(2)
    expect(brief.locator(".answer-body table")).to_be_visible()
    expect(brief.get_by_role("cell", name="162", exact=True)).to_be_visible()
    expect(brief.locator("code")).to_have_text("OPD-01")
    expect(brief.locator(".answer-body ul li")).to_have_count(2)
    expect_fits(page, brief.locator(".table-scroll"))
    if args.width < 500:
        assert brief.locator(".table-scroll").evaluate("el => el.scrollWidth > el.clientWidth")
    if args.width in (1440, 390):
        brief.locator(".table-scroll").evaluate("el => el.scrollIntoView({block: 'center'})")
        page.screenshot(path=OUTPUT / f"brief-table-{args.width}.png", animations="disabled")
    brief.locator('.answer-citation[data-source-ids="attachment-1"]').click()
    expect(preview).to_contain_text("项目条件.txt")
    expect(preview).to_contain_text("未读取附件内容")
    expect(preview.get_by_role("link")).to_have_count(0)
    page.keyboard.press("Escape")

    ordinary = send(page, "你好")
    expect(ordinary.locator(".reply-markdown")).to_contain_text("你好")
    expect(ordinary.locator(".answer-sources, .answer-suggestions")).to_have_count(0)
    expect(page.locator(".chat-turn")).to_have_count(4)
    stop = page.get_by_role("button", name="停止模拟执行")
    expect(stop).to_have_count(0)
    cancelled = send(page, "请做门诊建筑案例研究。")
    expect(cancelled.locator(".answer")).to_have_attribute("aria-busy", "true")
    stop.click()
    expect(cancelled.get_by_role("status")).to_have_text("已停止模拟执行")
    expect(cancelled.locator(".answer")).to_have_attribute("aria-busy", "false")
    expect(cancelled.locator(".answer-suggestions, .answer-actions")).to_have_count(0)
    assert not errors, errors
    assert not page.evaluate("window.citationLeaks"), "A raw citation marker was rendered"
    result = {"width": args.width, "scenarios": ["case", "standard", "brief", "ordinary"],
              "turn_isolation": True, "copy": True, "draft_preserved": True,
              "cancelled_answer": True, "external_target_verified": args.width == 1440,
              "hidden_scrollbar": True, "mouse_drag": True, "shift_wheel": True, "native_horizontal_wheel": True, "vertical_wheel": True,
              "single_row_cards": 5, "suggestion_row_px": metrics[0]["height"], "errors": errors}
    (OUTPUT / f"chrome-{args.width}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    browser.close()
