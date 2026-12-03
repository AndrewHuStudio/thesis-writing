# -*- coding: utf-8 -*-
"""Run in Rhino with WELCOME_TEST_RHP and WELCOME_TEST_DIR. Uses a separate panel."""
import json
import os
import traceback

import clr
for lib in ("Eto", "WindowsBase", "PresentationCore", "PresentationFramework", "System.Text.Json"):
    clr.AddReference(lib)
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field, write_field
import Rhino
from Eto.Drawing import Point, Size
from Eto.Forms import Form
from System import Activator, Array, DateTime, Guid, Object
from System.IO import File
from System.Reflection import Assembly, BindingFlags
from System.Text.Json import JsonDocument, JsonDocumentOptions
from System.Threading import CancellationTokenSource
from System.Windows import Point as WpfPoint, RoutedEventArgs, SystemParameters
from System.Windows.Automation import AutomationProperties
from System.Windows.Controls import Border, Button
from System.Windows.Media import DrawingBrush, PixelFormats, VisualTreeHelper
from System.Windows.Media.Imaging import BitmapFrame, PngBitmapEncoder, RenderTargetBitmap

flags = BindingFlags.Instance | BindingFlags.NonPublic


def field(owner, name):
    return read_field(owner, name)


def call(owner, name, *args):
    return owner.GetType().GetMethod(name, flags).Invoke(owner, Array[Object](args))


def suggestions(*items):
    with JsonDocument.Parse(json.dumps(items, ensure_ascii=False), JsonDocumentOptions()) as document:
        return document.RootElement.Clone()


def click(button):
    native = button.ControlObject
    assert native.IsEnabled and native.IsVisible
    native.RaiseEvent(RoutedEventArgs(Button.ClickEvent))


def capture(panel, path):
    bitmap = RenderTargetBitmap(panel.Width, panel.Height, 96, 96, PixelFormats.Pbgra32)
    bitmap.Render(panel.ControlObject)
    encoder = PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(bitmap))
    with File.Create(path) as stream:
        encoder.Save(stream)


def verify_shortcuts_above_input(panel):
    surface = panel.ControlObject
    surface.UpdateLayout()
    editor = field(panel, "composer").ControlObject
    buttons = [field(panel, key).ControlObject for key in ("generatePlan", "attachBrief", "selectBoundary")]
    for button in buttons:
        bottom = button.TranslatePoint(WpfPoint(0, button.ActualHeight), editor).Y
        assert button.IsVisible and bottom <= 0, "a shortcut is below the editor"
    return buttons


def verify_boundary_preparation(panel, doc, draft):
    assert doc and not doc.Path and not doc.Objects.Count, "requires an empty disposable Rhino document"
    scale = Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Meters, doc.ModelUnitSystem)
    points = [(0, 0), (26, 0), (28, 10), (15, 18), (0, 16), (0, 0)]
    point_type = Rhino.Geometry.Point3d
    source = doc.Objects.AddPolyline(Array[point_type]([point_type(x * scale, y * scale, 0) for x, y in points]))
    try:
        assert doc.Objects.Select(source, True)
        assert panel.PickLiveBoundary(doc) == Rhino.Commands.Result.Success
        rows = field(field(panel, "chat"), "messages").Items
        assert rows[0].Control == field(panel, "pendingBoundaryCard")
        assert [r.Control.GetType().Name for r in rows].count("CoordinatorTurn") == 1
        # The full reply is covered by BoundaryDispatchSmoke. Stop it for the layout checks.
        field(panel, "running").Cancel()
        wait_for(lambda: field(panel, "running") is None)
        count_after_pick = rows.Count
        assert field(panel, "conversationHistory").Count == 0 and field(panel, "entranceEdge") is None
        area = field(panel, "conversationArea")
        assert field(area, "enteredConversation")
        wait_for(lambda: area.Content == field(panel, "chat"))
        assert area.Content == field(panel, "chat") and field(panel, "composer").Text == draft
        assert not any(field(panel, name).ControlObject.IsVisible
                       for name in ("generatePlan", "attachBrief", "selectBoundary"))

        from Rhino.Input.Custom import GetBaseClass
        from System import TimeSpan
        from System.Windows.Threading import DispatcherTimer
        doc.Objects.UnselectAll()
        timer = DispatcherTimer()
        timer.Interval = TimeSpan.FromMilliseconds(100)

        def cancel(sender, args):
            GetBaseClass.PostCustomMessage("cancel")

        timer.Tick += cancel
        timer.Start()
        try:
            assert panel.PickLiveBoundary(doc) == Rhino.Commands.Result.Cancel
        finally:
            timer.Stop()
            timer.Tick -= cancel
        assert rows.Count == count_after_pick and rows[0].Control == field(panel, "pendingBoundaryCard")
        assert field(panel, "composer").Text == draft and field(panel, "running") is None
    except Exception:
        doc.Objects.Delete(source, True)
        raise
    return source


def verify_columns(panel):
    surface = panel.ControlObject
    surface.UpdateLayout()
    area = field(panel, "conversationArea")
    editor = field(panel, "composer").ControlObject
    send = field(panel, "composerAction").ControlObject
    def point(control):
        return control.TranslatePoint(WpfPoint(), surface)
    assert area.Content.GetType().Name == "WelcomeEntrance" and not field(panel, "composerAction").Enabled
    add = field(panel, "add").ControlObject
    assert add.IsVisible and add.Opacity == 1, "the add button is hidden at rest"
    captions = [u"生成平面", u"上传任务书", u"选择建筑红线"]
    buttons = verify_shortcuts_above_input(panel)
    positions = [point(b) for b in buttons]
    for button, caption, pos in zip(buttons, captions, positions):
        name = AutomationProperties.GetName(button)
        assert name == caption and button.IsEnabled and button.Focusable, (name, caption, button.IsEnabled, button.Focusable)
        icon = button.Template.FindName("Icon", button)
        assert icon.IsVisible and icon.Data is not None and icon.ActualWidth > 0
        assert pos.X >= 0
        assert pos.X + button.ActualWidth <= surface.ActualWidth + 1
    assert point(area.ControlObject).Y + area.ControlObject.ActualHeight <= point(editor).Y
    bottom = point(send).Y + send.ActualHeight
    top = point(area.Content.ControlObject).Y
    assert abs((top + bottom - panel.Height) / 2) < 25, (top, bottom, panel.Height)
    if panel.Width >= 420:
        assert max(p.Y for p in positions) - min(p.Y for p in positions) < 1
        assert positions[0].X < positions[1].X < positions[2].X
        assert abs((positions[0].X + positions[-1].X + buttons[-1].ActualWidth - panel.Width) / 2) < 2
    elif panel.Width <= 280:
        assert positions[-1].Y > positions[0].Y


def verify_glow(panel):
    surface = panel.Content.ControlObject
    glow = surface.Background
    assert isinstance(glow, DrawingBrush), "the opening panel is missing its glow"
    accent = glow.Drawing.Children[1].Brush
    editor = field(panel, "composer").ControlObject

    def position(control):
        return control.TranslatePoint(WpfPoint(), surface)

    wash = accent.GradientStops[0].Color
    assert wash.R == wash.G == wash.B >= 245
    editor_origin = position(editor)
    # The clipped drawing contains the moving rooms and glyphs. The wash behind it is static.
    start = glow.Drawing.Children[glow.Drawing.Children.Count - 1]
    assert start.Children.Count > 0
    deadline = DateTime.UtcNow.AddMilliseconds(550)
    while DateTime.UtcNow < deadline:
        Rhino.RhinoApp.Wait()
    end = glow.Drawing.Children[glow.Drawing.Children.Count - 1]
    assert (not Object.ReferenceEquals(start, end)) == SystemParameters.ClientAreaAnimation
    end_origin = position(editor)
    assert abs(end_origin.X - editor_origin.X) < .5 and abs(end_origin.Y - editor_origin.Y) < .5, (
        "the glow displaced the welcome input", editor_origin.ToString(), end_origin.ToString())
    return glow


def wait_for(condition):
    deadline = DateTime.UtcNow.AddSeconds(3)
    while not condition() and DateTime.UtcNow < deadline:
        Rhino.RhinoApp.Wait()


def verify_attachment(panel, form, editor, draft, target):
    surface = panel.ControlObject
    add = field(panel, "add").ControlObject
    upload = field(panel, "briefUpload")
    attachment = field(upload, "attachment")
    name = field(attachment, "fileName")
    icon = field(attachment, "iconMark")
    close = field(attachment, "remove")
    action = field(panel, "composerAction")
    source = os.path.join(target, u"门诊首层设计任务书.txt")
    replacement = os.path.join(target, u"门诊平面设计任务书和需要核对的比较长的附件文件名称.txt")
    File.WriteAllText(source, "a" * 3174)
    File.WriteAllText(replacement, "replacement")

    def position(control):
        return control.TranslatePoint(WpfPoint(), surface)

    assert add.IsVisible and add.Opacity == 1 and editor.ControlObject.IsVisible
    editor.Text = ""
    assert not action.Enabled and not attachment.Visible and not upload.Visible
    call(upload, "SetFile", source)
    wait_for(lambda: upload.ControlObject.ActualHeight >= 110)
    surface.UpdateLayout()
    assert name.Text == os.path.basename(source) and icon.Text == "TXT"
    assert any(size in field(attachment, "change").ToolTip for size in ("3.1 KB", "3,1 KB"))
    assert upload.Content.Items.Count == 2 and attachment.Visible
    native_action = action.ControlObject
    assert action.Enabled and native_action.Tag == "Send" and 27 <= native_action.ActualWidth <= 33, (
        action.Enabled, native_action.Tag, native_action.ActualWidth)
    assert add.Opacity == 1 and add.IsVisible and close.IsVisible
    assert position(upload.ControlObject).Y + upload.ControlObject.ActualHeight <= position(editor.ControlObject).Y
    assert editor.ControlObject.ActualHeight >= 50
    assert position(add).Y >= position(editor.ControlObject).Y + editor.ControlObject.ActualHeight
    editor.Text = draft
    surface.UpdateLayout()
    capture(panel, os.path.join(target, "welcome-attachment.png"))
    assert upload.Visible and editor.Text == draft and field(panel, "running") is None
    call(upload, "SetFile", source + ".png")
    assert name.Text == os.path.basename(source) and field(upload, "error").Visible and action.Enabled
    call(upload, "SetFile", replacement)
    assert name.Text == os.path.basename(replacement) and not field(upload, "error").Visible

    clone = Activator.CreateInstance(panel.GetType())
    try:
        clone.RestoreLivePanel(panel, "")
        restored = field(clone, "briefUpload")
        card = field(restored, "attachment")
        assert restored.Visible and field(card, "fileName").Text == os.path.basename(replacement)
        assert field(clone, "composer").Text == draft
    finally:
        clone.Dispose()

    form.ClientSize = Size(270, 840)
    surface.UpdateLayout()
    assert close.IsVisible and position(close).X + close.ActualWidth <= surface.ActualWidth
    capture(panel, os.path.join(target, "welcome-attachment-270.png"))
    close.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
    wait_for(lambda: not upload.Visible)
    assert not upload.Visible and editor.Text == draft and add.IsVisible
    form.ClientSize = Size(482, 840)


def verify_composer_bottom(panel):
    surface = panel.ControlObject
    surface.UpdateLayout()
    action = field(panel, "composerAction").ControlObject
    frame = VisualTreeHelper.GetParent(action)
    while frame is not None:
        if isinstance(frame, Border) and frame.CornerRadius.BottomLeft >= 15 and frame.BorderThickness.Bottom > 0:
            break
        frame = VisualTreeHelper.GetParent(frame)
    assert frame is not None, "missing rounded composer frame"
    bottom = frame.TranslatePoint(WpfPoint(0, frame.ActualHeight), surface).Y
    gap = surface.ActualHeight - bottom
    assert abs(gap - 4) < .01, "expected 4 DIP below composer, measured %s DIP" % gap
    button_bottom = action.TranslatePoint(WpfPoint(0, action.ActualHeight), surface).Y
    assert button_bottom < bottom and action.IsVisible


def run(target):
    assembly = Assembly.LoadFile(os.environ["WELCOME_TEST_RHP"])
    panel = Activator.CreateInstance(assembly.GetType("OutpatientRhino.OutpatientPanel", True))
    form = Form()
    form.Location, form.ClientSize = Point(-3200, 0), Size(482, 840)
    form.Content = panel
    form.Show()
    source = None
    doc = Rhino.RhinoDoc.ActiveDoc
    try:
        for width in (482, 270):
            form.ClientSize = Size(width, 840)
            form.ControlObject.UpdateLayout()
            capture(panel, os.path.join(target, "welcome-%s.png" % width))
            verify_columns(panel)
            if width == 482:
                glow = verify_glow(panel)
                capture(panel, os.path.join(target, "welcome-animated.png"))
        form.ClientSize = Size(482, 840)
        editor, generate = field(panel, "composer"), field(panel, "generatePlan")
        chat, area = field(panel, "chat"), field(panel, "conversationArea")
        click(generate)
        prompt = u"请帮我生成门诊平面。"
        assert editor.Text == prompt and field(panel, "composerAction").Enabled
        assert not field(area, "enteredConversation") and not field(chat, "messages").Items.Count
        editor.Text = u"保留主入口"
        click(generate)
        draft = editor.Text
        click(generate)
        assert editor.Text == draft and draft.startswith(prompt) and draft.endswith(u"保留主入口")
        buttons = [generate, field(panel, "attachBrief"), field(panel, "selectBoundary")]
        verify_attachment(panel, form, editor, draft, target)
        assert all(b.ControlObject.IsVisible for b in buttons)
        # Exercise the normal picker dispatch without selecting geometry in the active document.
        marker = os.path.join(target, "picker-" + Guid.NewGuid().ToString("N") + ".txt")
        script = os.path.join(target, "cancel-pick.py")
        File.WriteAllText(script, "from System.IO import File\nFile.WriteAllText(%s, 'picked')\n" % repr(marker))
        panel.GetType().GetField("legacyPicker", flags).SetValue(panel, script)
        if os.environ.get("MEDIPLAN_CHECK_FILE_DIALOG") == "1":
            click(buttons[1])
            assert editor.Text == draft and not field(panel, "briefUpload").Visible
        click(buttons[2])
        assert File.Exists(marker) and editor.Text == draft
        assert field(panel, "running") is None and not field(area, "enteredConversation")
        editor.Text = draft
        add = field(panel, "add")
        click(add)
        menu = add.ContextMenu
        assert [item.Text for item in menu.Items] == [u"上传任务书", u"选择建筑红线"]
        native_menu = menu.ControlObject
        assert native_menu.IsOpen
        native_menu.IsOpen = False
        assert editor.Text == draft and not field(area, "enteredConversation")
        with CancellationTokenSource() as busy:
            write_field(panel, "running", busy)
            call(panel, "UpdateButtons")
            assert not any(b.Enabled for b in buttons)
            write_field(panel, "running", None)
        call(panel, "UpdateButtons")
        # The first user bubble starts the same transition as a submitted message.
        source = verify_boundary_preparation(panel, doc, draft)
        capture(panel, os.path.join(target, "welcome-boundary-482.png"))
        form.ClientSize = Size(270, 720)
        form.ControlObject.UpdateLayout()
        assert not any(b.ControlObject.IsVisible for b in buttons)
        capture(panel, os.path.join(target, "welcome-boundary-270.png"))
        form.ClientSize = Size(482, 840)
        assert area.Content == chat and editor.Text == draft
        assert panel.Content.ControlObject.Background != glow, "preparation kept the welcome glow"
        assert not glow.Drawing.Children[1].Brush.HasAnimatedProperties
        call(chat, "Say", draft, True)
        deadline = DateTime.UtcNow.AddSeconds(2)
        while area.Content != chat and DateTime.UtcNow < deadline:
            Rhino.RhinoApp.Wait()
        form.ControlObject.UpdateLayout()
        assert area.Content == chat and not any(b.ControlObject.IsVisible for b in buttons)
        reply = call(chat, "AddMarkdownReply")
        body = u"这几项条件可以在空间需求中继续核对。" * 16
        call(reply, "Update", body, True)
        prompts = suggestions(u"分析空间需求", {"text": u"我想更换任务书。", "action": "attach_brief"})
        call(panel, "QueueSuggestions", reply, prompts, field(panel, "suggestionRevision"))
        assert field(panel, "activeSuggestions") is None
        wait_for(lambda: field(panel, "activeSuggestions") is not None)
        group = field(panel, "activeSuggestions")
        assert group is not None and field(reply, "fullyPresented")
        rows = field(chat, "messages").Items
        assert rows[rows.Count - 1].Control == group
        form.ControlObject.UpdateLayout()
        capture(panel, os.path.join(target, "conversation-suggestions.png"))
        before = rows.Count
        click(group.Content.Items[0].Control)
        assert editor.Text.startswith(u"分析空间需求") and editor.Text.endswith(draft)
        assert rows.Count == before - 1 and field(panel, "activeSuggestions") is None and field(panel, "running") is None

        editor.Text = draft
        if os.environ.get("MEDIPLAN_CHECK_FILE_DIALOG") == "1":
            call(panel, "ShowSuggestions", suggestions(u"我要上传任务书", u"分析空间需求"))
            group = field(panel, "activeSuggestions")
            form.ControlObject.UpdateLayout()
            click(group.Content.Items[0].Control)
            assert editor.Text == draft and field(panel, "activeSuggestions") is None

        resolve = assembly.GetType("OutpatientRhino.PromptSuggestions").GetMethod(
            "ResolveAction", BindingFlags.Static | BindingFlags.NonPublic)
        assert resolve.Invoke(None, Array[Object]([u"我要选择边界", None])) == "pick_boundary"
        assert resolve.Invoke(None, Array[Object]([u"分析我上传的任务书", None])) is None
        assert resolve.Invoke(None, Array[Object]([u"我想换一份资料", "attach_brief"])) == "attach_brief"
        call(panel, "ShowSuggestions", suggestions(u"我要选择边界", u"分析空间需求"))
        form.ControlObject.UpdateLayout()
        click(field(panel, "activeSuggestions").Content.Items[0].Control)
        assert editor.Text == draft and field(panel, "activeSuggestions") is None
        editor.Text = draft
        assert panel.Content.ControlObject.Background != glow
        assert editor.ControlObject.TranslatePoint(WpfPoint(), panel.ControlObject).Y > panel.Height * .7
        verify_composer_bottom(panel)
        with CancellationTokenSource() as busy:
            write_field(panel, "running", busy)
            try:
                call(panel, "UpdateButtons")
                verify_composer_bottom(panel)
                capture(panel, os.path.join(target, "conversation-bottom.png"))
            finally:
                write_field(panel, "running", None)
                call(panel, "UpdateButtons")
        restored = Activator.CreateInstance(panel.GetType())
        try:
            restored.RestoreLivePanel(panel, "")
            assert field(restored, "conversationArea").Content == field(restored, "chat")
            assert field(restored, "composer").Text == draft
            restored_chat = field(restored, "chat")
            assert not any(row.Control.GetType().Name == "PromptSuggestions" for row in field(restored_chat, "messages").Items)
        finally:
            restored.Dispose()
    finally:
        form.Close()
        panel.Dispose()
        if source is not None:
            doc.Objects.Delete(source, True)


if __name__ == "__main__":
    target = os.environ["WELCOME_TEST_DIR"]
    try:
        run(target)
        result = "PASS: welcome exit after native pick, source preview, suggestions after render, dismissal, native action routing and draft preservation"
    except Exception:
        result = "FAIL: " + traceback.format_exc()
    File.WriteAllText(os.path.join(target, "result.txt"), result)
