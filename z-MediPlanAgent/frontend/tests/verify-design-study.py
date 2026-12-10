import argparse
import json
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser(description="Verify the outpatient design Mock from its home shortcuts.")
parser.add_argument("width", type=int)
parser.add_argument("focus", choices=["plan", "brief", "review"])
parser.add_argument("--prompt", help="Send a written request instead of using the shortcut.")
args = parser.parse_args()
output = Path(__file__).resolve().parents[2] / "workspace/acceptance/f04-plan-decision-pager"
output.mkdir(parents=True, exist_ok=True)
shortcut, heading, follow_up = {
    "plan": ("生成门诊平面", "约 3,000 m² 医院门诊设计策划", "推敲两套门诊平面组织方案"),
    "brief": ("编制设计任务书", "约 3,000 m² 医院门诊设计任务书", "细化各分区的房间清单"),
    "review": ("优化设计方案", "约 3,000 m² 医院门诊方案复核", "复核患者与后勤的交叉点"),
}[args.focus]


def no_page_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert page.locator(".chat-scroll").evaluate("el => el.scrollWidth <= el.clientWidth + 1")


def screenshot(page, stage, anchor=None):
    if anchor:
        anchor.evaluate("el => el.scrollIntoView({block: 'start'})")
    page.mouse.move(0, 0)
    page.screenshot(path=output / f"{args.width}-{stage}.png", animations="disabled")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=True, channel="chrome")
    page = browser.new_page(viewport={"width": args.width, "height": 1080 if args.width > 1000 else 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("""new MutationObserver(() => {
      if (document.querySelector('.answer-body')?.textContent.includes('{{cite:')) window.citeLeak = true;
    }).observe(document, {childList: true, subtree: true, characterData: true})""")
    assert page.goto("http://127.0.0.1:4174/", wait_until="networkidle").ok
    home = page.get_by_role("region", name="MediPlan 首页")
    editor = page.get_by_role("textbox", name="询问 MediPlan")
    if args.prompt:
        editor.fill(args.prompt)
    else:
        home.get_by_role("button", name=shortcut).click()
        expect(editor).to_have_value(re.compile(r"3000㎡"))
    expect(page.locator(".chat-turn")).to_have_count(0)
    screenshot(page, "01-home")
    editor.press("Enter")

    turn = page.locator(".chat-turn").first
    expect(turn.locator(".chat-user")).to_contain_text(args.prompt or "3000㎡")
    screenshot(page, "01-message", turn.locator(".chat-user"))
    expect(page.locator(".chat-header")).to_contain_text("模拟运行")
    crew = turn.locator(".chat-crew")
    research = turn.locator(".chat-tool > summary").filter(has_text="搜索建筑案例")
    expect(research).to_be_visible(timeout=9000)
    research.click()
    search = turn.locator('.chat-tool-step').filter(has_text="搜索建筑案例")
    expect(search).to_have_attribute("data-state", "running")
    call_id = search.get_attribute("data-call-id")
    card = crew.locator(f'.ui-acrc__node[data-call-id="{call_id}"]')
    expect(card).to_have_attribute("data-status", "active")
    expect(search).to_have_attribute("data-state", "done")
    expect(card).to_have_attribute("data-status", "done")
    search.get_by_text("查看 4 个案例").click()
    expect(search.get_by_role("link")).to_have_count(4)
    expect(search.get_by_role("link", name="VA Kernersville 门诊中心")).to_have_attribute(
        "href", "https://www.perkinseastman.com/projects/va-kernersville-health-care-center/"
    )
    norm = turn.locator(".chat-tool-step").filter(has_text="检索医疗建筑规范")
    norm.get_by_text("查看 1 项资料").click()
    expect(norm).to_contain_text("5.2.2A")
    screenshot(page, "02-search-results", research)
    no_page_overflow(page)

    answer = turn.locator(".answer")
    decision = page.locator(".decision-card")
    question, receipt = {
        "plan": ("你希望采用哪种门诊建设定位？", "已确认模拟场地 · 用地面积 4,800 ㎡ · 可建面积 3,000 ㎡"),
        "brief": ("哪些功能需要优先配置？", "检验与采样"),
        "review": ("是否将后勤流线分设列为设计条件？", "同意分设后勤流线"),
    }[args.focus]
    expect(decision.get_by_role("heading", level=2)).to_have_text(question, timeout=30000)
    expect(answer).to_have_count(0)
    page.wait_for_function("""() => {
      const heading = document.querySelector('.decision-heading')
      const layer = heading?.closest('.decision-layer')
      return layer && heading.getBoundingClientRect().top >= layer.getBoundingClientRect().top
    }""")
    screenshot(page, "02-decision")
    if args.focus == "plan":
        pager = decision.get_by_role("navigation", name="切换待决事项")
        expect(pager).to_contain_text("1/3")
        first = decision.get_by_role("button", name=re.compile("综合门诊"))
        second = decision.get_by_role("button", name=re.compile("专科门诊"))
        first.click()
        expect(first).to_have_attribute("aria-pressed", "true")
        second.click()
        expect(second).to_have_attribute("aria-pressed", "true")
        expect(first).to_have_attribute("aria-pressed", "false")
        expect(turn.locator(".chat-decision-receipt")).to_have_count(0)
        decision.get_by_role("button", name="下一项决策").click()
        expect(pager).to_contain_text("2/3")
        prefer_sample = decision.get_by_role("button", name=re.compile("检验与采样"))
        prefer_sample.click()
        decision.get_by_role("button", name="上一项决策").click()
        expect(second).to_have_attribute("aria-pressed", "true")
        screenshot(page, "02-positioning-selected")
        if args.width < 400:
            positioning = "综合门诊并加强老年友好服务"
            decision.get_by_role("textbox", name="自定义回答").fill(positioning)
            expect(second).to_have_attribute("aria-pressed", "false")
        else:
            positioning = "专科门诊"
        decision.get_by_role("button", name="确认选择").click()
        expect(prefer_sample).to_have_attribute("aria-pressed", "true")
        decision.get_by_role("button", name=re.compile("门诊药房")).click()
        decision.get_by_role("button", name="确认所选功能").click()
        for boundary in ["红线", "退线"]:
            decision.get_by_role("button", name=f"选择{boundary}").click()
            decision.get_by_role("button", name="选取示例边界").click()
        screenshot(page, "02-site-confirmed")
        decision.get_by_role("button", name="确认并继续").click()
    elif args.focus == "brief":
        decision.get_by_role("button", name=re.compile("检验与采样")).click()
        decision.get_by_role("button", name="确认所选功能").click()
    else:
        decision.get_by_role("button", name="确认变更").click()
    expect(decision).to_have_count(0)
    expect(turn.locator(".chat-decision-receipt")).to_have_count(3 if args.focus == "plan" else 1)
    expect(turn.locator(".chat-decision-receipt").last).to_contain_text(receipt)

    expect(answer.locator(".answer-source-card")).to_have_count(10, timeout=38000)
    expect(answer).to_have_attribute("aria-busy", "true")
    expect(answer.get_by_role("heading", name=heading)).to_be_visible()
    screenshot(page, "03-streaming-reply", answer)
    expect(answer.get_by_role("button", name=follow_up)).to_be_visible(timeout=35000)
    expect(answer.get_by_role("heading", name="本轮人工确认")).to_be_visible()
    expect(answer.locator(".answer-body")).to_contain_text(receipt)
    if args.focus == "plan":
        expect(answer.locator(".answer-body")).to_contain_text(positioning)
        expect(answer.locator(".answer-body")).to_contain_text("检验与采样、门诊药房")
    expect(crew).not_to_have_attribute("open", "")
    crew.locator(":scope > summary").click()
    for role in ["Lead", "Analyst", "Topology", "Reviewer"]:
        expect(crew.locator('.ui-acrc__node[data-kind="agent"] .ui-acrc__name').get_by_text(role, exact=True)).to_be_visible()
    assert crew.locator('.ui-acrc__node[data-kind="tool"]').count() == 9
    for summary in turn.locator(".chat-tool > summary").all():
        if summary.locator('..').get_attribute('open') is None:
            summary.click()
    completed_calls = turn.locator('.chat-tool-step[data-state="done"]').evaluate_all("nodes => nodes.map(node => node.dataset.callId)")
    crew_calls = crew.locator('.ui-acrc__node[data-kind="tool"][data-status="done"]').evaluate_all("nodes => nodes.map(node => node.dataset.callId)")
    assert len(completed_calls) == 9 and set(completed_calls) == set(crew_calls)
    screenshot(page, "04-crew", crew.locator(":scope > summary"))
    crew.locator(":scope > summary").click()

    strip = answer.locator(".answer-source-strip")
    strip.evaluate("el => { el.scrollLeft = 0 }")
    strip.scroll_into_view_if_needed()
    box = strip.bounding_box()
    assert box
    y = box["y"] + 27
    start_x = box["x"] + box["width"] - 24
    page.mouse.move(start_x, y)
    page.mouse.down()
    page.mouse.move(box["x"] + 26, y, steps=12)
    page.mouse.up()
    assert strip.evaluate("el => el.scrollLeft") > 120
    preview = page.get_by_role("dialog", name="来源预览")
    expect(preview).to_have_count(0)
    strip.hover()
    page.keyboard.down("Shift")
    try:
        page.mouse.wheel(0, 2400)
    finally:
        page.keyboard.up("Shift")
    page.wait_for_function("""() => {
      const el = document.querySelector('.answer-source-strip');
      return el.scrollLeft >= el.scrollWidth - el.clientWidth - 1;
    }""")
    page.mouse.wheel(-2400, 0)
    page.wait_for_function("document.querySelector('.answer-source-strip').scrollLeft < 1")
    no_page_overflow(page)

    refs = answer.locator(".answer-citation")
    assert refs.count() >= 9
    assert answer.locator('.answer-citation[data-source-ids="gb51039-outpatient"]').count() == 2
    group = answer.locator('.answer-citation[data-source-ids="parkland,uconn"]')
    assert group.evaluate("""el => {
      const paragraph = el.closest('p');
      const after = document.createRange();
      after.setStartAfter(el);
      after.setEndAfter(paragraph.lastChild);
      return paragraph.contains(el) && after.toString().includes('建议把空间划分');
    }""")
    assert group.evaluate("el => getComputedStyle(el).display === 'inline-block'")
    group.press("Enter")
    expect(preview.get_by_role("link")).to_have_count(2)
    expect(answer.locator('[data-source-id="parkland"]')).to_have_attribute("data-current", "true")
    expect(answer.locator('[data-source-id="uconn"]')).to_have_attribute("data-current", "true")
    screenshot(page, "05-inline-citations")
    page.keyboard.press("Escape")
    expect(preview).to_have_count(0)
    expect(group).to_be_focused()

    tables = answer.locator(".table-scroll")
    expect(tables).to_have_count(2)
    expect(tables.last.get_by_role("cell", name="2,100", exact=True)).to_be_visible()
    expect(tables.last.get_by_role("cell", name="14%", exact=True)).to_be_visible()
    assert tables.last.get_by_role("row").count() == 7
    if args.width < 400:
        assert tables.last.evaluate("el => el.scrollWidth > el.clientWidth")
    screenshot(page, "06-area-table", tables.last)

    artifact = answer.get_by_role("region", name="模拟空间拓扑成果")
    expect(artifact).to_contain_text("Mock · 19 个空间 · 22 条关系")
    thumbnail = artifact.locator("svg.topology-thumbnail")
    expect(thumbnail.locator("[data-node]")).to_have_count(19)
    assert thumbnail.bounding_box()["height"] >= 190
    expect(thumbnail.locator("path.topology-edge")).to_have_count(22)
    screenshot(page, "07-topology-preview", artifact)
    opener = artifact.get_by_role("button", name="查看空间拓扑图谱")
    opener.click()
    dialog = page.get_by_role("dialog", name="空间拓扑图谱")
    expect(dialog).to_be_visible()
    graph = dialog.get_by_role("group", name="空间关系图")
    assert graph.bounding_box()["height"] >= 235
    waiting = graph.get_by_role("button", name="公共候诊")
    waiting.press("Enter")
    expect(dialog.locator(".topology-inspector")).to_contain_text("避免直接连通 · 污物暂存")
    expect(waiting).to_have_attribute("aria-pressed", "true")
    before = graph.get_attribute("viewBox")
    dialog.get_by_role("button", name="放大图谱").click()
    assert graph.get_attribute("viewBox") != before
    dialog.get_by_role("button", name="重置视图").click()
    initial = waiting.get_attribute("transform")
    point = waiting.locator(".topology-node-dot").bounding_box()
    assert point
    x, y = point["x"] + point["width"] / 2, point["y"] + point["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 34, y + 18, steps=12)
    expect(waiting).not_to_have_attribute("transform", initial)
    page.mouse.up()
    waiting.press("Enter")
    expect(dialog.locator(".topology-inspector")).to_contain_text("避免直接连通 · 污物暂存")
    screenshot(page, "08-topology-explorer")
    no_page_overflow(page)
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()
    expect(opener).to_be_focused()

    editor.fill("请保留现场测绘条件。")
    answer.get_by_role("button", name=follow_up).click()
    expect(editor).to_be_focused()
    expect(editor).to_have_value(re.compile(r"^请保留现场测绘条件。\n\n"))
    expect(page.locator(".chat-turn")).to_have_count(1)
    screenshot(page, "09-next-steps")
    no_page_overflow(page)
    assert not page.evaluate("window.citeLeak"), "A raw citation marker was displayed"
    assert not errors, errors
    result = {"width": args.width, "shortcut": shortcut, "decision": question, "receipt": receipt,
              "sources": 10, "case_findings": 4,
              "synced_tools": 9, "nodes": 19, "relations": 22, "browser_errors": errors}
    (output / f"{args.width}-checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    browser.close()
