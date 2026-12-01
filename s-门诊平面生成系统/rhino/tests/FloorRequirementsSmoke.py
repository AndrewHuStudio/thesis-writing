# -*- coding: utf-8 -*-
"""Run in a disposable Rhino /new process with OUTPATIENT_FLOOR_SMOKE set to a temp directory."""
import json
import os
import traceback

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field
import Rhino
import clr
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
from System import Activator, Array, Object, String, TimeSpan
from System.IO import File
from System.Reflection import Assembly, BindingFlags
from System.Windows import Rect
from System.Windows.Controls import Button, Expander
from System.Windows.Media import Brushes, DrawingVisual, PixelFormats, VisualBrush, VisualTreeHelper
from System.Windows.Media.Imaging import BitmapFrame, PngBitmapEncoder, RenderTargetBitmap

work = os.environ["OUTPATIENT_FLOOR_SMOKE"]
doc = Rhino.RhinoDoc.ActiveDoc
if not doc or doc.Path or doc.Objects.Count:
    raise Exception("Expected a new, empty Rhino document")
log_path = os.path.join(work, "result.txt")

def children(node):
    yield node
    for i in range(VisualTreeHelper.GetChildrenCount(node)):
        for item in children(VisualTreeHelper.GetChild(node, i)):
            yield item


def verify_markers(panel, view):
    from Rhino.Geometry import BoundingBox, Point3d
    flags = BindingFlags.Instance | BindingFlags.NonPublic
    preview = panel.GetType().GetField("floorPreview", flags).GetValue(panel)
    ring = preview.GetType().GetField("outline", flags).GetValue(preview)
    method = preview.GetType().GetMethod("InwardNormal", BindingFlags.Static | BindingFlags.NonPublic)
    ccw = preview.GetType().GetField("counterClockwise", flags).GetValue(preview)
    backward = Array[Point3d](list(reversed(list(ring))))
    entries = preview.GetType().GetField("entries", flags).GetValue(preview)
    vp = view.ActiveViewport
    vp.ZoomBoundingBox(BoundingBox(ring))
    vp.Magnify(.82, False)
    view.Redraw()
    capture = view.CaptureToBitmap()
    try:
        capture.Save(os.path.join(work, "entrances.png"))
        for entry in entries:
            point = entry.Item2
            normal = method.Invoke(None, Array[Object]([ring, point, ccw]))
            reverse = method.Invoke(None, Array[Object]([backward, point, not ccw]))
            assert (normal - reverse).Length < .00001 and abs(normal.Length - 1) < .00001
            start = vp.WorldToClient(point)
            end = vp.WorldToClient(point + normal)
            dx, dy = end.X - start.X, end.Y - start.Y
            length = (dx * dx + dy * dy) ** .5
            x = int(round(start.X - 16 * dx / length))
            y = int(round(start.Y - 16 * dy / length))
            pixel = capture.GetPixel(x, y)
            assert pixel.G > pixel.R + 40 and pixel.B > pixel.R + 30, (entry.Item1, x, y, str(pixel))
    finally:
        capture.Dispose()


def verify_card(panel, form, stage):
    from Eto.Drawing import Size as EtoSize
    flags = BindingFlags.Instance | BindingFlags.NonPublic
    host = panel.GetType().GetField("floorCard", flags).GetValue(panel).ControlObject
    view = next(node for node in children(host) if node.GetType().Name == "FloorReviewView")
    for panel_width in (320, 540):
        form.ClientSize = EtoSize(panel_width, 880)
        form.ControlObject.UpdateLayout()
        width = int(view.ActualWidth + .5)
        height = int(view.ActualHeight + 1)
        assert panel_width - 85 < width <= panel_width and 130 < height < 650, (panel_width, width, height)
        bitmap = RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32)
        bitmap.Render(view)
        enc = PngBitmapEncoder()
        enc.Frames.Add(BitmapFrame.Create(bitmap))
        with File.Create(os.path.join(work, "%s-%d.png" % (stage, panel_width))) as out:
            enc.Save(out)
        if panel_width == 540:
            owner = panel.GetType().GetField("briefAnalysis", flags).GetValue(panel).ControlObject
            full_width, total = int(owner.ActualWidth + 1), int(owner.ActualHeight + 1)
            assert total > height + 50, (total, height)
            drawing = DrawingVisual()
            ctx = drawing.RenderOpen()
            ctx.DrawRectangle(Brushes.White, None, Rect(0, 0, full_width + 16, total + 16))
            ctx.DrawRectangle(VisualBrush(owner), None, Rect(8, 8, full_width, total))
            ctx.Close()
            output = RenderTargetBitmap(full_width + 16, total + 16, 96, 96, PixelFormats.Pbgra32)
            output.Render(drawing)
            preview = PngBitmapEncoder()
            preview.Frames.Add(BitmapFrame.Create(output))
            with File.Create(os.path.join(work, "analysis-%s.png" % stage)) as stream:
                preview.Save(stream)
    controls = list(children(view))
    buttons = [node.Content for node in controls if isinstance(node, Button) and node.ActualHeight > 0]
    if stage == "site":
        assert u"确认红线与进场点" in buttons and u"查看空间清单与流线" in buttons
        assert u"检索规范条文" not in buttons and u"重选门诊主入口" not in buttons
        groups = [n for n in controls if isinstance(n, Expander)]
        adjust = next(n for n in groups if n.Header.Text == u"调整场地或空间配置")
        assert not adjust.IsExpanded
        evidence = next(n for n in groups if n.Header.Text == u"查看数据依据")
        form.ClientSize = EtoSize(540, 590)
        form.ControlObject.UpdateLayout()
        evidence.IsExpanded = True
        adjust.IsExpanded = True
        from System.Windows.Threading import DispatcherPriority
        from System import Action
        view.Dispatcher.Invoke(Action(lambda: None), DispatcherPriority.ApplicationIdle)
        form.ControlObject.UpdateLayout()
        from System.Windows.Controls import ScrollViewer
        from System.Windows.Controls.Primitives import ScrollBar, Track
        from System.Windows import Point
        chat = panel.GetType().GetField("chat", flags).GetValue(panel).ControlObject
        viewer = next(n for n in children(chat) if isinstance(n, ScrollViewer))
        bar = viewer.Template.FindName("PART_VerticalScrollBar", viewer)
        assert viewer.ScrollableHeight > 0, (viewer.ExtentHeight, viewer.ViewportHeight)
        assert bar is not None and bar.IsVisible, "Overflow has no visible scrollbar"
        track = next(n for n in children(bar) if isinstance(n, Track))
        thumb = track.Thumb
        assert thumb.IsVisible and thumb.ActualWidth > 0 and thumb.ActualHeight >= 20
        corner = thumb.TranslatePoint(Point(0, 0), chat)
        assert 0 <= corner.X < chat.ActualWidth and 0 <= corner.Y < chat.ActualHeight
        viewer.ScrollToBottom()
        form.ControlObject.UpdateLayout()
        assert abs(viewer.VerticalOffset - viewer.ScrollableHeight) < 1
        last = next(n for n in children(view) if isinstance(n, Button) and n.Content == u"更正空间数量或面积")
        bottom = last.TranslatePoint(Point(0, last.ActualHeight), viewer).Y
        assert bottom <= viewer.ViewportHeight + 1, (bottom, viewer.ViewportHeight, viewer.ExtentHeight, view.ActualHeight, view.DesiredSize.Height)
        screenshot(panel.ControlObject, "scroll-bottom.png", viewport=True)
        viewer.ScrollToTop()
        form.ControlObject.UpdateLayout()
        from System.Windows.Controls.Primitives import DragDeltaEventArgs, Thumb
        drag = DragDeltaEventArgs(0, 64)
        drag.RoutedEvent = Thumb.DragDeltaEvent
        thumb.RaiseEvent(drag)
        form.ControlObject.UpdateLayout()
        assert viewer.VerticalOffset > 0 and bar.IsVisible, "Dragging the thumb must move expanded content"
        target = evidence.TranslatePoint(Point(0, 0), viewer).Y + viewer.VerticalOffset
        viewer.ScrollToVerticalOffset(target - 24)
        form.ControlObject.UpdateLayout()
        screenshot(panel.ControlObject, "expanded-details.png", viewport=True)
        screenshot(evidence, "evidence.png")
        expanded_height = viewer.ExtentHeight
        evidence.IsExpanded = False
        view.Dispatcher.Invoke(Action(lambda: None), DispatcherPriority.ApplicationIdle)
        form.ControlObject.UpdateLayout()
        assert viewer.ExtentHeight < expanded_height - 80, (expanded_height, viewer.ExtentHeight,
            view.ActualHeight, view.DesiredSize.Height, view.Child.DesiredSize.Height, evidence.ActualHeight, evidence.IsExpanded)
        viewer.ScrollToTop()
        form.ControlObject.UpdateLayout()
        view.UpdateLayout()
        assert any(isinstance(n, Button) and n.Content == u"重选门诊主入口" and n.ActualHeight > 0 for n in children(view))
    if stage == "cases":
        assert u"查找参考案例" in buttons and u"跳过案例" in buttons and u"检索规范条文" not in buttons
    if stage == "standards":
        assert u"检索规范条文" in buttons and u"确认红线与进场点" not in buttons


def screenshot(visual, name, viewport=False):
    visual.UpdateLayout()
    width, height = int(visual.ActualWidth + 1), int(visual.ActualHeight + 1)
    drawing = DrawingVisual()
    ctx = drawing.RenderOpen()
    ctx.DrawRectangle(Brushes.White, None, Rect(0, 0, width, height))
    from System.Windows.Media import BrushMappingMode
    brush = VisualBrush(visual)
    if viewport:
        brush.ViewboxUnits = BrushMappingMode.Absolute
        brush.Viewbox = Rect(0, 0, width, height)
    ctx.DrawRectangle(brush, None, Rect(0, 0, width, height))
    ctx.Close()
    bitmap = RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32)
    bitmap.Render(drawing)
    encoder = PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(bitmap))
    with File.Create(os.path.join(work, name)) as stream:
        encoder.Save(stream)


def use_attachment_composer(panel, path, send):
    flags = BindingFlags.Instance | BindingFlags.NonPublic
    def get(subject, key):
        return read_field(subject, key)
    def call(subject, key, args=()):
        return subject.GetType().GetMethod(key, flags).Invoke(subject, Array[Object](args))
    def field_path(upload, flags):
        return upload.GetType().GetProperty("SelectedPath", flags).GetValue(upload)
    editor, upload = get(panel, "composer"), get(panel, "briefUpload")
    draft = get(panel, "floorSavePath")
    editor.Text = u"请解读这份任务书。"
    assert not upload.Visible and editor.ControlObject.IsVisible
    other = os.path.join(work, "replacement.txt")
    File.WriteAllText(other, "temporary attachment")
    for item in (other, path):
        call(upload, "SetFile", [item])
        assert get(panel, "running") is None and get(panel, "floorSavePath") == draft
    action = get(panel, "composerAction")
    assert action.Enabled and action.ControlObject.Tag == "Send" and os.path.basename(path) == get(get(upload, "attachment"), "fileName").Text
    if not send:
        call(upload, "Clear")
        assert get(panel, "running") is None and get(panel, "briefAnalysis") is None
        assert not field_path(upload, flags) and editor.Text == u"请解读这份任务书。" and editor.ControlObject.IsVisible
        return
    clone = Activator.CreateInstance(panel.GetType())
    try:
        clone.RestoreLivePanel(panel, "")
        saved = get(clone, "briefUpload")
        assert saved.Visible and os.path.basename(path) == get(get(saved, "attachment"), "fileName").Text
        assert get(clone, "running") is None
    finally:
        clone.Dispose()
    screenshot(upload.Parent.Parent.ControlObject, "attachment-send.png")
    # The send arrow and Enter use the same command.
    task = call(panel, "SendFromComposerAsync")
    assert not field_path(upload, flags) and not editor.Text
    return task


def run():
    assembly = Assembly.LoadFile(os.environ["OUTPATIENT_FLOOR_RHP"])
    panel = Activator.CreateInstance(assembly.GetType("OutpatientRhino.OutpatientPanel", True))
    flags = BindingFlags.Instance | BindingFlags.NonPublic
    def field(name):
        return read_field(panel, name)
    def call(name, args):
        return panel.GetType().GetMethod(name, flags).Invoke(panel, Array[Object](args))

    from Eto.Drawing import Point, Size as EtoSize
    from Eto.Forms import Form
    from Rhino.Display import DefinedViewportProjection
    from System.Drawing import Rectangle
    capture_view = doc.Views.Add("Entrance preview", DefinedViewportProjection.Top, Rectangle(-3200, 0, 960, 580), True)
    doc.Views.ActiveView = capture_view
    form = Form()
    form.Title = "Floor review layout test"
    form.ClientSize, form.Location = EtoSize(580, 880), Point(-4000, 0)
    form.Content = panel
    form.Show()
    # The attachment menu enters the transcript before its file picker opens.
    field("conversationArea").GetType().GetMethod("Enter", flags).Invoke(field("conversationArea"), Array[Object]([False]))
    path = os.environ["OUTPATIENT_FLOOR_DOCX"]
    use_attachment_composer(panel, path, False)
    state = dict(task=use_attachment_composer(panel, path, True), stage="site")
    def get(obj, name):
        return read_field(obj, name)
    def rows(container):
        return [item.Control for item in get(get(container, "chat"), "messages").Items]
    def records(owner):
        return [json.loads(record.ToJsonString()) for record in get(owner, "records")]
    def end(message):
        File.WriteAllText(log_path, message)
        Rhino.RhinoApp.Idle -= finished
        capture_view.Close()
        doc.Modified = False
        form.Close()
        panel.Dispose()
        Rhino.RhinoApp.RunScript("_-Exit", False)
    def finished(sender, args):
        if not state["task"].IsCompleted or field("running") is not None:
            return
        try:
            state["task"].GetAwaiter().GetResult()
            if state["stage"] == "text":
                group = field("briefAnalysis")
                log = records(group)
                assert len(rows(panel)) == state["row_count"] + 1 and rows(panel)[-1] == group
                assert len(log) == 1 and log[0]["state"] == u"已完成"
                assert u"已在本机读取任务书文字" in "\n".join(log[0]["lines"])
                end("PASS: single-arrow attachment send, draft preservation, nested steps, expand/collapse, thumb drag, last action reachable, entry bearings and solid pixels, 320/540px, hot reload and autosave")
                return
            draft = json.loads(field("floorDraft").GetRawText())
            assert draft["status"] == "draft" and len(draft["spaces"]) == 85
            assert field("floorPreview").Enabled and field("floorCard") is not None
            assert doc.Objects.Count == 0
            assert File.Exists(field("floorSavePath"))
            owner = field("briefAnalysis")
            top = rows(panel)
            groups = [r for r in top if r.GetType().Name == "RequirementAnalysisCard"]
            assert field("floorCard") not in top and get(owner, "resultSlot").Content == field("floorCard")
            assert not any(r.GetType().Name == "AgentProgressCard" for r in top)
            saved = records(owner)
            if state["stage"] == "replacement":
                assert len(groups) == 2 and owner != state["first"] and len(saved) == 1
                assert get(state["first"], "resultSlot").Content is None
                state.update(stage="text", row_count=len(top),
                             task=call("ImportBriefAsync", [os.path.join(work, "replacement.txt"), ""]))
                return
            assert groups == [owner]
            assert saved[0]["action"] == "extract" and saved[0]["state"] == u"已完成"
            content = "\n".join(saved[0]["lines"])
            assert all(value in content for value in (u"85 项空间", u"全部 3 个进场点", u"2,758 m²", u"草稿已生成"))
            if state["stage"] in ("site", "cases", "standards"):
                verify_card(panel, form, state["stage"])
            if state["stage"] == "site":
                assert len(saved) == 1
                verify_markers(panel, capture_view)
                state["first"] = owner
                section = get(owner, "section")
                toggle = get(section, "toggle")
                toggle.IsChecked = False
                form.ControlObject.UpdateLayout()
                assert not field("floorCard").ControlObject.IsVisible
                toggle.IsChecked = True
                form.ControlObject.UpdateLayout()
                assert field("floorCard").ControlObject.IsVisible
                state.update(stage="cases", task=call("FloorAction", ["confirm_site", None]))
                return
            assert owner == state["first"] and saved[1]["action"] == "confirm_site"
            if state["stage"] == "cases":
                assert len(saved) == 2 and u"3 个进场点" in saved[1]["lines"][-1]
                state.update(stage="standards", task=call("FloorAction", ["select_cases", None]))
                return
            assert saved[2]["action"] == "select_cases" and u"跳过" in saved[2]["lines"][-1]
            if state["stage"] == "standards":
                assert len(saved) == 3
                state.update(stage="failed", task=call("FloorAction", ["confirm_standards", None]))
                return
            assert saved[3]["action"] == "confirm_standards" and saved[3]["state"] == u"运行失败"
            assert saved[3]["lines"] and not draft["approvals"].get("standards")
            if state["stage"] == "failed":
                state.update(stage="resume", task=call("ResumeFloorAsync", [field("floorSavePath"), doc]))
                return
            assert saved[4]["action"] == "resume" and saved[4]["state"] == u"已完成"
            restored = Activator.CreateInstance(panel.GetType())
            try:
                restored.RestoreLivePanel(panel, "")
                cloned = get(restored, "briefAnalysis")
                assert records(cloned) == saved and rows(restored).count(cloned) == 1
                assert get(cloned, "resultSlot").Content == get(restored, "floorCard")
            finally:
                restored.Dispose()
            state.update(stage="replacement", task=call("ImportBriefAsync", [path, ""]))
            return
        except Exception:
            end("FAIL: " + traceback.format_exc())
    Rhino.RhinoApp.Idle += finished


def verify_previous(old_file):
    flags = BindingFlags.Instance | BindingFlags.NonPublic
    def get(subject, key):
        return read_field(subject, key)
    def panel_from(path):
        return Activator.CreateInstance(Assembly.LoadFile(path).GetType("OutpatientRhino.OutpatientPanel", True))
    old = panel_from(old_file)
    def invoke(key, args):
        return old.GetType().GetMethod(key, flags).Invoke(old, Array[Object](args))
    state = {"task": invoke("ImportBriefAsync", [os.environ["OUTPATIENT_FLOOR_DOCX"]]), "actions": ["confirm_site", "select_cases"]}
    def migrate(sender, args):
        if not state["task"].IsCompleted:
            return
        try:
            state["task"].GetAwaiter().GetResult()
            if state["actions"]:
                state["task"] = invoke("FloorAction", [state["actions"].pop(0), None])
                return
            current = panel_from(os.environ["OUTPATIENT_FLOOR_RHP"])
            try:
                current.RestoreLivePanel(old, "")
                group = get(current, "briefAnalysis")
                rows = [r.Control for r in get(get(current, "chat"), "messages").Items]
                assert rows.count(group) == 1 and sum(r.GetType().Name == "RequirementAnalysisCard" for r in rows) == 1
                assert not any(r.GetType().Name == "AgentProgressCard" for r in rows)
                assert [json.loads(r.ToJsonString())["action"] for r in get(group, "records")] == ["extract", "confirm_site", "select_cases"]
                assert get(group, "resultSlot").Content == get(current, "floorCard")
            finally:
                current.Dispose()
            File.WriteAllText(log_path, "PASS: older ungrouped read, site, cases and current floor output migrated to one agent")
        except Exception:
            File.WriteAllText(log_path, "FAIL: " + traceback.format_exc())
        Rhino.RhinoApp.Idle -= migrate
        old.Dispose()
        Rhino.RhinoApp.RunScript("_-Exit", False)
    Rhino.RhinoApp.Idle += migrate


try:
    previous = os.environ.get("OUTPATIENT_FLOOR_PREVIOUS_RHP")
    if previous:
        verify_previous(previous)
    else:
        run()
except Exception:
    File.WriteAllText(log_path, "FAIL: " + traceback.format_exc())
    Rhino.RhinoApp.RunScript("_-Exit", False)
