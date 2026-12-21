"""Compare V2 and offline renderings against the same two versioned indoor geometries."""

import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

root = Path(__file__).resolve().parents[2]
cases = json.loads((root / "contracts/examples/review-process.json").read_text(encoding="utf8"))["cases"]
out = root / "workspace/acceptance/reviewer-process/browser"
out.mkdir(parents=True, exist_ok=True)


def click(page, label):
    page.get_by_role("button", name=label, exact=True).click()


def verify(page):
    expect(page.locator(".rp-cases button")).to_have_count(6)
    stages = page.locator(".rp-stages button")
    boards = page.locator("svg.rw-plan")
    assert page.locator(".rw-body").evaluate("e => getComputedStyle(e).display") == "grid"
    for index, run in enumerate(cases):
        page.locator(".rp-cases button").nth(index).click()
        expect(boards).to_have_count(2)
        expect(page.locator(".rp-summary")).to_contain_text("两类路径冲突均已消除")
        expect(page.locator(".rp-request")).to_have_count(len(run["requests"]))
        for j, key in enumerate(["before", "after"]):
            v = run["pair"][key]
            drawn = boards.nth(j).locator("[data-route]").evaluate_all(
                "nodes => nodes.map(e => [e.dataset.route, [...e.points].map(p => [p.x,p.y])])")
            paths = {r["id"]: r for r in v["routes"]}
            assert drawn
            for route, points in drawn:
                expected = paths[route]["points"]
                assert len(expected) == len(points)
                assert all(abs(a-b) < .00002 for p,q in zip(points,expected) for a,b in zip(p,q))
        old = boards.first.get_attribute("viewBox")
        for n, q in enumerate(run["requests"]):
            page.locator(".rp-request button").nth(n).click()
            expect(page.locator(".rp-detail")).to_contain_text(q["evidence"]["request"])
            assert boards.first.get_attribute("viewBox") != old
            assert boards.first.get_attribute("viewBox") == boards.last.get_attribute("viewBox")
            expect(boards.last.locator("[data-route]")).to_have_count(len(q["evidence"]["routeIds"]))
            page.locator(".rp-detail summary").click()
            expect(page.locator(".rp-detail")).to_contain_text(q["evidence"]["doorIds"][0])
        click(page, "全图")
        stages.nth(0).click()
        expect(boards).to_have_count(1)
        expect(page.locator("[data-room]")).to_have_count(len(run["steps"][0]["rooms"]))
        page.locator(".rp-step").last.click()
        expect(page.locator("[data-room]")).to_have_count(len(run["pair"]["before"]["rooms"]))
        stages.nth(1).click()
        page.locator(".rp-request button").first.click()
        expect(page.locator(".rp-detail")).to_contain_text("Layout")
        stages.nth(2).click()
        expect(page.locator(".rp-trial")).to_have_count(len(run["trials"]))
        page.locator(".rp-edit").first.click()
        click(page, "并排")
        expect(boards).to_have_count(2)
        stages.nth(3).click()
        click(page, "改案")
        click(page, "隐藏流线")
        expect(page.locator("[data-route]")).to_have_count(0)
        click(page, "医护")
        expect(page.locator("[data-route]")).to_have_count(run["flows"][1]["staff"]["count"])
        click(page, "热力")
        expect(page.locator(".rw-legend")).to_contain_text("六类主路径")
        click(page, "分区")
        expect(page.locator(".rw-legend")).to_contain_text("门诊诊察区")
        click(page, "叠加")
        expect(page.get_by_text("赭色虚线为原案")).to_be_visible()
        click(page, "并排")


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, channel="chrome")
    for url in ("http://127.0.0.1:4186/?review=process", (root / "../docs/reviewer/Reviewer.html").as_uri()):
        local = url.startswith("file:")
        page = browser.new_page(offline=local, viewport={"width": 1440, "height": 900})
        errors, requests = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append(r.url))
        page.goto(url)
        verify(page)
        page.locator(".rp-cases button").first.click()
        if local:
            for width in (390, 768, 1024, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert all(b.bounding_box()["height"] > 235 for b in page.locator("svg.rw-plan").all())
                page.screenshot(path=out / f"process-{width}.png", full_page=True)
            page.locator(".rp-play").click()
            expect(page.locator("#sequence")).to_have_value("1", timeout=3500)
            page.locator(".rp-play").click()
            expect(page.locator("#sequence")).to_have_value("1")
            page.locator(".rp-play").click()
            expect(page.locator(".rp-summary")).to_contain_text("两类路径冲突均已消除", timeout=24000)
            assert not any(r.startswith(("http:", "https:")) for r in requests)
        assert not errors, errors
        print("PASS", url, flush=True)
        page.close()
    browser.close()
