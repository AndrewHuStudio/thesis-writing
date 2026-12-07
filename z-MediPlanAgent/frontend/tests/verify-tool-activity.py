import argparse
import json
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser(description="Verify F02 tool activity and receipts against a running Vite preview.")
parser.add_argument("width", type=int, choices=[320, 390, 1440])
parser.add_argument("--url", default="http://127.0.0.1:4174/")
parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[2] / "workspace/acceptance/f02-tool-steps")
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)


def tool_row(turn, label):
    return turn.locator(".chat-tool > summary").filter(has_text=label).locator("..")


def assert_icon(root, icon):
    expect(root.locator(f':scope > svg[data-icon="{icon}"]')).to_have_count(1)


def assert_tool(turn, label, icon):
    step = turn.locator(".chat-tool-step").filter(has=turn.page.get_by_text(label, exact=True))
    assert_icon(step.locator(".chat-tool-line"), icon)
    expect(step.locator(".execution-label")).to_have_text(label)
    call_id = step.get_attribute("data-call-id")
    card = turn.locator(f'.ui-acrc__node[data-kind="tool"][data-call-id="{call_id}"]')
    expect(card.locator(".ui-acrc__name")).to_have_text(label)
    assert_icon(card.locator(".ui-acrc__avatar"), icon)
    return step, card


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": args.width, "height": 1100 if args.width == 1440 else 820})
    errors = []
    external = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    missing_favicon = []
    def record_console(message):
        if message.type != "error":
            return
        if message.location["url"] == urljoin(args.url, "/favicon.ico") and "404" in message.text:
            missing_favicon.append(message.location["url"])
        else:
            errors.append(message.text)
    page.on("console", record_console)
    page.on("request", lambda request: external.append(request.url) if not request.url.startswith(args.url) else None)
    response = page.goto(args.url, wait_until="networkidle")
    assert response and response.ok
    editor = page.get_by_role("textbox", name="询问 MediPlan")
    editor.fill("请帮我生成一个医院门诊平面。")
    editor.press("Enter")
    first = page.locator(".chat-turn").first
    crew = first.locator(".chat-crew")
    assert_icon(crew.locator(":scope > summary"), "Network")

    research = tool_row(first, "检索医疗建筑规范")
    summary = research.locator(":scope > summary")
    assert_icon(summary, "BookOpen")
    expect(summary.locator('.chat-tool-state[data-state="running"] svg[data-icon="Loader"]')).to_be_visible()
    assert summary.locator('.chat-tool-state svg').evaluate("el => getComputedStyle(el).animationName") == "execution-spin"
    summary.press("Enter")
    expect(research).to_have_attribute("open", "")
    book, _ = assert_tool(first, "检索医疗建筑规范", "BookOpen")
    expect(book).to_have_attribute("data-state", "done")
    expect(book).to_have_text("检索医疗建筑规范", use_inner_text=True)
    expect(book.locator(".chat-tool-state")).to_have_count(0)
    expect(book.locator("[data-shimmer-active]")).to_have_count(0)
    expect(research.locator(".chat-tool-step")).to_have_count(2)
    expect(research.locator(".chat-tool-receipt, strong")).to_have_count(0)
    assert_tool(first, "搜索建筑案例", "Globe")
    expect(summary.locator('.chat-tool-state[data-state="done"] svg[data-icon="Check"]')).to_be_visible()
    summary.press("Enter")
    expect(research).not_to_have_attribute("open", "")

    area = tool_row(first, "计算空间面积")
    assert_icon(area.locator(":scope > summary"), "Calculator")
    area.locator(":scope > summary").click()
    assert_tool(first, "计算空间面积", "Calculator")
    assert_tool(first, "校验设计任务书", "FileText")
    area.locator(":scope > summary").click()

    gcn = tool_row(first, "读取领域先验图")
    expect(gcn.locator('.chat-tool-state[data-state="failed"] svg[data-icon="AlertCircle"]')).to_be_visible(timeout=15000)
    assert_icon(gcn.locator(":scope > summary"), "Database")
    gcn.locator(":scope > summary").click()
    assert_tool(first, "读取领域先验图", "Database")
    gcn_step, gcn_card = assert_tool(first, "调用 GCN 推理", "GitFork")
    gcn_call_id = gcn_step.get_attribute("data-call-id")
    problem = gcn_step.get_by_text("模拟推理服务超时", exact=True)
    expect(problem).to_be_hidden()
    diagnostic = gcn_step.locator('.chat-tool-failure > summary')
    diagnostic.press("Enter")
    expect(problem).to_be_visible()
    expect(gcn).to_have_attribute("open", "")
    expect(gcn.get_by_text("证据来源", exact=False)).to_have_count(0)
    if args.width == 390:
        gcn.locator(":scope > summary").evaluate("el => el.scrollIntoView({block: 'center'})")
        page.screenshot(path=args.output / "tool-error-390.png", animations="disabled")
    diagnostic.press("Space")
    expect(problem).to_be_hidden()
    gcn_card.click()
    dialog = page.get_by_role("dialog", name="调用 GCN 推理 详情")
    receipt = dialog.locator(".chat-tool-receipt")
    assert_icon(receipt, "GitFork")
    expect(receipt).to_have_attribute("data-call-id", gcn_call_id)
    expect(receipt).to_contain_text("Topology · 调用 GCN 推理")
    expect(receipt).to_contain_text("本次调用超时，等待模拟重试。")
    expect(receipt).to_contain_text("证据来源 · Mock · 调用 GCN 推理样例")
    expect(receipt).to_contain_text("错误 · 模拟推理服务超时")
    page.keyboard.press("Escape")
    gcn.locator(":scope > summary").click()

    retry = tool_row(first, "重试 GCN 推理")
    assert_icon(retry.locator(":scope > summary"), "RefreshCw")
    retry.locator(":scope > summary").click()
    retry_step, retry_card = assert_tool(first, "重试 GCN 推理", "RefreshCw")
    expect(retry_step).to_have_attribute("data-state", "done")
    expect(retry_step).to_have_text("重试 GCN 推理", use_inner_text=True)
    assert retry_step.get_attribute("data-call-id") != gcn_call_id
    retry_card.click()
    retry_dialog = page.get_by_role("dialog", name="重试 GCN 推理 详情")
    expect(retry_dialog).to_contain_text("重试来源 · 调用 GCN 推理")
    expect(retry_dialog).to_contain_text("返回候选连通关系。")
    if args.width == 1440:
        page.screenshot(path=args.output / "crew-retry-receipt-1440.png", animations="disabled")
    page.keyboard.press("Escape")
    assert_tool(first, "校验空间拓扑关系", "Workflow")
    retry.locator(":scope > summary").click()

    layout = tool_row(first, "推导空间几何")
    layout.locator(":scope > summary").click()
    assert_tool(first, "推导空间几何", "Box")
    assert_tool(first, "生成建筑平面", "LayoutGrid")
    assert_tool(first, "复核前置约束", "ShieldCheck")
    site, _ = assert_tool(first, "检查补充场地约束", "Pentagon")
    expect(site).to_have_attribute("data-state", "cancelled")
    expect(layout.locator('.chat-tool-state[data-state="cancelled"] svg[data-icon="X"]').first).to_be_visible()
    assert page.locator(".chat-scroll").evaluate("(el) => el.scrollWidth <= el.clientWidth + 1")
    assert page.locator(".chat-tool > summary, .chat-tool-line").evaluate_all("""rows => rows.every(row =>
      row.getBoundingClientRect().height <= 27)
    """)

    if args.width in (1440, 390):
        expect(crew).not_to_have_attribute("open", "", timeout=15000)
        gcn.locator(":scope > summary").click()
        retry.locator(":scope > summary").click()
        research.locator(":scope > summary").click()
        if args.width == 1440:
            page.locator(".chat-scroll").evaluate("el => { el.scrollTop = 0 }")
        else:
            gcn.locator(":scope > summary").evaluate("el => el.scrollIntoView({ block: 'start' })")
        page.screenshot(path=args.output / f"tool-activity-{args.width}.png", animations="disabled")
        if args.width == 1440:
            crew.locator(":scope > summary").click()
            page.locator(".chat-scroll").evaluate("el => { el.scrollTop = 0 }")
            page.screenshot(path=args.output / "crew-tool-icons-1440.png", animations="disabled")
            crew.locator(":scope > summary").click()
    else:
        expect(crew).not_to_have_attribute("open", "", timeout=15000)

    editor.fill("请继续复核入口尺寸和交通组织。")
    editor.press("Enter")
    second = page.locator(".chat-turn").nth(1)
    site_followup = tool_row(second, "测量场地尺寸")
    site_followup.locator(":scope > summary").click()
    assert_icon(site_followup.locator(":scope > summary"), "Ruler")
    assert_tool(second, "测量场地尺寸", "Ruler")
    assert_tool(second, "分析交通流线", "Route")
    fallback, _ = assert_tool(second, "整理出入口说明", "Wrench")
    expect(fallback).to_have_text("整理出入口说明", use_inner_text=True)
    expect(fallback).to_have_attribute("data-state", "done")
    if args.width == 390:
        site_followup.locator(":scope > summary").evaluate("el => el.scrollIntoView({ block: 'start' })")
        page.screenshot(path=args.output / "tool-fallback-390.png", animations="disabled")
    assert not external and not errors, (external, errors)
    result = {"width": args.width, "errors": errors, "external": external, "shared_icons": 15,
              "missing_favicon": missing_favicon,
              "status_icons": ["Loader", "Check", "AlertCircle", "X"],
              "compact_steps": True, "failure_disclosure": True, "full_crew_receipts": True}
    (args.output / f"chrome-{args.width}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    browser.close()
