# -*- coding: utf-8 -*-
"""Check independent reply case layouts and restoration in a disposable Rhino /new process."""
import json
import os
import sys
import traceback

import clr
import Rhino

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field

for library in ("Eto", "WindowsBase", "PresentationCore", "PresentationFramework", "System.Text.Json"):
    clr.AddReference(library)
from Eto.Drawing import Point, Size
from Eto.Forms import Form
from System import Activator, Array, DateTime, Object, String
from System.Collections.Generic import Dictionary
from System.IO import File
from System.Reflection import Assembly, BindingFlags
from System.Text.Json import JsonDocument, JsonDocumentOptions


flags = BindingFlags.Instance | BindingFlags.NonPublic
row_type = Dictionary[String, Object]
output = os.environ["REPLY_CASES_DIR"]


def call(obj, method, *args):
    return obj.GetType().GetMethod(method, flags).Invoke(obj, Array[Object](args))


def element(data):
    with JsonDocument.Parse(json.dumps(data, ensure_ascii=False), JsonDocumentOptions()) as doc:
        return doc.RootElement.Clone()


def row(kind, value):
    result = row_type()
    result["kind"], result["value"] = kind, value
    return result


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count
    asm = Assembly.LoadFile(os.environ["REPLY_CASES_RHP"])
    turn = Activator.CreateInstance(asm.GetType("OutpatientRhino.CoordinatorTurn"), True)
    options = [
        dict(name=u"江阴市新中医院", highlight=u"十字医疗街连接急诊、门诊、医技与住院部门。",
             url="https://www.gooood.cn/jiangyin-new-chinese-medicine-hospital-by-jiangsu-provincial-zhongrui-east-china-design.htm",
             image_url="https://oss.gooood.cn/uploads/2024/11/01-jiangyin-new-chinese-medicine-hospital-by-jiangsu-provincial-zhongrui-east-china-design-472x303.jpg"),
        dict(name=u"深圳市人民医院龙华分院", highlight=u"候诊和诊疗从前区进入，医护使用后区通道。",
             url="https://www.archdaily.cn/cn/1038605/shen-zhen-shi-ren-min-yi-yuan-long-hua-fen-yuan-perkins-and-will",
             image_url="https://images.adsttc.com/media/images/6983/771b/dddf/b60c/1d00/2692/medium_jpg/shenzhen-peoples-hospital-longhua-branch-perkins-and-will_3.jpg?1770223406"),
    ]
    handoff = dict(id="recommend_cases", **{"from": "mediplan", "to": "requirements"})
    report = {"options": options}
    try:
        call(turn, "Observe", element(dict(stage="coordinator", event="call", action="recommend_cases",
                                          name=u"查找参考案例", delegated=True, handoff=handoff)))
        call(turn, "Observe", element(dict(stage="task", status="running", tools=["recommend_cases"])))
        call(turn, "Observe", element(dict(stage="task", status="completed", tool="recommend_cases", cases=report)))
        call(turn, "EndCall", u"已完成", u"已核对案例", element({"cases": report}), element(handoff))
        call(turn, "Finish", u"已完成")
        snapshot = call(turn, "Capture", None)
    finally:
        turn.Dispose()

    panel = Activator.CreateInstance(asm.GetType("OutpatientRhino.OutpatientPanel", True))
    chat = read_field(panel, "chat")
    text = u"以下是本轮检索到的两个门诊案例。"
    call(panel, "RestoreTranscript", Array[row_type]([
        row("user", u"推荐门诊案例"), row("coordinator", snapshot), row("reply", text),
        row("user", u"你好"), row("reply", u"你好，有什么可以帮你？"),
        row("user", u"继续查找参考案例"), row("coordinator", snapshot),
    ]))
    reply = call(chat, "AddMarkdownReply")
    call(reply, "SetCases", element(list(reversed(options))))
    call(reply, "Update", text, True)

    items = read_field(chat, "messages").Items
    rows = [item.Control for item in items]
    traces = [control for control in rows if control.GetType().Name == "CoordinatorTurn"]
    assert len(traces) == 2 and all(read_field(trace, "outputs").Items.Count == 1 for trace in traces)
    replies = [control for control in rows if control.GetType().Name == "MarkdownReply"]
    assert len(replies) == 3
    assert call(replies[0], "Capture")["cases"].GetArrayLength() == 2
    assert call(replies[1], "Capture") == u"你好，有什么可以帮你？"
    exported = call(panel, "ConversationMarkdown").replace("\r\n", "\n")
    assert exported.count(u"## MediPlan\n\n" + text) == 2

    form = Form()
    form.ClientSize, form.Location = Size(530, 770), Point(-3000, 0)
    form.Content = panel
    form.Show()
    deadline = DateTime.UtcNow.AddSeconds(30)
    state = {"index": 0, "task": None}
    variants = [options, [], list(reversed(options))]
    query = """[...document.querySelectorAll('.reply-cases .reply-case')].map(row => {
        const cover = row.querySelector('.reply-case__cover').getBoundingClientRect();
        const info = row.querySelector('.reply-case__info').getBoundingClientRect();
        return {name: row.querySelector('h3').textContent, highlight: row.querySelector('p').textContent,
                url: row.querySelector('a').href, beside: cover.width > 0 && cover.right < info.left,
                y: row.getBoundingClientRect().top, separator: parseFloat(getComputedStyle(row).borderTopWidth)};
    })"""

    def advance(sender, args):
        try:
            assert DateTime.UtcNow < deadline, "WebView case list did not settle"
            index = state["index"]
            current = replies[index]
            web = read_field(current, "view")
            if not read_field(current, "fullyPresented") or not web.IsVisible:
                return
            task = state["task"]
            if task is None:
                state["task"] = web.CoreWebView2.ExecuteScriptAsync(query)
                return
            if not task.IsCompleted:
                return
            shown = json.loads(task.GetAwaiter().GetResult())
            expected = variants[index]
            assert [(item["name"], item["highlight"], item["url"]) for item in shown] == [
                (item["name"], item["highlight"], item["url"]) for item in expected], shown
            if shown:
                assert all(item["beside"] for item in shown) and shown[0]["y"] < shown[1]["y"]
                assert shown[1]["separator"] > 0, shown
            state.update(index=index + 1, task=None)
            if state["index"] == len(replies):
                finish("PASS: independent progress and final case list, legacy recovery, adjacent thumbnail and text, vertical rows, link order, no carryover")
        except Exception:
            finish("FAIL: " + traceback.format_exc())

    def finish(message):
        Rhino.RhinoApp.Idle -= advance
        File.WriteAllText(os.path.join(output, "reply-cases-smoke.txt"), message)
        form.Close()
        panel.Dispose()
        Rhino.RhinoApp.RunScript("_-Exit", False)

    Rhino.RhinoApp.Idle += advance


try:
    run()
except Exception:
    File.WriteAllText(os.path.join(output, "reply-cases-smoke.txt"), "FAIL: " + traceback.format_exc())
    Rhino.RhinoApp.RunScript("_-Exit", False)
