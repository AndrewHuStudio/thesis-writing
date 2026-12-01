# -*- coding: utf-8 -*-
"""Feed deterministic events to the real Rhino controls in a disposable /new process."""
import json
import os
import traceback

import clr
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field
import Rhino
for library in ("Eto", "WindowsBase", "PresentationCore", "PresentationFramework", "System.Text.Json"):
    clr.AddReference(library)
from Eto.Drawing import Point, Size
from Eto.Forms import Form
from System import Action, Activator, Array, Object
from System.IO import File
from System.Reflection import Assembly, BindingFlags
from System.Text.Json import JsonDocument, JsonDocumentOptions
from System.Windows import UIElement
from System.Windows.Controls import TextBlock
from System.Windows.Media import VisualTreeHelper
from System.Windows.Threading import DispatcherPriority

flags = BindingFlags.Instance | BindingFlags.NonPublic
target = os.environ["COORDINATOR_TEST_DIR"]


def field(obj, name):
    return read_field(obj, name)


def call(obj, name, *values):
    return obj.GetType().GetMethod(name, flags).Invoke(obj, Array[Object](values))


def element(data):
    with JsonDocument.Parse(json.dumps(data, ensure_ascii=False), JsonDocumentOptions()) as parsed:
        return parsed.RootElement.Clone()


def visible_text(node):
    if isinstance(node, TextBlock) and node.IsVisible:
        yield node.Text
    for index in range(VisualTreeHelper.GetChildrenCount(node)):
        for text in visible_text(VisualTreeHelper.GetChild(node, index)):
            yield text


def verify_summary_arrow(turn_type):
    turn = Activator.CreateInstance(turn_type, True)
    try:
        call(turn, "Finish", u"已完成", True)
        toggle = field(field(turn, "section"), "toggle")
        toggle.ApplyTemplate()
        arrow = toggle.Template.FindName("Arrow", toggle)
        static = BindingFlags.Static | BindingFlags.NonPublic
        hover = clr.GetClrType(UIElement).GetField("IsMouseOverPropertyKey", static).GetValue(None)
        focus = clr.GetClrType(UIElement).GetField("IsKeyboardFocusedPropertyKey", static).GetValue(None)
        try:
            assert not toggle.IsChecked and arrow.StrokeThickness == 1.25
            toggle.SetValue(hover, True)
            call(toggle, "OnClick")
            assert toggle.IsChecked and arrow.RenderTransform.Angle == 90
            assert arrow.StrokeThickness == 1.25
            toggle.ClearValue(hover)
            toggle.SetValue(focus, True)
            call(toggle, "OnClick")
            assert not toggle.IsChecked and arrow.RenderTransform.Value.IsIdentity
            assert arrow.StrokeThickness == 1.25
        finally:
            toggle.ClearValue(hover)
            toggle.ClearValue(focus)
    finally:
        turn.Dispose()


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count
    asm = Assembly.LoadFile(os.environ["COORDINATOR_TEST_RHP"])
    turn_type = asm.GetType("OutpatientRhino.CoordinatorTurn")
    verify_summary_arrow(turn_type)
    chat = Activator.CreateInstance(asm.GetType("OutpatientRhino.ChatTimeline"), True)
    form = Form()
    form.Content = chat
    form.ClientSize, form.Location = Size(320, 340), Point(-3000, 0)
    form.Show()

    def layout():
        form.ControlObject.UpdateLayout()
        form.ControlObject.Dispatcher.Invoke(Action(lambda: None), DispatcherPriority.ApplicationIdle)
        form.ControlObject.UpdateLayout()

    def new_turn():
        turn = Activator.CreateInstance(turn_type, True)
        # ChatTimeline.Add takes its optional follow argument at this reflection boundary.
        add = chat.GetType().GetMethod("Add", flags)
        args = [turn] + [p.DefaultValue for p in add.GetParameters()[1:]]
        add.Invoke(chat, Array[Object](args))
        return turn

    def observe(turn, stage, **data):
        data["stage"] = stage
        call(turn, "Observe", element(data))

    def dispatch(turn):
        observe(turn, "coordinator", event="call", action="extract", name=u"解读任务书", delegated=True,
                handoff={"from":"mediplan", "to":"requirements", "id":"extract"})

    try:
        first = new_turn()
        call(first, "Append", u"第一段")
        call(first, "Append", u"说明")
        assert field(first, "steps").Items.Count == 0
        dispatch(first)
        dispatch(first)
        assert field(first, "steps").Items.Count == 1
        owner = field(first, "child")
        rows = field(owner, "steps").Items
        observe(first, "task", status="running", tools=["read_brief"])
        original = rows[0].Control
        observe(first, "task", status="running", tools=["read_brief"], activity=u"已读取原文")
        assert rows.Count == 1 and rows[0].Control == original
        observe(first, "task", status="running", tools=["interpret_brief"])
        assert rows.Count == 2 and field(original, "detail").Text == u"已完成"
        second = rows[1].Control
        source = {"source":u"第 2 段", "quote":u"核对首层出入口。"}
        for repetition in range(2):
            observe(first, "task", status="running", verified_findings=[source])
        assert sum(1 for s in visible_text(first.ControlObject) if s==u"需求分析智能体") == 0
        call(field(second,"toggle"), "OnClick")
        layout()
        texts=list(visible_text(first.ControlObject))
        assert texts.count(u"第 2 段 · 「核对首层出入口。」") == 1, texts
        assert u"执行者 · 需求分析智能体" in texts
        call(first,"EndCall",u"已完成",None,element({}),element({}))
        call(first,"Finish",u"已完成",True)
        assert field(field(first,"section"),"toggle").IsChecked and field(second,"toggle").IsChecked

        # A later coordinator error must leave the returned tool successful.
        interrupted = new_turn()
        observe(interrupted, "coordinator", event="call", action="inspect", name=u"查阅需求资料", delegated=False)
        call(interrupted,"EndCall",u"已完成",u"已查阅清单",element({}),element({}))
        observe(interrupted,"coordinator",event="thinking")
        call(interrupted,"EndCall",u"运行失败",u"模型回复未完整返回。",element({}),element({}))
        call(interrupted,"Finish",u"部分完成",True)
        trace=field(interrupted,"steps").Items
        assert trace.Count==2 and field(trace[0].Control,"detail").Text==u"已完成"
        assert field(trace[1].Control,"detail").Text==u"运行失败"
        assert field(field(interrupted,"section"),"title").Text==u"处理工具返回结果失败 · 部分完成"

        # Reach the bottom, scroll away, then append genuine row controls below the viewport.
        follow = new_turn()
        dispatch(follow)
        for i in range(20):
            observe(follow,"task",status="running",tools=["step-%d" % i])
        call(chat,"Follow")
        layout()
        viewer = chat.GetType().GetProperty("NativeViewer", flags).GetValue(chat)
        assert viewer.ScrollableHeight>200 and abs(viewer.VerticalOffset-viewer.ScrollableHeight)<2
        call(chat,"ScrollBy",-170.0)
        layout()
        offset = viewer.VerticalOffset
        assert not field(chat,"followsLatest")
        for i in range(20,23):
            observe(follow,"task",status="running",tools=["step-%d" % i])
            call(chat,"Follow")
        layout()
        assert abs(offset-viewer.VerticalOffset)<1
        call(follow,"EndCall",u"运行失败",u"模拟读取错误",element({}),element({}))
        call(follow,"Finish",u"部分完成",False)
        failed_title=field(field(follow,"section"),"title").Text
        assert "step-22" in failed_title and u"部分完成" in failed_title, failed_title
        child=field(follow,"steps").Items[0].Control
        failed_header=field(child,"steps").Items[22].Control
        assert field(failed_header,"detail").Text==u"运行失败"
        call(field(failed_header,"toggle"),"OnClick")
        layout()
        texts=list(visible_text(failed_header.ControlObject))
        assert any(u"模拟读取错误" in text for text in texts), texts
        assert abs(offset-viewer.VerticalOffset)<1

        call(chat,"Bottom")
        layout()
        assert abs(viewer.VerticalOffset-viewer.ScrollableHeight)<2
        assert viewer.ExtentWidth <= viewer.ViewportWidth + 1
        return "PASS: consistent summary arrow; deduplicated dispatch, stage and citation; stable row; manual expansion; named failure; bottom-follow and scroll-up anchor at 320px."
    finally:
        form.Close()
        chat.Dispose()


try:
    result = run()
except Exception:
    result = "FAIL: "+traceback.format_exc()
File.WriteAllText(os.path.join(target,"timeline-smoke.txt"),result)
Rhino.RhinoApp.RunScript("_-Exit", False)
