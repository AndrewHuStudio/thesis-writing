"""Run against a local Vite server. Supply a directory with one DOCX, one DXF and two PDFs."""
import argparse
import hashlib
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

args = argparse.ArgumentParser()
args.add_argument("sources", type=Path)
args.add_argument("--url", default="http://127.0.0.1:5173")
args.add_argument("--width", default=1100, type=int)
args.add_argument("--height", default=760, type=int)
args.add_argument("--screens", type=Path)
config = args.parse_args()
assert urlparse(config.url).hostname in ("127.0.0.1", "localhost", "::1")
pdfs = sorted(config.sources.glob("*.pdf"))
word, = config.sources.glob("*.docx")
cad, = config.sources.glob("*.dxf")
assert len(pdfs) == 2

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": config.width, "height": config.height}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(8000)
    page.goto(config.url, wait_until="networkidle")
    composer = page.get_by_role("form", name="消息输入")
    picker = composer.locator('input[type=file]')
    send = composer.get_by_role("button", name="发送消息")
    chips = composer.locator(".welcome-attachment")

    def screenshot(name):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if page.locator('.chat-scroll').count():
            assert page.locator('.chat-scroll').evaluate("(el) => el.scrollWidth <= el.clientWidth + 1")
        if config.screens:
            config.screens.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=config.screens / f"{config.width}-{name}.png", animations="disabled")

    def submit(files):
        with page.expect_response("**/api/mediplan/inspect", timeout=40000) as response:
            send.click()
        receipt = response.value.json()
        assert response.value.ok, receipt
        assert [item["sha256"] for item in receipt["items"]] == [hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
        expect(page.locator(".intake-receipt").last.locator(".intake-source")).to_have_count(len(files))
        expect(page.locator(".chat-run-status").last).to_contain_text("未启动")
        print([i["role"] for i in receipt["items"]], [i["detail"] for i in receipt["items"]], receipt["check"])
        return receipt

    screenshot("home")
    assert picker.evaluate("(el) => el.multiple"), "A single selection cannot deliver the two PDF files"
    with page.expect_file_chooser() as chooser:
        composer.get_by_role("button", name="添加资料或场地条件").click()
        composer.get_by_role("button", name="上传任务书").click()
    chooser.value.set_files(pdfs)
    expect(chips).to_have_count(2)
    for i, path in enumerate(pdfs):
        chips.nth(i).locator("select").select_option("site" if path.name.startswith("ZP-") else "brief")
    screenshot("selected")
    data = submit(pdfs)
    assert all(item["state"] in ("read", "reference") for item in data["items"])
    assert data["check"]["state"] != "checked"
    screenshot("pdf")
    page.reload(wait_until="networkidle")
    picker.set_input_files([word, cad, pdfs[0]])
    expect(chips).to_have_count(3)
    chips.nth(2).get_by_role("button").click()
    expect(chips).to_have_count(2)
    data = submit([word, cad])
    assert data["check"]["state"] == "checked" and len(data["check"]["project"]) == 64
    expect(chips).to_have_count(0)
    expect(page.locator(".intake-preview [data-kind=agent][data-status=idle]")).to_have_count(4)
    expect(page.locator(".intake-preview [data-kind=tool]")).to_have_count(0)
    page.wait_for_timeout(450)
    screenshot("word-dxf")
    picker.set_input_files([{"name": "same.pdf", "mimeType": "application/pdf", "buffer": b"bad1"},
                            {"name": "same.pdf", "mimeType": "application/pdf", "buffer": b"bad2"}])
    expect(chips).to_have_count(2)
    with page.expect_response("**/api/mediplan/inspect") as broken:
        send.click()
    bad = broken.value.json()
    assert bad["check"]["state"] == "blocked"
    assert len({i["sha256"] for i in bad["items"]}) == 2
    expect(page.locator(".intake-receipt").last).to_contain_text("same.pdf")
    expect(chips).to_have_count(2)
    assert not errors, errors
    browser.close()
