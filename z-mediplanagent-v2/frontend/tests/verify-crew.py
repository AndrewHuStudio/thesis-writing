"""Check that the explicit local replay renders the four original agents without submitting a design."""
import argparse
import re
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

options = argparse.ArgumentParser()
options.add_argument('--url', default='http://127.0.0.1:5173/')
options.add_argument('--screens', type=Path)
args = options.parse_args()

with sync_playwright() as p:
    browser = p.chromium.launch(channel='chrome')
    page = browser.new_page(viewport={'width': 1090, 'height': 1050})
    posts, errors = [], []
    page.on('request', lambda r: posts.append(r.url) if r.method == 'POST' else None)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(args.url.rstrip('/') + '/?demo=crew', wait_until='networkidle')
    expect(page.locator('.chat-header')).to_contain_text('模拟', timeout=3000)
    tree = page.get_by_role('tree', name='本轮协作')
    for name in ['Lead', 'Analyst', 'Topology', 'Layout']:
        expect(tree.get_by_role('treeitem', name=name, exact=True)).to_have_count(1, timeout=15000)
    expect(tree.locator('[data-kind=agent]')).to_have_count(4)
    expect(tree.locator('[data-kind=tool]')).to_have_count(3)
    expect(page.locator('.decision-card')).to_be_visible()
    expect(page.get_by_text('等待确认门诊设计条件', exact=True)).to_be_visible(timeout=9000)
    if args.screens:
        args.screens.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=args.screens / 'V2-crew.png', animations='disabled')
    tree.get_by_role('button', name='Topology: 等待输入', exact=False).click()
    expect(page.locator('.decision-card')).to_contain_text('场地边界')
    tree.get_by_role('button', name='Analyst: 等待输入', exact=False).click()
    expect(page.locator('.decision-card')).to_contain_text('门诊优先采用哪种空间组织')
    card = page.locator('.decision-card')
    def choose(name):
        card.get_by_role('button', name=re.compile(name)).first.click()
    choose('公共主廊式')
    area = card.get_by_role('textbox', name='总建筑面积')
    area.fill('4000')
    area.press('Enter')
    choose('选择红线')
    choose('选取示例边界')
    choose('选择退线')
    choose('选取示例边界')
    choose('检验与采样')
    choose('下一项决策')
    choose('采用后勤流线分设')
    choose('提交全部决策')
    expect(page.locator('.answer-body')).to_contain_text('按确认条件', timeout=18000)
    expect(page.get_by_text('118 个空间 · 132 条关系', exact=False).first).to_be_visible()
    page.get_by_role('button', name='查看空间拓扑图谱').click()
    expect(page.get_by_role('dialog', name='空间拓扑图谱')).to_be_visible()
    if args.screens:
        page.wait_for_timeout(800)
        page.screenshot(path=args.screens / 'V2-topology.png', animations='disabled')
    page.keyboard.press('Escape')
    editor = page.get_by_role('textbox', name='询问 MediPlan')
    editor.fill('再演示一次')
    editor.press('Enter')
    page.get_by_role('button', name='停止执行').click()
    expect(page.get_by_text('已停止模拟执行', exact=True)).to_be_visible()
    assert not posts and not errors, (posts, errors)
    browser.close()
    print('Four-agent replay, tool nodes, decision navigation, 5 answers, topology, stop and no POST verified')
