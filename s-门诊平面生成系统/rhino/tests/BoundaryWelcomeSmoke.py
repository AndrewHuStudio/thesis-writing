# -*- coding: utf-8 -*-
"""Run in a dedicated Rhino /new session with BOUNDARY_TEST_RHP and BOUNDARY_TEST_DIR."""
import os
import traceback
import clr
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field, write_field
import Rhino
from System import Activator, Array, DateTime, EventArgs, Object, TimeSpan
from System.IO import File
from System.Reflection import Assembly, BindingFlags
for name in ("Eto", "WindowsBase", "PresentationCore", "PresentationFramework"):
    clr.AddReference(name)
from Eto.Drawing import Point, Size
from Eto.Forms import Form, KeyEventArgs, KeyEventType, Keys
from System.Windows import RoutedEventArgs
from System.Windows.Controls import Button as NativeButton

flags = BindingFlags.Instance | BindingFlags.NonPublic
target = os.environ["BOUNDARY_TEST_DIR"]


def field(obj, name):
    return read_field(obj, name)


def invoke(obj, name, *args):
    return obj.GetType().GetMethod(name, flags).Invoke(obj, Array[Object](args))


def click(button):
    button.ControlObject.RaiseEvent(RoutedEventArgs(NativeButton.ClickEvent))


def boundary_options(panel):
    from System.Windows.Automation import AutomationProperties
    from System.Windows.Media import VisualTreeHelper
    labels = (u"生成建筑平面", u"上传建筑设计任务书")
    found = {}
    nodes = [panel.ControlObject]
    while nodes:
        node = nodes.pop()
        if isinstance(node, NativeButton) and node.IsVisible:
            name = AutomationProperties.GetName(node)
            if name in labels:
                assert name not in found and node.IsEnabled and node.Focusable
                found[name] = node
        nodes.extend(VisualTreeHelper.GetChild(node, i) for i in range(VisualTreeHelper.GetChildrenCount(node)))
    return found


def verify_followups(panel):
    from System.Windows import Point as WpfPoint
    chat = field(panel, "chat")
    choices = boundary_options(panel)
    generate, upload = choices[u"生成建筑平面"], choices[u"上传建筑设计任务书"]
    last = list(field(chat, "messages").Items)[-1].Control.ControlObject
    assert chat.ControlObject.IsAncestorOf(generate) and chat.ControlObject.IsAncestorOf(upload), "actions outside the transcript"
    def origin(control):
        return control.TranslatePoint(WpfPoint(), chat.ControlObject)
    gap = origin(generate).Y - origin(last).Y - last.ActualHeight
    assert 0 <= gap <= 20, "gap after the last reply is %s" % gap
    assert origin(upload).Y >= origin(generate).Y + generate.ActualHeight
    assert abs(origin(upload).X - origin(generate).X) <= 1
    assert abs(origin(generate).X - origin(last).X) <= 1
    return choices


def run(doc):
    assembly = Assembly.LoadFile(os.environ["BOUNDARY_TEST_RHP"])
    panel_type = assembly.GetType("OutpatientRhino.OutpatientPanel", True)
    panel = Activator.CreateInstance(panel_type)
    area = field(panel, "conversationArea")
    chat = field(panel, "chat")
    form = Form()
    form.ClientSize, form.Location = Size(460, 720), Point(-3200, 0)
    form.Content = panel
    form.Show()
    try:
        editor = field(panel, "composer")
        editor.Text = u"未发送的设计要求"
        assert not boundary_options(panel)
        cancelled = os.path.join(target, "cancel_pick.py")
        File.WriteAllText(cancelled, "pass\n")
        panel_type.GetField("legacyPicker", flags).SetValue(panel, cancelled)
        click(field(panel, "selectBoundary"))
        invoke(field(panel, "select"), "OnClick", EventArgs.Empty)
        assert not field(area, "enteredConversation") and field(panel, "boundary") is None, "cancelled pick dismissed welcome"
        cancel_pick(panel, doc)
        source = os.path.join(target, "boundary-test-attachment.txt")
        File.WriteAllText(source, "UI fixture")
        upload = field(panel, "briefUpload")
        invoke(upload, "SetFile", source)
        assert upload.Visible and not field(area, "enteredConversation")
        invoke(upload, "Clear")
        assert editor.Text == u"未发送的设计要求" and not field(area, "enteredConversation")
        from Rhino.Geometry import Point3d, Polyline
        scale = Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Meters, doc.ModelUnitSystem)
        def select_ring(points):
            line = Polyline()
            for x, y in points + [points[0]]:
                line.Add(Point3d(x * scale, y * scale, 0))
            source = doc.Objects.AddPolyline(line)
            doc.Objects.UnselectAll()
            assert doc.Objects.Select(source, True)
            assert panel.PickLiveBoundary(doc) == Rhino.Commands.Result.Success
            doc.Objects.UnselectAll()
            return field(panel, "boundary")
        select_ring([(0, 0), (29, 0), (29, 16), (0, 16)])
        assert not field(area, "enteredConversation"), "accepted boundary dismissed welcome"
        boundary = select_ring([(2, 3), (26, 3), (26, 12), (12, 12), (12, 19), (2, 19)])
        area_m2 = boundary.GetType().GetProperty("Area").GetValue(boundary)
        assert abs(area_m2 - 286) < .00001 and not field(area, "enteredConversation")
        form.ControlObject.UpdateLayout()
        assert field(panel, "selectBoundary").ControlObject.IsVisible and editor.Text == u"未发送的设计要求"
        assert field(chat, "messages").Items.Count == 1, "reselect duplicated the boundary card"
        invoke(field(panel, "select"), "OnClick", EventArgs.Empty)
        cancel_pick(panel, doc)
        assert field(panel, "boundary") == boundary
        verify_diagram(panel)
        capture(panel, "welcome.png")
        verify_followups(panel)
        assert field(panel, "entranceEdge") is None
        form.ClientSize = Size(305, 620)
        form.ControlObject.UpdateLayout()
        verify_diagram(panel)
        choices = verify_followups(panel)
        capture(panel, "narrow.png")
        invoke(upload, "SetFile", os.path.join(target, "boundary-test-attachment.txt"))
        assert upload.Visible and not boundary_options(panel)
        invoke(upload, "Clear")
        assert editor.Text == u"未发送的设计要求" and len(boundary_options(panel)) == 2

        restored = Activator.CreateInstance(panel_type)
        # A previous plugin version could already have entered merely by picking.
        area.GetType().GetField("enteredConversation", flags).SetValue(area, True)
        restored.RestoreLivePanel(panel, "")
        area.GetType().GetField("enteredConversation", flags).SetValue(area, False)
        assert not field(field(restored, "conversationArea"), "enteredConversation")
        assert field(restored, "composer").Text == editor.Text and field(restored, "entranceEdge") is None
        # An incomplete draft takes the generation path without calling an external model.
        clr.AddReference("System.Text.Json")
        from System.Text.Json.Nodes import JsonObject
        write_field(restored, "program", JsonObject())
        restored_choices = field(restored, "boundaryActions")
        assert restored_choices.Visible
        click(restored_choices.Items[0].Control)
        assert field(field(restored, "conversationArea"), "enteredConversation")
        assert field(restored, "draftEdit").Enabled and field(restored, "draftGenerate") is None
        assert field(restored, "composer").Text == editor.Text
        field(restored, "composer").Text = u"导出报告"
        click(field(restored, "composerAction"))
        assert not field(restored, "composer").Text
        restored.Dispose()
        for rejected in ("  ", "x" * 2001):
            editor.Text = rejected
            invoke(editor, "OnKeyDown", KeyEventArgs(Keys.Enter, KeyEventType.KeyDown, None))
            assert editor.Text == rejected and not field(area, "enteredConversation")
        editor.Text = u"导出报告"
        invoke(editor, "OnKeyDown", KeyEventArgs(Keys.Enter, KeyEventType.KeyDown, None))
        assert field(area, "enteredConversation") and not editor.Text
        deadline = DateTime.UtcNow.AddSeconds(2)
        while DateTime.UtcNow < deadline and area.Content != chat:
            Rhino.RhinoApp.Wait()
        assert area.Content == chat and field(panel, "entranceEdge") is None
        form.ControlObject.UpdateLayout()
        verify_diagram(panel)
        invoke(chat, "RestoreMessage", u"核对边界尺寸。\n" * 18, False)
        form.ControlObject.UpdateLayout()
        choices = verify_followups(panel)
        viewer = chat.GetType().GetProperty("NativeViewer", flags).GetValue(chat)
        from System.Windows import Point as WpfPoint
        def panel_y(control):
            return control.TranslatePoint(WpfPoint(), panel.ControlObject).Y
        viewer.ScrollToBottom()
        form.ControlObject.UpdateLayout()
        before, editor_y = panel_y(choices[u"生成建筑平面"]), panel_y(editor.ControlObject)
        invoke(chat, "ScrollBy", -60.0)
        form.ControlObject.UpdateLayout()
        assert panel_y(choices[u"生成建筑平面"]) > before + 40 and panel_y(editor.ControlObject) == editor_y
        cancel_pick(panel, doc)
        assert area.Content == chat and field(panel, "boundary") == boundary
        sent = Activator.CreateInstance(panel_type)
        sent.RestoreLivePanel(panel, "")
        assert field(field(sent, "conversationArea"), "enteredConversation")
        sent.Dispose()
        source = boundary.GetType().GetProperty("Source").GetValue(boundary)
        assert doc.Objects.Delete(source, True)
        stale = Activator.CreateInstance(panel_type)
        stale.RestoreLivePanel(panel, "")
        assert field(field(stale, "conversationArea"), "enteredConversation") and field(stale, "boundary") is None
        assert not field(stale, "boundaryActions").Visible
        stale.Dispose()
    finally:
        form.Close()
        panel.Dispose()


def cancel_pick(panel, doc):
    from Rhino.Input.Custom import GetBaseClass
    from System.Windows.Threading import DispatcherTimer
    timer = DispatcherTimer()
    timer.Interval = TimeSpan.FromMilliseconds(100)
    def abort(sender, args):
        GetBaseClass.PostCustomMessage("cancel")
    timer.Tick += abort
    timer.Start()
    try:
        assert panel.PickLiveBoundary(doc) == Rhino.Commands.Result.Cancel
    finally:
        timer.Stop()
        timer.Tick -= abort


def verify_diagram(panel):
    from System.Windows.Automation import AutomationProperties
    from System.Windows.Controls import ComboBox, TextBlock
    from System.Windows.Media import DrawingGroup, GlyphRunDrawing, VisualTreeHelper
    nodes = [field(panel, "options").ControlObject]
    diagram = None
    while nodes:
        node = nodes.pop()
        assert not isinstance(node, ComboBox), "the boundary overview contains an entrance selector"
        if isinstance(node, TextBlock):
            assert u"入口" not in node.Text and u"清单" not in node.Text
        if node.GetType().Name == "BoundaryDiagram":
            diagram = node
            label = AutomationProperties.GetName(node)
            assert label == u"建筑外边界，面积 286 平方米，周长 80 米，6 条边"
            assert node.ActualWidth > 150 and node.IsVisible
            assert node.ActualWidth <= panel.Width
        nodes.extend(VisualTreeHelper.GetChild(node, i) for i in range(VisualTreeHelper.GetChildrenCount(node)))
    assert diagram is not None, "no visible boundary diagram"
    draws = [VisualTreeHelper.GetDrawing(diagram)]
    labels = []
    while draws:
        drawing = draws.pop()
        if isinstance(drawing, DrawingGroup):
            draws.extend(drawing.Children)
        elif isinstance(drawing, GlyphRunDrawing):
            labels.append("".join(drawing.GlyphRun.Characters))
    assert sorted(labels) == sorted(["24 m", "9 m", "14 m", "7 m", "10 m", "16 m"]), labels


def capture(panel, name):
    from System.Windows.Media import PixelFormats
    from System.Windows.Media.Imaging import BitmapFrame, PngBitmapEncoder, RenderTargetBitmap
    image = RenderTargetBitmap(panel.Width, panel.Height, 96, 96, PixelFormats.Pbgra32)
    image.Render(panel.ControlObject)
    encoder = PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(image))
    with File.Create(os.path.join(target, name)) as stream:
        encoder.Save(stream)


doc = Rhino.RhinoDoc.ActiveDoc
assert doc and not doc.Path and not doc.Objects.Count, "requires an empty disposable document"
try:
    run(doc)
    result = "PASS: stacked actions follow replies and scroll with them, narrow panel, generation, upload, draft preservation and restoration"
except Exception as error:
    result = "FAIL: " + traceback.format_exc()
    if hasattr(error, "clsException"):
        result += "\n" + error.clsException.GetBaseException().ToString()
File.WriteAllText(os.path.join(target, "result.txt"), result)
doc.Modified = False
Rhino.RhinoApp.RunScript("_-Exit", False)
