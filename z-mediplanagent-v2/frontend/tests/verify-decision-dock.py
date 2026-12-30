import argparse
import json
import re
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("width", type=int)
parser.add_argument("--height", type=int, default=900)
parser.add_argument("--reduced", action="store_true")
parser.add_argument("--legacy-url", action="store_true")
parser.add_argument("--dev-components", action="store_true", help="Mount component fixtures on the Vite dev server")
parser.add_argument("--base-url", default="http://127.0.0.1:4174")
parser.add_argument("--shortcut", choices=["plan", "brief", "review"], default="plan")
args = parser.parse_args()

temp_root = Path(__file__).resolve().parents[2] / "workspace/temp"
temp_root.mkdir(parents=True, exist_ok=True)
output = Path(tempfile.mkdtemp(prefix="decision-dock-", dir=temp_root))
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
    suffix = "?mock=decision" if args.legacy_url else ""
    assert page.goto(f"{args.base_url}/{suffix}", wait_until="networkidle").ok
    composer = page.get_by_role("form", name="消息输入")
    editor = composer.get_by_role("textbox")
    assert 44 <= composer.bounding_box()["height"] <= 48
    expand = composer.get_by_role("button", name="展开书写区域")
    expect(expand).to_have_count(0)
    editor.fill("单行草稿")
    expect(expand).to_have_count(0)
    screenshot(page, "01-compact")

    editor.fill("补充长需求，明确入口和后勤条件。" * 12)
    expect(composer).to_have_attribute("data-stacked", "true")
    expect(expand).to_be_visible()
    page.wait_for_function("""() =>
      document.querySelector('.composer-expand').getBoundingClientRect().top <
      document.querySelector('.welcome-send').getBoundingClientRect().top
    """)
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
    expect(expand).to_have_count(0)
    page.get_by_role("button", name="移除参考图片").click()
    expect(composer).not_to_have_attribute("data-stacked", "true")
    editor.press("Shift+Enter")
    editor.press("a")
    expect(composer).to_have_attribute("data-stacked", "true")
    expect(expand).to_be_visible()
    expand.click()
    editor.fill("")
    expect(composer).not_to_have_attribute("data-expanded", "true")
    expect(expand).to_have_count(0)
    expect(page.locator(".welcome-shortcuts button")).to_have_text(["生成门诊平面", "编制设计任务书", "优化设计方案"])
    label, prompt_text = {
        "plan": ("生成门诊平面", "设计一套单层门诊平面"),
        "brief": ("编制设计任务书", "编制一份设计任务书"),
        "review": ("优化设计方案", "审阅并优化示例方案"),
    }[args.shortcut]
    page.get_by_role("button", name=label, exact=True).click()
    expect(editor).to_have_value(re.compile(prompt_text))
    expect(composer.get_by_role("button", name="发送消息")).to_be_enabled()
    # Interrupt transport, then let the real local check run. Neither path may simulate an agent.
    page.route("**/api/mediplan/inspect", lambda r: r.abort())
    editor.press("Enter")
    expect(page.locator(".chat-run-status")).to_contain_text("无法连接本机预检服务")
    expect(editor).to_have_value(re.compile(prompt_text))
    expect(page.locator(".decision-card, .answer-body, .ui-acrc__node, .chat-thinking")).to_have_count(0)
    expect(page.get_by_role("button", name="停止执行")).to_have_count(0)
    page.unroute("**/api/mediplan/inspect")
    editor.press("Enter")
    expect(page.locator(".chat-turn")).to_have_count(2)
    expect(page.locator(".intake-receipt")).to_contain_text("补充 DXF", timeout=20000)
    expect(page.locator(".chat-run-status").last).to_contain_text("未启动智能体")
    expect(editor).to_have_value(re.compile(prompt_text))
    expect(page.locator(".decision-card, .answer-body, .chat-thinking, [data-kind=tool]")).to_have_count(0)
    expect(page.get_by_text("已完成多智能体协作", exact=True)).to_have_count(0)
    if not args.dev_components:
        for path in ("/assets/index-pHzdBOHi.js", "/tests/decision-dock.tsx"):
            assert page.request.get(args.base_url + path).status == 404, path
        assert not errors, errors
        browser.close()
        print(f"{prefix}: disconnected draft retained, then local inspection completed without agents")
        raise SystemExit(0)

    # Mount the standalone decision and artifact components without a conversational provider.
    page.evaluate("() => import('/tests/decision-dock.tsx').then(module => module.mount())")
    expect(page.get_by_text("组件测试", exact=True)).to_be_visible()

    def fixture(action):
        page.evaluate("action => window.dispatchEvent(new Event('fixture-' + action))", action)

    fixture("open")
    card = page.locator(".decision-card")
    question = card.get_by_role("heading", level=2)
    expect(question).to_have_text("门诊优先采用哪种空间组织？", timeout=14_000)
    dots = card.locator(".decision-dot")
    receipts = page.locator(".chat-decision-receipt")
    first = card.get_by_role("button", name=re.compile("公共主廊式"))
    expect(dots.nth(1)).to_be_visible()
    first.click()
    area = card.get_by_role("textbox", name="总建筑面积")
    expect(area).to_be_visible()
    expect(dots.first).to_have_attribute("data-answered", "true")
    expect(receipts).to_have_count(0)
    expect(card).to_have_attribute("data-batch-state", "collecting")
    area.fill("500")
    fixture("ready")
    expect(card).to_have_attribute("data-batch-state", "ready")
    expect(dots).to_have_count(5)
    expect(area).to_have_value("500")
    expect(dots.nth(1)).to_have_attribute("aria-current", "step")
    dots.first.click()
    expect(question).to_be_focused()
    expect(first).to_have_attribute("aria-pressed", "true")
    stats = layout(page)
    assert .94 <= stats["ratio"] <= .96, stats
    assert 10 <= stats["overlap"] <= 16, stats
    assert stats["remainingTranscript"] > 80 and stats["noHorizontalOverflow"], stats
    frames = page.evaluate("window.decisionLayerFrames")
    interpolated = any(0.01 < frame < 0.99 for frame in frames)
    assert interpolated != args.reduced, frames
    screenshot(page, "03-choice-open")
    editor.fill("保留这段普通消息草稿")
    own = card.get_by_role("textbox", name="自定义回答")
    first.press("4")
    expect(own).to_be_focused()
    own.fill("倾向分组候诊，药房靠近出口")
    if args.width >= 1000:
        own.press("Enter")
    else:
        first.press("2")
    expect(area).to_have_value("500")
    area.press("Enter")
    expect(question).to_have_text("请确认项目的场地边界")
    redline = card.get_by_role("region", name="用地红线")
    setback = card.get_by_role("region", name="建筑退线")
    combined = card.get_by_role("region", name="组合结果")
    expect(card.get_by_role("button", name="提交全部决策")).to_have_count(0)
    choose_redline = redline.get_by_role("button", name="选择红线")
    choose_setback = setback.get_by_role("button", name="选择退线")
    return_valid = card.get_by_role("button", name="选取示例边界")
    expect(choose_setback).to_be_disabled()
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
    screenshot(page, "05-rhino-invalid")
    reselect = redline.get_by_role("button", name="重选红线")
    reselect.click()
    return_valid.click()
    expect(redline.locator(".site-frame .site-value")).to_have_text("5,600 ㎡")
    choose_setback.click()
    return_valid.click()
    expect(question).to_contain_text("哪些功能")
    card.get_by_role("button", name="上一项决策").click()
    expect(setback).to_contain_text("4,200 ㎡")
    expect(combined.locator("polygon")).to_have_count(2)
    expect(combined.locator(".site-frame .site-value")).to_contain_text("4,200 ㎡")
    reselect.click()
    card.get_by_role("button", name="取消选择").click()
    reselect.click()
    return_valid.click()
    expect(redline).to_contain_text("5,625 ㎡")
    expect(setback.locator(".site-frame .site-value")).to_have_text("待重选")
    expect(combined.locator("polygon")).to_have_count(1)
    expect(combined.locator(".site-value")).to_have_count(0)
    screenshot(page, "05-rhino-stale")
    choose_setback.click()
    return_valid.click()
    expect(question).to_contain_text("哪些功能")
    card.get_by_role("button", name="上一项决策").click()
    expect(setback.locator(".site-frame .site-value")).to_have_text("4,225 ㎡")
    expect(combined.locator("polygon")).to_have_count(2)
    expect(card.get_by_text("已确认 · 闭合")).to_have_count(0)
    expect(card.get_by_text("模拟场地", exact=True)).to_have_count(0)
    tiles = [tile.bounding_box() for tile in [redline, setback, combined]]
    assert abs(tiles[0]["y"] - tiles[2]["y"]) < 1
    assert tiles[0]["x"] < tiles[1]["x"] < tiles[2]["x"]
    screenshot(page, "05-rhino-confirmed")
    card.get_by_role("button", name="下一项决策").click()
    expect(question).to_contain_text("哪些功能", timeout=5000)
    expect(question).to_contain_text("多选")
    expect(dots.nth(2)).to_have_attribute("data-answered", "true")
    screenshot(page, "05-multi-select")
    sample = card.get_by_role("button", name=re.compile("检验与采样"))
    pharmacy = card.get_by_role("button", name=re.compile("门诊药房"))
    sample.click()
    pharmacy.click()
    sample.click()
    expect(sample).to_have_attribute("aria-pressed", "false")
    expect(pharmacy).to_have_attribute("aria-pressed", "true")
    own.fill("增设老年评估")
    card.get_by_role("button", name="下一项决策").click()
    expect(question).to_contain_text("后勤流线")
    submit = card.get_by_role("button", name="提交全部决策")
    expect(submit).to_have_count(0)
    expect(card.get_by_role("button", name="下一项决策")).to_be_disabled()
    expect(dots).to_have_count(5)
    card.get_by_role("button", name="上一项决策").click()
    expect(pharmacy).to_have_attribute("aria-pressed", "true")
    expect(own).to_have_value("增设老年评估")
    sample.click()
    card.get_by_role("button", name="下一项决策").click()
    approval = "采用后勤流线分设" if args.width >= 1000 else "保留原设计条件"
    card.get_by_role("button", name=approval).click()
    expect(question).to_contain_text("后勤流线")
    expect(receipts).to_have_count(0)
    expect(card.locator('.decision-dot[data-answered="true"]')).to_have_count(5)
    expect(submit).to_be_enabled()
    screenshot(page, "05-ready-to-submit")
    submit.click()
    expect(card.get_by_role("status")).to_contain_text("正在提交全部决策")
    expect(dots).to_have_count(5)
    expect(receipts).to_have_count(0)
    fixture("validate")
    expect(card.get_by_role("alert")).to_contain_text("1,000")
    expect(area).to_have_value("500")
    expect(question).to_be_focused()
    expect(receipts).to_have_count(0)
    expect(page.locator(".answer-body")).to_have_count(0)
    screenshot(page, "04-validation-error")
    area.fill("3400")
    expect(dots.nth(1)).to_have_attribute("aria-current", "step")
    expect(submit).to_be_enabled()
    assert submit.bounding_box()["x"] < dots.first.bounding_box()["x"]
    assert submit.locator("svg").bounding_box()["width"] == dots.first.locator("svg").bounding_box()["width"]
    screenshot(page, "05-submit-from-area")
    submit.click()
    expect(card.get_by_role("status")).to_contain_text("正在提交全部决策")
    fixture("validate")
    expect(card).to_have_count(0)
    expect(editor).to_have_value("保留这段普通消息草稿")
    expect(editor).to_be_focused()
    confirmation = page.locator(".chat-decision")
    summary = confirmation.locator("summary")
    expect(confirmation).to_have_attribute("open", "")
    expect(receipts).to_have_count(5)
    summary.click()
    expect(confirmation).not_to_have_attribute("open", "")
    summary.press("Enter")
    expect(confirmation).to_have_attribute("open", "")
    expect(confirmation).to_contain_text("3,400 ㎡")
    expect(confirmation).to_contain_text("用地面积 5,625 ㎡ · 可建面积 4,225 ㎡")
    expect(confirmation).to_contain_text("检验与采样、门诊药房、增设老年评估")
    expect(confirmation).to_contain_text(approval)
    fixture("tables")
    expect(composer.get_by_role("button", name="发送消息")).to_be_enabled()
    expect(confirmation).not_to_have_attribute("open", "")
    expect(page.get_by_role("heading", name="约 4,000 m² 综合门诊首层任务书")).to_be_visible()
    expect(page.locator(".answer-body")).to_have_count(1)
    tables = page.locator(".answer-body .table-scroll")
    expect(tables).to_have_count(2)
    expect(tables.last.get_by_role("cell", name="3,024", exact=True)).to_be_visible()
    tables.last.scroll_into_view_if_needed()
    screenshot(page, "06-area-table")
    expect(page.locator(".answer-source-card")).to_have_count(10)
    strip = page.locator(".answer-source-strip")
    strip.scroll_into_view_if_needed()
    box = strip.bounding_box()
    page.mouse.move(box["x"] + box["width"] - 23, box["y"] + 20)
    page.mouse.down()
    page.mouse.move(box["x"] + 22, box["y"] + 20, steps=10)
    page.mouse.up()
    assert strip.evaluate("el => el.scrollLeft") > 90
    citation = page.locator('[data-source-ids="parkland,uconn"]')
    citation.press("Enter")
    expect(page.get_by_role("dialog", name="来源预览").get_by_role("link")).to_have_count(2)
    page.keyboard.press("Escape")
    artifact = page.get_by_role("region", name="模拟空间拓扑成果")
    expect(artifact).to_contain_text("118 个空间 · 132 条关系")
    page.evaluate("""() => {
      const dialog = document.querySelector('.topology-dialog')
      window.topologyOpening = new Promise(resolve => {
        const observer = new MutationObserver(() => {
          const graph = dialog.querySelector('.topology-interactive')
          if (!graph) return
          observer.disconnect()
          const first = graph.querySelector('[data-node="brief:waiting:1"]')
          const second = graph.querySelector('[data-node="brief:rx-wait:1"]')
          const distance = () => {
            const a = first.transform.baseVal.getItem(0).matrix
            const b = second.transform.baseVal.getItem(0).matrix
            return Math.hypot(a.e - b.e, a.f - b.f)
          }
          const initial = distance()
          const viewport = graph.getAttribute('viewBox')
          setTimeout(() => {
            const settled = distance()
            setTimeout(() => resolve({
              expansion: settled - initial,
              settling: Math.abs(distance() - settled),
              fixedViewport: viewport === graph.getAttribute('viewBox'),
            }), 250)
          }, 2000)
        })
        observer.observe(dialog, { childList: true, subtree: true })
      })
    }""")
    artifact.get_by_role("button", name="查看空间拓扑图谱").click()
    dialog = page.get_by_role("dialog", name="空间拓扑图谱")
    expect(dialog).to_be_visible()
    opening = page.evaluate("window.topologyOpening")
    assert opening["fixedViewport"] and opening["settling"] < .5, opening
    if args.reduced:
        assert abs(opening["expansion"]) < .01, opening
    else:
        assert opening["expansion"] > 15, opening
    title = dialog.get_by_role("heading", name="空间拓扑图谱")
    count = dialog.get_by_text("Mock · 118 个空间 · 132 条关系", exact=True)
    if args.width <= 360:
        assert count.bounding_box()["y"] > title.bounding_box()["y"]
    else:
        assert abs(title.bounding_box()["y"] - count.bounding_box()["y"]) < title.bounding_box()["height"]
    graph = dialog.get_by_role("group", name="空间关系图")
    controls = dialog.get_by_role("group", name="图谱缩放")
    plus = controls.get_by_role("button", name="放大图谱")
    minus = controls.get_by_role("button", name="缩小图谱")
    percent = controls.locator("output")
    assert plus.bounding_box()["x"] < minus.bounding_box()["x"] < percent.bounding_box()["x"]
    bounds, toolbar = graph.bounding_box(), controls.bounding_box()
    assert toolbar["x"] >= bounds["x"] and toolbar["x"] + toolbar["width"] <= bounds["x"] + bounds["width"] + 1
    assert toolbar["y"] + toolbar["height"] <= bounds["y"]
    filters = dialog.get_by_role("group", name="功能分区")
    assert filters.bounding_box()["y"] + filters.bounding_box()["height"] <= bounds["y"]
    expect(filters.get_by_role("button")).to_have_count(9)
    expect(filters.get_by_role("button", name="急诊急救区")).to_have_count(0)
    expect(graph.locator(".topology-node")).to_have_count(118)
    expect(artifact.locator(".topology-thumbnail .topology-node")).to_have_count(118)
    assert graph.locator(".topology-labels text").count() < 35
    screenshot(page, "06-topology-overview")
    expect(dialog.get_by_text("选择空间查看关系，可拖动节点或图谱。")).to_have_count(0)
    expect(dialog.get_by_role("button", name="重置视图")).to_have_count(0)
    original = graph.get_attribute("viewBox")
    cursor = {"x": round(bounds["x"] + bounds["width"] * .64), "y": round(bounds["y"] + bounds["height"] * .43)}
    graph_point = """(svg, {x, y}) => {
      const point = new DOMPoint(x, y).matrixTransform(svg.getScreenCTM().inverse())
      return [point.x, point.y]
    }"""
    anchor = graph.evaluate(graph_point, cursor)
    page.mouse.move(cursor["x"], cursor["y"])
    page.mouse.wheel(0, -120)
    expect(percent).not_to_have_text("100%")
    assert int(percent.inner_text().rstrip("%")) > 100
    assert all(abs(a - b) < .01 for a, b in zip(anchor, graph.evaluate(graph_point, cursor)))
    screenshot(page, "06-topology-wheel-zoom")
    page.mouse.move(cursor["x"], cursor["y"])
    page.mouse.wheel(0, 120)
    expect(percent).to_have_text("100%")
    assert all(abs(a - b) < .01 for a, b in zip(anchor, graph.evaluate(graph_point, cursor)))
    graph.press("Home")
    expect(graph).to_have_attribute("viewBox", original)
    plus.click()
    expect(percent).to_have_text("125%")
    assert graph.get_attribute("viewBox") != original
    minus.click()
    expect(percent).to_have_text("100%")
    plus.click()
    page.mouse.move(bounds["x"] + 12, bounds["y"] + 15)
    page.mouse.down()
    page.mouse.move(bounds["x"] + 34, bounds["y"] + 28, steps=5)
    page.mouse.up()
    graph.dblclick(position={"x": 12, "y": 15})
    expect(percent).to_have_text("100%")
    expect(graph).to_have_attribute("viewBox", original)
    plus.click()
    graph.press("Home")
    expect(graph).to_have_attribute("viewBox", original)
    waiting = graph.get_by_role("button", name="公共候诊", exact=True)
    waiting.locator(".topology-node-dot").click()
    expect(waiting).to_have_attribute("aria-pressed", "true")
    expect(graph.locator('.topology-edge[data-linked][data-kind="separate"]')).to_have_count(1)
    expect(graph.locator('[data-node="brief:waste-hold:1"][data-related]:not([data-muted])')).to_have_count(1)
    expect(graph.locator('[data-node="brief:exit:1"][data-muted]')).to_have_count(1)
    expect(dialog.get_by_text("避免直接连通 · 污物暂存间", exact=True)).to_have_count(0)
    screenshot(page, "06-topology-node")
    circulation = filters.get_by_role("button", name="交通与出入接口区", exact=True)
    clinics = filters.get_by_role("button", name="门诊诊察区", exact=True)
    circulation.click()
    clinics.click()
    expect(circulation).to_have_attribute("aria-pressed", "true")
    expect(clinics).to_have_attribute("aria-pressed", "true")
    expect(waiting).to_have_attribute("aria-pressed", "false")
    expect(graph.locator('[data-zone="Z14"][data-highlighted]:not([data-muted])')).to_have_count(10)
    expect(graph.locator('[data-zone="Z02"][data-highlighted]:not([data-muted])')).to_have_count(44)
    expect(graph.locator('.topology-node[data-muted]')).to_have_count(64)
    screenshot(page, "06-topology-category")
    circulation.press("Enter")
    expect(circulation).to_have_attribute("aria-pressed", "false")
    expect(clinics).to_have_attribute("aria-pressed", "true")
    clinics.click()
    expect(graph.locator('.topology-node[data-muted]')).to_have_count(0)
    node_before = waiting.get_attribute("transform")
    dot = waiting.locator(".topology-node-dot").bounding_box()
    start_x, start_y = dot["x"] + dot["width"] / 2, dot["y"] + dot["height"] / 2
    page.mouse.move(start_x, start_y)
    page.mouse.down()
    page.mouse.move(start_x + 22, start_y + 17, steps=5)
    page.mouse.up()
    page.wait_for_function("(prior) => document.querySelector('[data-node=\"brief:waiting:1\"][role=button]').getAttribute('transform') !== prior", arg=node_before)
    page.keyboard.press("Escape")
    screenshot(page, "06-resumed")
    summary.scroll_into_view_if_needed()
    screenshot(page, "06-receipt-collapsed")
    summary.click()
    expect(receipts).to_have_count(5)
    expect(receipts.last).to_be_visible()
    assert not errors, errors
    (output / f"{prefix}.json").write_text(json.dumps({
        **stats, "reducedMotion": args.reduced, "animatedOpening": interpolated,
        "shortcut": label, "pageErrors": errors, "decisionReceipts": 5, "reportTables": 2, "sources": 10,
        "topologyNodes": 118, "topologyEdges": 132, "topologyWheelZoom": True, "topologyOpening": opening,
    }, indent=2), encoding="utf-8")
    print(f"{prefix}: decision, receipt, recovery and composer checks passed")
