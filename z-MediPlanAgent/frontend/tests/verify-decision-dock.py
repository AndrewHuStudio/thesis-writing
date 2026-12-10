import argparse
import json
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("width", type=int)
parser.add_argument("--height", type=int, default=900)
parser.add_argument("--reduced", action="store_true")
args = parser.parse_args()
output = Path(__file__).resolve().parents[2] / "workspace/acceptance/f04-site-decision-compact"
output.mkdir(parents=True, exist_ok=True)
prefix = f"{args.width}x{args.height}"


def screenshot(page, stage):
    page.mouse.move(0, 0)
    page.screenshot(path=output / f"{prefix}-{stage}.png", animations="disabled")


def layout(page):
    return page.evaluate("""() => {
      const form = document.querySelector('.welcome-composer').getBoundingClientRect()
      const card = document.querySelector('.decision-card').getBoundingClientRect()
      const log = document.querySelector('.chat-scroll')
      return {
        ratio: card.width / form.width,
        overlap: card.bottom - form.top,
        remainingTranscript: log.clientHeight,
        noHorizontalOverflow: document.documentElement.scrollWidth === innerWidth &&
          log.scrollWidth <= log.clientWidth + 1,
      }
    }""")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=True, channel="chrome")
    page = browser.new_page(viewport={"width": args.width, "height": args.height},
                            reduced_motion="reduce" if args.reduced else "no-preference")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("""(() => {
      const observer = new MutationObserver(() => {
        const layer = document.querySelector('.decision-layer')
        if (!layer) return
        observer.disconnect()
        window.decisionLayerFrames = []
        const sample = () => {
          window.decisionLayerFrames.push(Number(getComputedStyle(layer).opacity))
          if (window.decisionLayerFrames.length < 24) requestAnimationFrame(sample)
        }
        requestAnimationFrame(sample)
      })
      observer.observe(document, { childList: true, subtree: true })
    })()""")
    assert page.goto("http://127.0.0.1:4174/?mock=decision", wait_until="networkidle").ok
    composer = page.get_by_role("form", name="消息输入")
    editor = composer.get_by_role("textbox")
    assert 44 <= composer.bounding_box()["height"] <= 48
    screenshot(page, "01-compact")

    editor.fill("补充长需求，明确入口和后勤条件。" * 12)
    expect(composer).to_have_attribute("data-stacked", "true")
    page.get_by_role("button", name="展开书写区域").click()
    expect(composer).to_have_attribute("data-expanded", "true")
    expect(editor).to_be_focused()
    editor.evaluate("el => el.setSelectionRange(2, 7)")
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="添加资料或场地条件").click()
        page.get_by_role("button", name="上传参考图片").click()
    chooser.value.set_files({
        "name": "site.svg", "mimeType": "image/svg+xml",
        "buffer": b'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"><path d="M0 0H40V20H0z" fill="lightslategray"/></svg>',
    })
    assert page.locator(".composer-thumbnail").evaluate("(img) => img.decode().then(() => true)")
    screenshot(page, "02-expanded-with-attachment")
    editor.focus()
    editor.evaluate("el => el.setSelectionRange(2, 7)")
    page.get_by_role("button", name="收起书写区域").click()
    assert editor.evaluate("el => [el.selectionStart, el.selectionEnd]") == [2, 7]
    editor.fill("短草稿")
    expect(composer).to_have_attribute("data-stacked", "true")
    page.get_by_role("button", name="移除参考图片").click()
    expect(composer).not_to_have_attribute("data-stacked", "true")
    editor.press("Shift+Enter")
    editor.press("a")
    expect(composer).to_have_attribute("data-stacked", "true")
    editor.fill("")
    page.get_by_role("button", name="生成门诊平面").click()
    expect(composer.get_by_role("button", name="发送消息")).to_be_enabled()
    editor.press("Enter")
    expect(composer).not_to_have_attribute("data-stacked", "true")
    expect(page.locator(".chat-turn")).to_have_count(1)
    card = page.locator(".decision-card")
    expect(card).to_have_count(0)
    expect(page.get_by_text("正在核对本地规范和公开案例", exact=True)).to_be_visible()
    question = card.get_by_role("heading", level=2)
    expect(question).to_have_text("门诊优先采用哪种空间组织？", timeout=14_000)
    waiting = page.get_by_role("button", name=re.compile("Analyst.*等待输入.*门诊优先"))
    expect(waiting).to_be_visible()
    review_tool = page.locator('.ui-acrc__node[data-kind="tool"]').filter(has_text="分析交通流线")
    expect(review_tool).to_have_attribute("data-status", "active")
    expect(review_tool).to_have_attribute("data-status", "done")
    expect(page.get_by_role("button", name=re.compile("Lead.*等待输入.*等待设计条件"))).to_be_visible()
    expect(card.locator(".decision-pager")).to_contain_text("1/5")
    stats = layout(page)
    assert .94 <= stats["ratio"] <= .96, stats
    assert 10 <= stats["overlap"] <= 16, stats
    assert stats["remainingTranscript"] > 80 and stats["noHorizontalOverflow"], stats
    frames = page.evaluate("window.decisionLayerFrames")
    interpolated = any(0.01 < frame < 0.99 for frame in frames)
    assert interpolated != args.reduced, frames
    screenshot(page, "03-choice-open")
    if args.height < 500:
        content = card.locator(".decision-content")
        assert content.evaluate("el => el.scrollHeight > el.clientHeight")
        content.hover()
        page.mouse.wheel(0, 70)
        page.wait_for_function("document.querySelector('.decision-content').scrollTop > 0")
        content.evaluate("el => el.scrollTop = 0")

    editor.fill("保留这段普通消息草稿")
    own = card.get_by_role("textbox", name="自定义回答")
    first = card.get_by_role("button", name=re.compile("公共主廊式"))
    first.focus()
    first.press("ArrowDown")
    expect(card.get_by_role("button", name=re.compile("分组候诊式"))).to_be_focused()
    first.press("4")
    expect(own).to_be_focused()
    own.fill("倾向分组候诊，药房靠近出口")
    card.get_by_role("button", name="下一项决策").click()
    area = card.get_by_role("textbox", name="总建筑面积")
    area.fill("500")
    area.press("Enter")
    expect(card.get_by_role("status")).to_contain_text("正在校验")
    expect(card.get_by_role("alert")).to_contain_text("1,000")
    expect(area).to_have_value("500")
    screenshot(page, "04-validation-error")
    area.fill("3400")
    waiting.click()
    expect(question).to_have_text("门诊优先采用哪种空间组织？")
    expect(question).to_be_focused()
    expect(own).to_have_value("倾向分组候诊，药房靠近出口")
    if args.width >= 1000:
        own.press("Enter")
    else:
        first.press("2")
    expect(area).to_have_value("3400")
    area.press("Enter")

    expect(question).to_have_text("请确认项目的场地边界")
    redline = card.get_by_role("region", name="用地红线")
    setback = card.get_by_role("region", name="建筑退线")
    combined = card.get_by_role("region", name="组合结果")
    accept_site = card.get_by_role("button", name="确认并继续")
    choose_redline = redline.get_by_role("button", name="选择红线")
    choose_setback = setback.get_by_role("button", name="选择退线")
    return_valid = card.get_by_role("button", name="选取示例边界")
    expect(choose_setback).to_be_disabled()
    expect(accept_site).to_be_disabled()
    expect(redline).to_contain_text("未选择")
    expect(setback).to_contain_text("未选择")
    for action, feedback, feedback_role in [
        ("取消选择", "已取消", "status"),
        ("模拟读取失败", "未能读取", "alert"),
        ("模拟过期选择", "已过期", "alert"),
    ]:
        choose_redline.click()
        expect(redline).to_contain_text("选择中")
        card.get_by_role("button", name=action).click()
        expect(card.get_by_role(feedback_role)).to_contain_text(feedback)
    choose_redline.click()
    card.get_by_role("button", name="模拟无效边界").click()
    expect(redline.locator(".site-frame .site-value")).to_have_text("无效")
    expect(redline.locator("polyline")).to_have_count(1)
    expect(combined.locator(".site-value")).to_have_count(0)
    expect(accept_site).to_be_disabled()
    screenshot(page, "05-rhino-invalid")
    reselect = redline.get_by_role("button", name="重选红线")
    reselect.click()
    return_valid.click()
    expect(redline.locator(".site-frame .site-value")).to_have_text("4,800 ㎡")
    expect(accept_site).to_be_disabled()
    choose_setback.click()
    return_valid.click()
    expect(setback).to_contain_text("3,000 ㎡")
    expect(combined.locator("polygon")).to_have_count(2)
    expect(combined.locator(".site-frame .site-value")).to_contain_text("3,000 ㎡")
    expect(accept_site).to_be_enabled()
    reselect.click()
    expect(accept_site).to_be_disabled()
    card.get_by_role("button", name="取消选择").click()
    expect(accept_site).to_be_enabled()
    reselect.click()
    return_valid.click()
    expect(redline).to_contain_text("5,250 ㎡")
    expect(setback.locator(".site-frame .site-value")).to_have_text("待重选")
    expect(combined.locator("polygon")).to_have_count(1)
    expect(combined.locator(".site-value")).to_have_count(0)
    expect(accept_site).to_be_disabled()
    screenshot(page, "05-rhino-stale")
    choose_setback.click()
    return_valid.click()
    expect(setback.locator(".site-frame .site-value")).to_have_text("3,575 ㎡")
    expect(combined.locator("polygon")).to_have_count(2)
    expect(card.get_by_text("已确认 · 闭合")).to_have_count(0)
    expect(card.get_by_text("模拟场地", exact=True)).to_have_count(0)
    tiles = [tile.bounding_box() for tile in [redline, setback, combined]]
    assert abs(tiles[0]["y"] - tiles[2]["y"]) < 1
    assert tiles[0]["x"] < tiles[1]["x"] < tiles[2]["x"]
    screenshot(page, "05-rhino-confirmed")
    accept_site.click()

    sample = card.get_by_role("button", name=re.compile("检验与采样"))
    sample.click()
    expect(sample).to_have_attribute("aria-pressed", "true")
    card.get_by_role("button", name="下一项决策").click()
    expect(question).to_contain_text("后勤流线")
    card.get_by_role("button", name="上一项决策").click()
    expect(sample).to_have_attribute("aria-pressed", "true")
    card.get_by_role("button", name=re.compile("门诊药房")).click()
    card.get_by_role("button", name="确认所选功能").click()
    approval = "确认变更" if args.width >= 1000 else "保留原条件"
    card.get_by_role("button", name=approval).click()
    expect(card).to_have_count(0)
    expect(editor).to_have_value("保留这段普通消息草稿")
    expect(editor).to_be_focused()
    expect(page.locator(".answer-body")).to_contain_text("3,400 ㎡", timeout=12_000)
    expect(page.locator(".answer-body")).to_contain_text("用地面积 5,250 ㎡ · 可建面积 3,575 ㎡")
    expect(page.locator(".answer-body")).to_contain_text("检验与采样、门诊药房")
    expect(page.locator(".answer-body")).to_contain_text("按确认条件" if args.width >= 1000 else "维持原设计条件")
    expect(page.locator(".chat-decision-receipt")).to_have_count(5)
    expect(composer.get_by_role("button", name="发送消息")).to_be_enabled()
    screenshot(page, "06-resumed")
    if args.width >= 1000:
        editor.press("Enter")
        expect(page.locator(".chat-turn")).to_have_count(2)
        next_turn = page.locator(".chat-turn").last
        expect(question).to_contain_text("门诊优先", timeout=14_000)
        card.get_by_role("button", name=re.compile("公共主廊式")).click()
        expect(card.get_by_role("status")).to_contain_text("正在校验")
        composer.get_by_role("button", name="停止模拟执行").click()
        expect(next_turn.get_by_text("已停止模拟执行")).to_be_visible()
        expect(card).to_have_count(0)
        expect(next_turn.locator(".chat-decision-receipt")).to_have_count(0)
        expect(next_turn.locator(".answer-body")).to_have_count(0)
    assert not errors, errors
    (output / f"{prefix}.json").write_text(json.dumps({
        **stats, "reducedMotion": args.reduced, "animatedOpening": interpolated,
        "pageErrors": errors, "decisionReceipts": 5,
    }, indent=2), encoding="utf-8")
    print(f"{prefix}: decision, receipt, recovery and composer checks passed")
