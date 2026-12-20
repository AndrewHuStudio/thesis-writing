"""Verify the existing Vite entry with real, archived review geometry in headless Chrome."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:4186")
args = parser.parse_args()
out = Path(__file__).resolve().parents[2] / "workspace/acceptance/reviewer/browser"
out.mkdir(exist_ok=True, parents=True)

with sync_playwright() as driver:
    browser = driver.chromium.launch(headless=True, channel="chrome")
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(args.url)
    expect(page.locator(".welcome")).to_be_visible()
    expect(page.locator(".rw")).to_have_count(0)
    page.goto(args.url + "/?review=compare")
    boards = page.locator("svg.rw-plan")
    expect(boards).to_have_count(2)

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    def shot(label):
        page.screenshot(path=out / (label + ".png"), animations="disabled", full_page=True)

    for width in (390, 768, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert all(board.bounding_box()["height"] > 240 for board in boards.all())
        shot(str(width))
    expect(page.locator("[data-route]")).to_have_count(28)
    click("叠加")
    expect(boards).to_have_count(1)
    expect(page.get_by_text("赭色虚线为初案")).to_be_visible()
    click("隐藏流线")
    expect(page.locator("[data-route]")).to_have_count(0)
    for name, count in zip(["门诊患者", "医护", "净物流", "污物", "急诊", "住院", "上楼",
                            "家庭服务", "医技", "集中柜台对照"], [14, 68, 10, 2, 1, 1, 1, 4, 3, 14]):
        click(name)
        expect(page.locator("[data-route]")).to_have_count(count)
        click(name)
    click("初案")
    expect(boards).to_have_attribute("aria-label", "方案 1 平面")
    click("改选")
    expect(boards).to_have_attribute("aria-label", "方案 7 平面")
    click("功能分区")
    expect(page.locator(".rw-legend")).to_contain_text("门诊诊察区")
    click("路径热力")
    expect(page.locator('[data-room="骨科:side"]')).to_have_attribute("fill", "#b83c28")
    shot("heat")
    page.locator('[data-room="brief:R001:1"]').click()
    expect(page.locator(".rw-list button")).to_have_count(2)
    click("清除选择")
    old = boards.get_attribute("viewBox")
    page.locator(".rw-list button").filter(has_text="洁污路径").click()
    assert old != boards.get_attribute("viewBox")
    expect(page.locator(".rw-note")).to_contain_text("空间拓扑")
    expect(page.locator('[data-route="waste/1"]')).to_have_count(1)
    shot("contact")
    click("全图")
    assert old == boards.get_attribute("viewBox")
    click("放大")
    assert old != boards.get_attribute("viewBox")
    click("设计指标")
    expect(page.locator(".rw-data")).to_contain_text("136.59 → 109.83 m")
    assert not errors, errors
    browser.close()
    print("PASS review comparison, navigation, 10 flows and 4 viewports")
