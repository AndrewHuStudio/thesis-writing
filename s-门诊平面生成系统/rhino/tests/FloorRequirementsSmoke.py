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
    from floor_stream_assertions import verify_stream_card
    verify_stream_card(panel, form, stage, read_field, children, screenshot)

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
                top = rows(panel)
                turns = [r for r in top[state["row_count"]:] if r.GetType().Name == "CoordinatorTurn"]
                assert len(turns) == 1
                extraction = [entry for card in get(turns[0], "children") for entry in records(card)
                              if entry["action"] == "extract"]
                assert len(extraction) == 1 and extraction[0]["state"] == u"已完成"
                assert field("attachmentName") == "replacement.txt" and field("briefText").strip()
                assert json.loads(field("briefFindings").GetRawText())["findings"]
                end("PASS: attachment send, draft preservation, independent decision rows, process folding, entry bearings and solid pixels, 320/540px, hot reload and autosave")
                return
            draft = json.loads(field("floorDraft").GetRawText())
            assert draft["status"] == "draft" and len(draft["spaces"]) == 85
            assert field("floorPreview").Enabled and field("floorCard") is not None
            assert doc.Objects.Count == 0
            assert File.Exists(field("floorSavePath"))
            owner = field("briefAnalysis")
            top = rows(panel)
            turns = [r for r in top if r.GetType().Name == "CoordinatorTurn"]
            groups = [child for turn in turns for child in get(turn, "children")]
            assert field("floorCard") in top and owner in groups and get(owner, "resultSlot").Content is None
            assert not any(r.GetType().Name == "AgentProgressCard" for r in top)
            saved = [entry for card in groups for entry in records(card)]
            if state["stage"] == "replacement":
                assert owner != state["first"] and records(owner)[0]["action"] == "extract"
                assert get(state["first"], "resultSlot").Content is None
                state.update(stage="text", row_count=len(top),
                             task=call("ImportBriefAsync", [os.path.join(work, "replacement.txt"), ""]))
                return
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
                assert field("floorCard").ControlObject.IsVisible, "Process disclosure must not hide the current decision"
                toggle.IsChecked = True
                form.ControlObject.UpdateLayout()
                assert field("floorCard").ControlObject.IsVisible
                state.update(stage="cases", task=call("FloorAction", ["confirm_site", None]))
                return
            assert saved[1]["action"] == "confirm_site"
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
                restored_groups = [child for turn in rows(restored) if turn.GetType().Name == "CoordinatorTurn"
                                   for child in get(turn, "children")]
                assert cloned in restored_groups and [r for group in restored_groups for r in records(group)] == saved
                assert get(cloned, "resultSlot").Content is None
                assert get(restored, "floorCard") in rows(restored)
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
                assert get(group, "resultSlot").Content is None
                assert get(current, "floorCard") in rows
            finally:
                current.Dispose()
            File.WriteAllText(log_path, "PASS: older read, site and case records migrated to one agent process with independent floor messages")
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
