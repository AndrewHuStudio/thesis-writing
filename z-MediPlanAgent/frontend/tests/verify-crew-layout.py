import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

URL = "http://127.0.0.1:4174/"
OUTPUT = Path(__file__).resolve().parents[2] / "workspace/acceptance/f02-crew-layout"
OUTPUT.mkdir(parents=True, exist_ok=True)

GEOMETRY = """viewport => {
  const tree = viewport.querySelector('.ui-acrc__tree');
  const lead = tree.querySelector('.ui-acrc__root .ui-acrc__node').getBoundingClientRect();
  const columns = [...tree.querySelectorAll('.ui-acrc__level > .ui-acrc__hang')];
  const cards = columns.map(column => column.firstElementChild.getBoundingClientRect());
  const links = [...tree.querySelectorAll('path.ui-acrc__link')];
  const points = links.map(path => {
    const screen = path.getScreenCTM();
    const start = path.getPointAtLength(0).matrixTransform(screen);
    const end = path.getPointAtLength(path.getTotalLength()).matrixTransform(screen);
    return { start, end };
  });
  const leadLinks = points.filter(({ start }) => Math.abs(start.y - lead.bottom) < 2);
  const zoom = Number(getComputedStyle(tree).zoom);
  return {
    zoom,
    logical: tree.offsetWidth,
    viewport: viewport.clientWidth,
    treeWidth: tree.getBoundingClientRect().width,
    scrollWidth: viewport.scrollWidth,
    scrollLeft: viewport.scrollLeft,
    tops: cards.map(card => card.top),
    centers: cards.map(card => card.left + card.width / 2),
    cardWidths: cards.map(card => card.width / zoom),
    leadTop: lead.top,
    height: tree.getBoundingClientRect().height,
    tools: columns.map(column => column.querySelectorAll('[data-kind="tool"]').length),
    linked: cards.every(card => leadLinks.some(({ start, end }) =>
      Math.abs(start.x - lead.left - lead.width / 2) < 2 &&
      Math.abs(end.x - card.left - card.width / 2) < 2 && Math.abs(end.y - card.top) < 2
    )),
    pageFits: document.documentElement.scrollWidth <= document.documentElement.clientWidth &&
      document.querySelector('.chat-scroll').scrollWidth <= document.querySelector('.chat-scroll').clientWidth + 1
  };
}"""


def assert_placed(dialog, card, viewport, expected_width):
    panel = dialog.bounding_box()
    anchor = card.bounding_box()
    scroller = viewport.bounding_box()
    assert panel and anchor and scroller
    view = dialog.page.viewport_size
    width = min(expected_width, view["width"] - 16)
    x = max(8, min(max(anchor["x"], scroller["x"]), view["width"] - width - 8))
    assert abs(panel["x"] - x) <= 2, (panel, anchor, scroller)
    assert abs(panel["width"] - width) <= 1, panel
    assert 7 <= panel["y"] and panel["y"] + panel["height"] <= view["height"] - 7, panel


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 390, "height": 900}, has_touch=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("""(() => {
      window.handoffs = { paths: [], arrivals: 0 };
      new MutationObserver(changes => {
        for (const change of changes) for (const node of change.addedNodes) {
          if (!(node instanceof Element)) continue;
          const path = node.matches('.ui-acrc__light path') ? node : node.querySelector('.ui-acrc__light path');
          if (path) {
            const tree = path.closest('.ui-acrc__tree');
            window.handoffs.paths.push({
              zoom: Number(getComputedStyle(tree).zoom),
              sharedCanvas: path.ownerSVGElement.parentElement === tree &&
                tree.querySelector('.ui-acrc__node') !== null
            });
          }
          if (node.matches('.ui-acrc__got') || node.querySelector('.ui-acrc__got')) window.handoffs.arrivals++;
        }
      }).observe(document, { childList: true, subtree: true });
    })()""")
    assert page.goto(URL, wait_until="networkidle").ok
    editor = page.get_by_role("textbox", name="询问 MediPlan")
    editor.fill("请帮我生成一个医院门诊平面。")
    editor.press("Enter")
    crew = page.locator(".chat-crew").first
    viewport = crew.locator(".ui-acrc__viewport")
    cards = crew.locator('.ui-acrc__level > .ui-acrc__hang > [data-kind="agent"]')
    expect(cards).to_have_count(4, timeout=24000)
    page.wait_for_function("window.handoffs.paths.some(path => path.zoom === 0.85 && path.sharedCanvas)")
    expect(crew).not_to_have_attribute("open", "", timeout=18000)
    crew.locator("summary").click()

    measurements = []
    for width in [1440, 768, 390, 320]:
        page.set_viewport_size({"width": width, "height": 900})
        page.wait_for_function("""width => {
          const el = document.querySelector('.ui-acrc__viewport');
          const tree = el.querySelector('.ui-acrc__tree');
          const actual = Number(getComputedStyle(tree).zoom);
          const expected = Math.min(1, Math.max(0.85, el.clientWidth / tree.offsetWidth));
          return Math.abs(actual - expected) < 0.001 && (width > 500 || el.scrollWidth > el.clientWidth);
        }""", arg=width)
        page.evaluate("document.querySelector('.chat-scroll').scrollTop = 0")
        geometry = viewport.evaluate(GEOMETRY)
        assert len(geometry["tops"]) == 4 and max(geometry["tops"]) - min(geometry["tops"]) < 2, geometry
        assert geometry["leadTop"] < geometry["tops"][0], geometry
        assert geometry["centers"] == sorted(set(geometry["centers"])), geometry
        assert geometry["tools"] == [4, 4, 3, 2] and geometry["pageFits"] and geometry["linked"], geometry
        assert all(abs(w - 185) <= 1 for w in geometry["cardWidths"]), geometry
        if width == 1440:
            assert geometry["zoom"] == 1 and geometry["scrollWidth"] <= geometry["viewport"] + 1, geometry
        elif width == 768:
            assert 0.85 < geometry["zoom"] < 1 and geometry["scrollWidth"] <= geometry["viewport"] + 1, geometry
        else:
            assert geometry["zoom"] == 0.85 and geometry["scrollWidth"] > geometry["viewport"], geometry
            assert viewport.evaluate("el => el.scrollWidth - el.clientWidth") > 100
        geometry["width"] = width
        measurements.append(geometry)
        if width in (1440, 768, 390):
            page.screenshot(path=OUTPUT / f"crew-{width}.png", animations="disabled")

    assert len({record["logical"] for record in measurements}) == 1, measurements

    page.set_viewport_size({"width": 390, "height": 900})
    viewport.evaluate("el => { el.scrollLeft = 0 }")
    outer_scroll = page.locator(".chat-scroll").evaluate("el => el.scrollTop")
    viewport.hover()
    page.mouse.wheel(375, 0)
    page.wait_for_function("document.querySelector('.ui-acrc__viewport').scrollLeft > 100")
    assert page.locator(".chat-scroll").evaluate("el => el.scrollTop") == outer_scroll

    reviewer = crew.get_by_role("button", name="Reviewer:", exact=False)
    reviewer.click()
    dialog = page.get_by_role("dialog", name="Reviewer 详情")
    expect(dialog).to_be_visible()
    assert_placed(dialog, reviewer, viewport, 185)
    page.keyboard.press("Escape")
    expect(reviewer).to_be_focused()
    expect(dialog).to_have_count(0)

    tool = crew.get_by_role("button", name="复核前置约束:", exact=False)
    tool.click()
    receipt = page.get_by_role("dialog", name="复核前置约束 详情")
    expect(receipt).to_be_visible()
    assert_placed(receipt, tool, viewport, 244)
    expect(receipt).to_contain_text("已核对平面生成前的限制条件")
    page.screenshot(path=OUTPUT / "crew-390-tool-detail.png", animations="disabled")
    viewport.evaluate("el => { el.scrollLeft -= 55 }")
    page.wait_for_timeout(120)
    assert_placed(receipt, tool, viewport, 244)
    viewport.evaluate("el => { el.scrollLeft = 0 }")
    expect(receipt).to_have_count(0)

    assert not errors, errors
    evidence = {"viewports": measurements, "handoffs": page.evaluate("window.handoffs"), "page_errors": errors}
    assert evidence["handoffs"]["arrivals"] > 0
    (OUTPUT / "chrome.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(evidence, ensure_ascii=False))
    browser.close()
