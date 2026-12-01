# -*- coding: utf-8 -*-
"""Offline Rhino /new smoke test. Set REPLY_SCROLL_DIR and REPLY_SCROLL_RHP for the test process."""
import os
import traceback

import clr
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field
import Rhino
from System import Activator, Array, DateTime, Object
from System.IO import File
from System.Reflection import Assembly, BindingFlags
for assembly_name in ("WindowsBase", "PresentationCore", "PresentationFramework", "Eto"):
    clr.AddReference(assembly_name)
from Eto.Drawing import Point as EtoPoint, Size
from Eto.Forms import Form
from System.Windows.Controls.Primitives import DragDeltaEventArgs, Thumb

flags = BindingFlags.Instance | BindingFlags.NonPublic


def field(obj, name):
    return read_field(obj, name)


def prop(obj, name):
    return obj.GetType().GetProperty(name, flags).GetValue(obj)


def invoke(obj, name, args):
    return obj.GetType().GetMethod(name, flags).Invoke(obj, Array[Object](args))


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    if not doc or doc.Path or doc.Objects.Count:
        raise Exception("Expected a disposable empty Rhino document")
    assembly = Assembly.LoadFile(os.environ["REPLY_SCROLL_RHP"])
    panel = Activator.CreateInstance(assembly.GetType("OutpatientRhino.OutpatientPanel", True))
    form = Form()
    form.ClientSize = Size(514, 872)
    form.Location = EtoPoint(-3600, 0)
    form.Content = panel
    form.Show()
    chat = field(panel, "chat")
    invoke(chat, "Say", [u"我想做一个医院平面的生成", True])
    reply = invoke(chat, "AddMarkdownReply", [])
    brief = u"一段简短的回复。"
    long_text = (u"### 功能分区\n\n- 门诊、急诊和医技科室。\n- " +
                 u"沿公共走廊组织患者流线。" * 6 + u"\n\n") * 18
    invoke(reply, "Update", [brief, True])
    state = dict(stage="short", start=DateTime.UtcNow, height=0)

    def tick(sender, args):
        try:
            if (DateTime.UtcNow - state["start"]).TotalSeconds > 50:
                raise Exception("Timed out at " + state["stage"])
            viewer = prop(chat, "NativeViewer")
            web = field(reply, "view")
            plain = state["stage"] == "fallback"
            if not viewer or (not plain and not web.IsVisible):
                return
            target = brief if state["stage"] in ("short", "shrink") else long_text
            if prop(field(reply, "playback"), "VisibleText") != target:
                return
            viewer.UpdateLayout()
            bar = viewer.Template.FindName("PART_VerticalScrollBar", viewer)
            if plain:
                native = field(reply, "fallback")
                assert native.IsVisible and native.ActualHeight > viewer.ViewportHeight
                assert bar.IsVisible and viewer.ExtentHeight >= native.ActualHeight
                result = "PASS: short, long Markdown, drag, resize, reach bottom, shrink and plain text"
                end(result)
                return
            if state["stage"] == "short":
                assert not bar.IsVisible and viewer.ScrollableHeight == 0
                invoke(reply, "Update", [long_text, True])
                state["stage"] = "long"
                return
            if state["stage"] == "long":
                if web.ActualHeight <= viewer.ViewportHeight + 100:
                    return
                assert viewer.ExtentHeight >= web.ActualHeight and bar.IsVisible, (
                    "Long reply has no draggable scrollbar", web.ActualHeight, viewer.ExtentHeight, viewer.ViewportHeight)
                track = bar.Template.FindName("PART_Track", bar)
                assert track.Thumb.IsVisible and track.Thumb.ActualWidth > 0
                viewer.ScrollToTop()
                viewer.UpdateLayout()
                drag = DragDeltaEventArgs(0, 48)
                drag.RoutedEvent = Thumb.DragDeltaEvent
                track.Thumb.RaiseEvent(drag)
                viewer.UpdateLayout()
                assert viewer.VerticalOffset > 0, "Dragging the thumb must move the reply"
                state["height"] = web.ActualHeight
                form.ClientSize = Size(330, 740)
                state["stage"] = "resize"
                return
            if state["stage"] == "resize":
                if web.ActualHeight <= state["height"] + 12:
                    return
                assert viewer.ExtentHeight >= web.ActualHeight and bar.IsVisible
                viewer.ScrollToBottom()
                viewer.UpdateLayout()
                assert abs(viewer.VerticalOffset - viewer.ScrollableHeight) < 1
                invoke(reply, "Update", [brief, True])
                state["stage"] = "shrink"
                return
            if web.ActualHeight > 100:
                return
            assert not bar.IsVisible and viewer.ScrollableHeight == 0, "Short reply kept a stale scroll range"
            invoke(reply, "UsePlainText", [])
            invoke(reply, "Update", [long_text, True])
            state["stage"] = "fallback"
        except Exception:
            end("FAIL: " + traceback.format_exc())

    def end(result):
        File.WriteAllText(os.path.join(os.environ["REPLY_SCROLL_DIR"], "markdown-scroll.txt"), result)
        Rhino.RhinoApp.Idle -= tick
        form.Close()
        panel.Dispose()
        Rhino.RhinoApp.RunScript("_-Exit", False)
    Rhino.RhinoApp.Idle += tick


try:
    run()
except Exception:
    File.WriteAllText(os.path.join(os.environ["REPLY_SCROLL_DIR"], "markdown-scroll.txt"), "FAIL: " + traceback.format_exc())
    Rhino.RhinoApp.RunScript("_-Exit", False)
