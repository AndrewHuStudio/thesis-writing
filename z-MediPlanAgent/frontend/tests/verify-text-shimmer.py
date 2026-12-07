import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

URL = "http://127.0.0.1:4174/"
parser = argparse.ArgumentParser()
parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[2] / "workspace/acceptance/f02-text-shimmer")
OUTPUT = parser.parse_args().output
OUTPUT.mkdir(parents=True, exist_ok=True)
SHINE = "[data-shimmer-active]"


def tool_summary(turn, text):
    return turn.locator(".chat-tool > summary").filter(has_text=text)


def send(page, text):
    editor = page.get_by_role("textbox", name="询问 MediPlan")
    editor.fill(text)
    editor.press("Enter")


def assert_static(summary):
    label = summary.locator(".execution-label")
    expect(label).not_to_have_attribute("data-shimmer-active", "true")
    assert label.evaluate("el => getComputedStyle(el).backgroundImage === 'none'")
    assert label.evaluate("el => getComputedStyle(el).color !== 'rgba(0, 0, 0, 0)'")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 1080})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    assert page.goto(URL, wait_until="networkidle").ok
    send(page, "请帮我生成一个医院门诊平面。")
    first = page.locator(".chat-turn").first
    crew = first.locator(".chat-crew summary")
    research = tool_summary(first, "检索医疗建筑规范")
    expect(crew.locator(SHINE)).to_be_visible()
    expect(first.locator(f".chat-thinking{SHINE}")).to_be_visible()
    expect(research.locator(SHINE)).to_be_visible()
    research.press("Enter")
    research_row = research.locator("..")
    expect(research_row.locator('.chat-tool-step[data-state="running"]')).to_have_count(2)
    expect(research_row.locator(f".chat-tool-step {SHINE}")).to_have_count(2)
    page.screenshot(path=OUTPUT / "01-running-1440.png", animations="allow")
    expect(research_row.locator('.chat-tool-step[data-state="running"]')).to_have_count(1)
    expect(research.locator(SHINE)).to_be_visible()
    expect(research_row.locator(f".chat-tool-step {SHINE}")).to_have_count(1)
    expect(research.locator('.chat-tool-state[data-state="done"]')).to_be_visible()
    expect(research_row.locator(f".chat-tool-step {SHINE}")).to_have_count(0)
    assert_static(research)
    research.press("Enter")

    # Timing checks use computed positions so they also catch restarted JS-driven animations.
    samples = crew.evaluate("""async (summary) => {
      const label = summary.querySelector('.execution-label');
      const elapsed = summary.querySelector('.chat-elapsed');
      const frames = [];
      const start = performance.now();
      while (performance.now() - start < 3300) {
        await new Promise(requestAnimationFrame);
        frames.push({
          position: parseFloat(getComputedStyle(label).backgroundPositionX),
          time: performance.now(),
          elapsed: elapsed.textContent
        });
      }
      return frames;
    }""")
    assert all(isinstance(frame["position"], (int, float)) for frame in samples), samples[:4]
    ticks = 0
    for before, after in zip(samples, samples[1:]):
        if before["elapsed"] != after["elapsed"] and 18 < before["position"] < 85 and after["time"] - before["time"] < 120:
            ticks += 1
            assert after["position"] <= before["position"] + 3, (before, after)
    assert len({frame["elapsed"] for frame in samples}) >= 3 and ticks > 0, samples[::20]
    assert max(frame["position"] for frame in samples) - min(frame["position"] for frame in samples) > 70

    gcn = tool_summary(first, "读取领域先验图")
    expect(gcn.locator(SHINE)).to_be_visible(timeout=9000)
    gcn.press("Enter")
    expect(page.get_by_text("空间拓扑设计已暂停，等待模拟重试", exact=True)).to_be_visible()
    expect(gcn.locator('.chat-tool-state[data-state="running"]')).to_be_visible()
    assert gcn.locator('.chat-tool-state svg').evaluate("el => getComputedStyle(el).animationName") == "none"
    expect(first.locator(SHINE)).to_have_count(0)
    expect(first.locator('.ui-acrc__act[data-live]')).to_have_count(0)
    assert_static(crew)
    assert_static(gcn)
    page.screenshot(path=OUTPUT / "02-paused-1440.png", animations="allow")

    expect(crew.locator(SHINE)).to_be_visible(timeout=5000)
    expect(gcn.locator(SHINE)).to_be_visible()
    expect(gcn.locator('.chat-tool-state[data-state="failed"]')).to_be_visible()
    assert_static(gcn)
    gcn.press("Enter")
    retry = tool_summary(first, "重试 GCN 推理")
    expect(retry.locator("svg[data-icon='RefreshCw']")).to_be_visible()
    expect(retry.locator(SHINE)).to_be_visible()
    expect(retry.locator('.chat-tool-state[data-state="done"]')).to_be_visible()
    assert_static(retry)
    expect(crew).to_contain_text("已完成多智能体协作", timeout=18000)
    expect(first.locator(SHINE)).to_have_count(0)
    assert_static(crew)
    crew.press("Enter")
    expect(first.locator(SHINE)).to_have_count(0)
    crew.press("Enter")

    send(page, "请进一步复核设计约束。")
    second = page.locator(".chat-turn").nth(1)
    second_crew = second.locator(".chat-crew summary")
    expect(second_crew.locator(SHINE)).to_be_visible(timeout=6000)
    expect(first.locator(SHINE)).to_have_count(0)
    page.get_by_role("button", name="停止模拟执行").click()
    expect(second_crew).to_contain_text("多智能体协作已停止")
    expect(second.locator(SHINE)).to_have_count(0)

    page.set_viewport_size({"width": 390, "height": 820})
    send(page, "请检查项目资料。")
    third = page.locator(".chat-turn").nth(2)
    third_crew = third.locator(".chat-crew summary")
    source = tool_summary(third, "读取项目资料")
    expect(source.locator(SHINE)).to_be_visible(timeout=6000)
    expect(third_crew).to_contain_text("等待用户输入")
    assert_static(third_crew)
    assert_static(source)
    expect(third.locator(SHINE)).to_have_count(0)
    page.screenshot(path=OUTPUT / "03-waiting-390.png", animations="allow")
    expect(source.locator(SHINE)).to_be_visible(timeout=5000)
    expect(third_crew).to_contain_text("多智能体协作失败")
    expect(source.locator('.chat-tool-state[data-state="failed"]')).to_be_visible()
    expect(page.locator(SHINE)).to_have_count(0)
    assert_static(third_crew)
    assert_static(source)

    reduced = browser.new_page(viewport={"width": 390, "height": 820}, reduced_motion="reduce")
    reduced.on("pageerror", lambda error: errors.append(str(error)))
    assert reduced.goto(URL, wait_until="networkidle").ok
    send(reduced, "请帮我生成医院门诊平面。")
    reduced_crew = reduced.locator(".chat-crew summary")
    reduced_research = tool_summary(reduced.locator(".chat-turn").first, "检索医疗建筑规范")
    expect(reduced_research.locator('.chat-tool-state[data-state="running"]')).to_be_visible(timeout=8000)
    expect(reduced.locator(".chat-thinking")).to_be_visible()
    expect(reduced.locator(SHINE)).to_have_count(0)
    assert_static(reduced_crew)
    assert_static(reduced_research)
    assert reduced_research.locator('.chat-tool-state svg').evaluate("el => getComputedStyle(el).animationName") == "none"
    assert not errors, errors
    result = {"parallel_calls": 2, "elapsed_ticks_without_restart": ticks,
              "elapsed_labels_sampled": sorted({frame["elapsed"] for frame in samples}),
              "states": ["running", "paused", "running after pause", "done", "stopped",
                         "waiting", "running after wait", "failed", "reduced motion"],
              "page_errors": errors}
    (OUTPUT / "chrome.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    browser.close()
