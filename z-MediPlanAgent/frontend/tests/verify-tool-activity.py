import argparse
import json
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser(description="Verify F02 tool visuals against a running Vite preview.")
parser.add_argument("width", type=int, choices=[320, 390, 1440])
parser.add_argument("--url", default="http://127.0.0.1:4174/")
parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[2] / "workspace/acceptance/f02-tool-visuals")
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)


def tool_row(turn, label):
    return turn.locator(".chat-tool").filter(has=turn.page.locator("summary").get_by_text(label, exact=False))


def assert_icon(root, icon):
    expect(root.locator(f':scope > svg[data-icon="{icon}"]')).to_have_count(1)


def assert_tool(turn, label, icon):
    receipt = turn.locator(".chat-tool .chat-tool-receipt").filter(has_text=label)
    assert_icon(receipt, icon)
    call_id = receipt.get_attribute("data-call-id")
    card = turn.locator(f'.ui-acrc__node[data-kind="tool"][data-call-id="{call_id}"]')
    expect(card.locator(".ui-acrc__name")).to_have_text(label)
    assert_icon(card.locator(".ui-acrc__avatar"), icon)
    return receipt, card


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
    assert_icon(crew.locator("summary"), "Network")

    research = tool_row(first, "检索医疗建筑规范")
    summary = research.locator("summary")
    assert_icon(summary, "BookOpen")
    expect(summary.locator('.chat-tool-state[data-state="running"] svg[data-icon="Loader"]')).to_be_visible()
    assert summary.locator('.chat-tool-state svg').evaluate("el => getComputedStyle(el).animationName") == "execution-spin"
    summary.press("Enter")
    expect(research).to_have_attribute("open", "")
    book, _ = assert_tool(first, "检索医疗建筑规范", "BookOpen")
    expect(book).to_have_attribute("data-state", "done")
    expect(book).to_contain_text("Analyst")
    expect(book).to_contain_text("汇总门诊分区与交通组织")
    assert_tool(first, "搜索建筑案例", "Globe")
    expect(summary.locator('.chat-tool-state[data-state="done"] svg[data-icon="Check"]')).to_be_visible()
    summary.press("Enter")
    expect(research).not_to_have_attribute("open", "")

    area = tool_row(first, "计算空间面积")
    assert_icon(area.locator("summary"), "Calculator")
    area.locator("summary").click()
    assert_tool(first, "计算空间面积", "Calculator")
    assert_tool(first, "校验设计任务书", "FileText")
    area.locator("summary").click()

    gcn = tool_row(first, "读取领域先验图")
    expect(gcn.locator('.chat-tool-state[data-state="failed"] svg[data-icon="AlertCircle"]')).to_be_visible(timeout=15000)
    assert_icon(gcn.locator("summary"), "Database")
    gcn.locator("summary").click()
    assert_tool(first, "读取领域先验图", "Database")
    gcn_receipt, gcn_card = assert_tool(first, "调用 GCN 推理", "GitFork")
    expect(gcn_receipt).to_contain_text("模拟推理服务超时")
    gcn_card.click()
    dialog = page.get_by_role("dialog", name="调用 GCN 推理 详情")
    assert_icon(dialog.locator(".chat-tool-receipt"), "GitFork")
    expect(dialog.locator(".chat-tool-receipt")).to_have_text(gcn_receipt.inner_text(), use_inner_text=True)
    page.keyboard.press("Escape")
    gcn.locator("summary").click()

    retry = tool_row(first, "重试 GCN 推理")
    assert_icon(retry.locator("summary"), "RefreshCw")
    retry.locator("summary").click()
    retry_receipt, _ = assert_tool(first, "重试 GCN 推理", "RefreshCw")
    expect(retry_receipt).to_contain_text("重试来源 · 调用 GCN 推理")
    expect(retry_receipt).to_have_attribute("data-state", "done")
    assert_tool(first, "校验空间拓扑关系", "Workflow")
    retry.locator("summary").click()

    layout = tool_row(first, "推导空间几何")
    layout.locator("summary").click()
    assert_tool(first, "推导空间几何", "Box")
    assert_tool(first, "生成建筑平面", "LayoutGrid")
    assert_tool(first, "复核前置约束", "ShieldCheck")
    site, _ = assert_tool(first, "检查补充场地约束", "Pentagon")
    expect(site).to_have_attribute("data-state", "cancelled")
    expect(layout.locator('.chat-tool-state[data-state="cancelled"] svg[data-icon="X"]').first).to_be_visible()
    assert page.locator(".chat-scroll").evaluate("(el) => el.scrollWidth <= el.clientWidth + 1")
    assert page.locator(".chat-tool summary").evaluate_all("""rows => rows.every(row =>
      row.getBoundingClientRect().height <= 27)
    """)

    if args.width in (1440, 390):
        expect(crew).not_to_have_attribute("open", "", timeout=15000)
        gcn.locator("summary").click()
        retry.locator("summary").click()
        research.locator("summary").click()
        if args.width == 1440:
            page.locator(".chat-scroll").evaluate("el => { el.scrollTop = 0 }")
        else:
            gcn.locator("summary").evaluate("el => el.scrollIntoView({ block: 'start' })")
        page.screenshot(path=args.output / f"tool-activity-{args.width}.png", animations="disabled")
        if args.width == 1440:
            crew.locator("summary").click()
            page.locator(".chat-scroll").evaluate("el => { el.scrollTop = 0 }")
            page.screenshot(path=args.output / "crew-tool-icons-1440.png", animations="disabled")
            crew.locator("summary").click()
    else:
        expect(crew).not_to_have_attribute("open", "", timeout=15000)

    editor.fill("请继续复核入口尺寸和交通组织。")
    editor.press("Enter")
    second = page.locator(".chat-turn").nth(1)
    site_followup = tool_row(second, "测量场地尺寸")
    site_followup.locator("summary").click()
    assert_icon(site_followup.locator("summary"), "Ruler")
    assert_tool(second, "测量场地尺寸", "Ruler")
    assert_tool(second, "分析交通流线", "Route")
    fallback, _ = assert_tool(second, "整理出入口说明", "Wrench")
    expect(fallback).to_contain_text("Reviewer")
    expect(fallback).to_have_attribute("data-state", "done")
    if args.width == 390:
        site_followup.locator("summary").evaluate("el => el.scrollIntoView({ block: 'start' })")
        page.screenshot(path=args.output / "tool-fallback-390.png", animations="disabled")
    assert not external and not errors, (external, errors)
    result = {"width": args.width, "errors": errors, "external": external, "shared_icons": 15,
              "missing_favicon": missing_favicon,
              "status_icons": ["Loader", "Check", "AlertCircle", "X"]}
    (args.output / f"chrome-{args.width}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    browser.close()
