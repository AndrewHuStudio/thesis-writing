# -*- coding: utf-8 -*-
"""Run in a disposable Rhino with MEDIPLAN_DECISION_TEST_DIR and MEDIPLAN_DECISION_TEST_RHP."""
import json
import os
import sys
import traceback

import clr
import Rhino

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field, write_field

for library in ("Eto", "WindowsBase", "PresentationCore", "PresentationFramework"):
    clr.AddReference(library)

from Eto.Drawing import Point, Size
from Eto.Forms import Form
from System import Activator, Array, DateTime, Environment, Object
from System.IO import File, MemoryStream
from System.Reflection import Assembly, BindingFlags


TARGET = Environment.GetEnvironmentVariable("MEDIPLAN_DECISION_TEST_DIR")
PLUGIN = Environment.GetEnvironmentVariable("MEDIPLAN_DECISION_TEST_RHP")
FLAGS = BindingFlags.Instance | BindingFlags.NonPublic
FIXTURE = u"""import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path.cwd() / 's-门诊平面生成系统' / 'backend'))
from integrations import ai
from domain.inputs import DesignError
from orchestration import coordinator
ai.api_config = lambda *args, **kwargs: None

def respond(config, instruction, data, publish, *, reader):
    if 'answered_decision' in data:
        answer = data['answered_decision']
        assert answer['request'].startswith('请拟'), answer
        assert answer['answer'] in ('儿科', '发热门诊'), answer
        fail_once = Path(os.environ['MEDIPLAN_DECISION_TEST_DIR']) / 'failed-first-answer'
        if answer['answer'] == '发热门诊' and not fail_once.exists():
            fail_once.touch()
            raise DesignError('测试答复提交失败')
        return reader(iter(['final\\n', '已收到决定。']), publish)
    if 'pending_decision' in data:
        assert 'propose' not in data['available']
        return reader(iter(['final\\n', '继续核对资料。']), publish)
    spec = dict(question='先试排哪个门诊单元？',
                reason='拟定空间清单前需要确定试排范围。', blocked_action='propose',
                options=[dict(label='儿科', effect='优先整理儿科门诊与候诊空间。'),
                         dict(label='综合门诊', effect='核对多个诊疗单元和共享候诊。')])
    if data['message'] == '请拟第二份试排清单。':
        spec['reason'] = '根据当前门诊配置，拟定清单前请确定优先核对的功能范围与候诊组织。' * 5
        for option in spec['options']:
            option['effect'] *= 7
    return reader(iter(['request_decision ' + json.dumps(spec, ensure_ascii=False) + '\\n',
                        '可以开始核对试排范围。']), publish)

coordinator.stream_chat = respond
"""


def call(owner, name, *args):
    return owner.GetType().GetMethod(name, FLAGS).Invoke(owner, Array[Object](args))


def wait_until(predicate, description):
    until = DateTime.UtcNow.AddSeconds(25)
    while not predicate() and DateTime.UtcNow < until:
        Rhino.RhinoApp.Wait()
    assert predicate(), description


def task_done(task):
    wait_until(lambda: task.IsCompleted, "coordinator task timed out")
    return task.GetAwaiter().GetResult()


def run():
    File.WriteAllText(os.path.join(TARGET, "sitecustomize.py"), FIXTURE)
    Environment.SetEnvironmentVariable("PYTHONPATH", TARGET)
    panel_type = Assembly.LoadFile(PLUGIN).GetType("OutpatientRhino.OutpatientPanel", True)
    panel = Activator.CreateInstance(panel_type)
    form = Form()
    form.ClientSize, form.Location = Size(420, 720), Point(-3000, 0)
    form.Content = panel
    form.Show()

    def host():
        return read_field(panel, "decisionCardHost")

    def pending():
        return str(read_field(panel, "pendingDecision").ValueKind) == "Object"

    def browser():
        return read_field(host().Content, "view")

    def script(source):
        wait_until(lambda: host().Content is not None and read_field(host().Content, "ready"),
                   "the React decision card did not start")
        return json.loads(task_done(browser().ExecuteScriptAsync(source)))

    def wait_mode(mode):
        wait_until(lambda: script("document.querySelector('.ui-dcc')?.dataset.mode") == mode,
                   "the decision card did not enter " + mode)

    def click(selector):
        assert script("document.querySelector({0})?.click(); !!document.querySelector({0})".format(json.dumps(selector)))

    def key(selector, value):
        assert script("""(() => {{
            const element = document.querySelector({0});
            if (!element) return false;
            element.focus();
            element.dispatchEvent(new KeyboardEvent('keydown', {{key: {1}, bubbles: true}}));
            return true;
        }})()""".format(json.dumps(selector), json.dumps(value)))

    def draft(text):
        script("""(() => {{
            const input = document.querySelector('.ui-dcc__input');
            Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, {0});
            input.dispatchEvent(new Event('input', {{bubbles: true}}));
        }})()""".format(json.dumps(text)))
        wait_until(lambda: read_field(panel, "decisionDraft") == text, "draft did not reach the session")

    def wait_for_answer():
        wait_until(lambda: not pending() or read_field(panel, "decisionError") is not None,
                   "decision submission did not complete")

    def screenshot(name):
        wait_until(lambda: host().Content.Height > 45 or name == "deferred", "card did not resize")
        wait_until(lambda: script("!document.querySelector('.ui-dcc__box').getAnimations().some(a => a.playState === 'running')"),
                   "card entrance animation did not settle")
        assert script("document.getElementById('root').scrollWidth <= document.getElementById('root').clientWidth + 1"), "horizontal overflow"
        with MemoryStream() as image:
            core = browser().CoreWebView2
            image_format = core.GetType().GetMethod("CapturePreviewAsync").GetParameters()[0].ParameterType.GetEnumValues().GetValue(0)
            task_done(core.CapturePreviewAsync(image_format, image))
            File.WriteAllBytes(os.path.join(TARGET, name + ".png"), image.ToArray())

    try:
        task_done(call(panel, "SubmitAsync", u"请拟试排空间清单，需要时请我决定范围。"))
        wait_mode("full")
        assert pending() and script("document.querySelector('.ui-dcc__reason').textContent") == u"拟定空间清单前需要确定试排范围。"
        screenshot("expanded")
        form.ClientSize = Size(320, 650)
        screenshot("narrow")
        draft(u"保留这条卡内草稿")
        key(".ui-dcc__opt", "Escape")
        wait_mode("min")
        assert pending() and read_field(panel, "decisionDeferred")
        screenshot("deferred")
        task_done(call(panel, "SubmitAsync", u"先核对现有资料"))
        assert pending() and read_field(panel, "decisionDeferred"), "independent turn lost the pending decision"

        replacement = Activator.CreateInstance(panel_type)
        form.Content = replacement
        replacement.RestoreLivePanel(panel, "")
        panel.Dispose()
        panel = replacement
        assert pending() and read_field(panel, "decisionDeferred"), "session reload lost the pending decision"
        wait_mode("min")
        click(".ui-dcc__show")
        wait_mode("full")
        assert script("document.querySelector('.ui-dcc__input').value") == u"保留这条卡内草稿"
        key(".ui-dcc__opt", "1")
        wait_for_answer()
        assert not pending() and read_field(panel, "conversationHistory").ToArray()[-1]["user"] == u"儿科"
        wait_until(lambda: not host().Content.Visible, "the acknowledged card did not close")

        task_done(call(panel, "SubmitAsync", u"请拟第二份试排清单。"))
        wait_mode("full")
        wait_until(lambda: script("""(() => {
            const root = document.getElementById('root');
            return getComputedStyle(root).overflowX === 'hidden'
                && getComputedStyle(root).overflowY === 'auto'
                && root.scrollHeight > root.clientHeight
                && root.scrollWidth <= root.clientWidth + 1;
        })()"""), "a long card must scroll vertically only")
        read_field(panel, "composer").Text = u"新聊天的草稿"
        draft(u"发热门诊")
        key(".ui-dcc__input", "Enter")
        wait_for_answer()
        assert pending() and script("document.querySelector('.ui-dcc__input').value") == u"发热门诊"
        wait_until(lambda: u"答复尚未确认" in (script("document.querySelector('.ui-dcc__feedback')?.textContent") or ""),
                   "failed response did not display retry")
        screenshot("retry")
        click(".ui-dcc__send")
        wait_until(lambda: not pending(), "retry did not resolve the pending decision")
        assert not pending() and read_field(panel, "conversationHistory").ToArray()[-1]["user"] == u"发热门诊"
        assert read_field(panel, "composer").Text == u"新聊天的草稿"

        task_done(call(panel, "SubmitAsync", u"请拟第三份试排清单。"))
        assert pending()
        write_field(panel, "briefText", u"已更换任务书")
        call(panel, "UpdateButtons")
        assert not pending(), "a stale decision remained available"
        File.WriteAllText(os.path.join(TARGET, "result.txt"),
                          "PASS: React card, reason, keyboard option, fold, independent turn, restored draft, retry, separate composer, stale context.")
    finally:
        form.Close()
        panel.Dispose()


if TARGET and PLUGIN:
    document = Rhino.RhinoDoc.ActiveDoc
    if document and not document.Path and not document.Objects.Count:
        try:
            run()
        except Exception:
            File.WriteAllText(os.path.join(TARGET, "result.txt"), "FAIL: " + traceback.format_exc())
        finally:
            document.Modified = False
            Rhino.RhinoApp.RunScript("_-Exit", False)
