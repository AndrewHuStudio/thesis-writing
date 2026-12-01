# -*- coding: utf-8 -*-
"""Exercise the local Rhino host in a new empty document without dependency on screen focus."""

from System import Activator, Array, DateTime, Environment, Guid, Object
from System.IO import File
from System.Reflection import BindingFlags
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import generate_example, read_field
import Rhino


def trace(message):
    File.AppendAllText(Environment.GetEnvironmentVariable("OUTPATIENT_SMOKE_TRACE"), message + Environment.NewLine)


def member(panel, kind, name):
    flags = BindingFlags.Instance | BindingFlags.NonPublic
    found = getattr(panel.GetType(), kind)(name, flags)
    if found is None:
        raise Exception("Missing smoke target " + name)
    return found


def object_count(doc):
    return len(list(doc.Objects.GetObjectList(Rhino.DocObjects.ObjectType.AnyObject)))


def verify_chat_reply(panel, expected_plan):
    history = read_field(panel, "conversationHistory")
    if history.Count == 0 or not list(history)[-1]["assistant"].strip():
        raise Exception("Expected a completed conversational reply")
    if read_field(panel, "plan") != expected_plan:
        raise Exception("Chat changed the preview")
    chat = read_field(panel, "chat")
    rows = read_field(chat, "messages").Items
    replies = [row for row in rows if row.Control.GetType().Name == "MarkdownReply"]
    if len(replies) != history.Count:
        raise Exception("Expected one rendered answer per completed question")
    color = rows[0].Control.Items[0].Control.ControlObject.Background.Color
    if (color.R, color.G, color.B) != (231, 245, 235):
        raise Exception("Expected a pale green user bubble")
    if any(row.Control.GetType().Name == "ThinkingIndicator" for row in rows):
        raise Exception("A completed answer retained its thinking indicator")
    records = [row for row in rows if row.Control.GetType().Name == "AgentProgressCard"]
    if len(records) != (0 if expected_plan is None else 1):
        raise Exception("An ordinary question changed the number of retained tool records")
    trace("DeepSeek replied through the composer")


def verify_agent_progress(panel, state):
    card = read_field(panel, "latestProgress")
    if card is None:
        raise Exception("Missing agent progress card")
    if (DateTime.UtcNow - state["started"]).TotalSeconds > 90:
        raise Exception("Timed out rendering the agent timeline in Rhino")
    if "opened_progress" not in state:
        if not read_field(card, "details").Visible:
            raise Exception("The first stage should open the run tree")
        toggle = read_field(card, "toggle")
        native = toggle.ControlObject
        native.ApplyTemplate()
        caption = native.Template.FindName("caption", native)
        if caption is None or caption.Text != toggle.Text or str(caption.Foreground) != "#FF263B30":
            raise Exception("The run title must own a readable foreground independently of the Rhino theme")
        from System.Windows.Controls import Border
        outer = card.Content.ControlObject
        surface = native.Template.FindName("surface", native)
        if (isinstance(outer, Border) and outer.BorderThickness.Left > 0) or surface.BorderThickness.Left > 0:
            raise Exception("The run or its summary has a persistent frame")
        if (native.ActualWidth > 240 and surface.ActualWidth >= native.ActualWidth) or native.FocusVisualStyle is None:
            raise Exception("Expected an inline summary with a keyboard focus indicator")
        result = read_field(panel, "currentResultCard")
        output = read_field(card, "output")
        if result is None or output.Content != result or not output.Visible:
            raise Exception("Scheme selection is outside its generation run")
        if not toggle.Text or not toggle.ControlObject.Tag:
            raise Exception("Missing run summary or elapsed time")
        if read_field(card, "elapsed").IsRunning:
            raise Exception("The completed run timer is still ticking")
        state["opened_progress"] = True
    if not read_field(card, "ready"):
        return False
    browser = read_field(card, "browser")
    if "probe" not in state:
        # Exercise the same expand controls the designer uses in the transcript.
        state["probe"] = browser.ExecuteScriptAsync(u"""
            (() => {
                if (document.querySelectorAll('.stage .agent-mark .badge.success').length !== 4) return false;
                const reuse = document.querySelector('[data-stage="task"]');
                if (!reuse || reuse.querySelector('.agent-mark img') || !reuse.textContent.includes('沿用空间清单')) return false;
                for (const stage of ['gcn', 'generation', 'evaluation']) {
                    const img = document.querySelector('[data-stage="' + stage + '"] .agent-mark img');
                    if (!img || !img.complete || img.naturalWidth !== 512 || img.naturalHeight !== 512 ||
                        img.getAttribute('src') !== 'avatar-' + stage + '.png') return false;
                }
                const inputs = document.querySelector('#details-task dl[aria-label="本次生成输入"]');
                if (!inputs || !inputs.textContent.includes('366 m²') || !inputs.textContent.includes('8 间房')
                    || !inputs.textContent.includes('嘉兴市第一医院') || !document.querySelector('#details-task .edit-inputs')) return false;
                const button = document.querySelector('[data-stage="gcn"] button');
                if (!button) return false;
                if (button.getAttribute('aria-expanded') !== 'true') { button.click(); return false; }
                const details = document.querySelector('#details-gcn');
                return !!details.querySelector('[data-tool="access_gcn"] svg')
                    && details.innerText.includes('S215 ↔ S217') && details.innerText.includes('S026 ↔ S217');
            })()
        """)
        return False
    if not state["probe"].IsCompleted:
        return False
    value = state.pop("probe").GetAwaiter().GetResult()
    if value == "true":
        trace("PASS: four completed agent identities with expandable GCN calls and results")
        return True
    return False


def verify_scroll_and_reopen(panel, state):
    chat = read_field(panel, "chat")
    viewer = member(chat, "GetProperty", "NativeViewer").GetValue(chat)
    card = read_field(panel, "latestProgress")
    browser = read_field(card, "browser")
    if "wheel_offset" not in state:
        viewer.ScrollToBottom()
        viewer.UpdateLayout()
        state["wheel_offset"] = viewer.VerticalOffset
        state["wheel_stamp"] = DateTime.UtcNow
        state["wheel_probe"] = browser.ExecuteScriptAsync("""
            window.dispatchEvent(new WheelEvent('wheel', {deltaY:-110, cancelable:true}));
            document.querySelector('#details-gcn').innerText
        """)
        return False
    if "clip_probe" not in state:
        if (DateTime.UtcNow - state["wheel_stamp"]).TotalSeconds > 10:
            raise Exception("Wheel event: start {0}, end {1}, extent {2}".format(
                state["wheel_offset"], viewer.VerticalOffset, viewer.ScrollableHeight))
        if not state["wheel_probe"].IsCompleted or viewer.VerticalOffset >= state["wheel_offset"] - 2:
            return False
    from System.Windows import Point
    viewport = viewer.Template.FindName("PART_ScrollContentPresenter", viewer)
    if "clip_probe" not in state:
        # Scroll a measured portion of the embedded HWND above the transcript.
        top = browser.TranslatePoint(Point(0, 0), viewport).Y
        viewer.ScrollToVerticalOffset(viewer.VerticalOffset + top + 20)
        viewer.UpdateLayout()
        trace("Wheel moved the transcript. Clipping probe scroll={0}, view top={1}".format(
            viewer.VerticalOffset, browser.TranslatePoint(Point(0, 0), viewport).Y))
        state["clip_probe"] = True
        return False
    if "clip_checked" not in state:
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        kind = ctypes.windll.user32.GetWindowRgnBox(ctypes.c_void_p(browser.Handle.ToInt64()), ctypes.byref(rect))
        if browser.TranslatePoint(Point(0, 0), viewport).Y > -5 or kind < 2 or rect.top <= 0:
            raise Exception("Embedded browser still paints above the scroll viewport")
        state["clip_checked"] = True
        state["reading_offset"] = viewer.VerticalOffset
        member(chat, "GetMethod", "Say").Invoke(chat, Array[Object](["Scroll position probe", True]))
        trace("PASS: native WebView window clips its hidden top pixels")
        return False
    if "reopened" not in state and abs(viewer.VerticalOffset - state["reading_offset"]) > 2:
        raise Exception("Adding a message interrupted reading earlier messages")
    change = member(card, "GetMethod", "SetExpanded")
    if "reopened" not in state:
        baseline = state["wheel_probe"].GetAwaiter().GetResult()
        selected = read_field(panel, "selectedScheme").GetRawText()
        output = read_field(card, "output")
        change.Invoke(card, Array[Object]([False]))
        if output.Visible:
            raise Exception("Scheme selection stayed visible after collapsing its run")
        change.Invoke(card, Array[Object]([True]))
        if not output.Visible or read_field(panel, "selectedScheme").GetRawText() != selected:
            raise Exception("Reopening the run lost the selected scheme")
        if read_field(card, "browser") != browser:
            raise Exception("Disclosure replaced its browser on reopen")
        state["reopened"] = browser.ExecuteScriptAsync("document.querySelector('#details-gcn').innerText")
        state["baseline_text"] = baseline
        return False
    if not state["reopened"].IsCompleted:
        return False
    if state["reopened"].GetAwaiter().GetResult() != state["baseline_text"]:
        raise Exception("Stage disclosure state changed after reopening")
    member(chat, "GetMethod", "Bottom").Invoke(chat, None)
    trace("PASS: wheel inside progress scrolls the transcript and disclosure retains expanded stage")
    return True


def verify_columns(panel):
    from WelcomeSuggestionsSmoke import verify_columns as verify_welcome
    verify_welcome(panel)


def click_named(control, name):
    from System.Windows import RoutedEventArgs
    from System.Windows.Automation import AutomationProperties
    from System.Windows.Controls import Button
    from System.Windows.Media import VisualTreeHelper
    nodes = [control.ControlObject]
    while nodes:
        node = nodes.pop()
        if isinstance(node, Button) and AutomationProperties.GetName(node) == name:
            if not node.IsEnabled:
                raise Exception("Disabled action: " + name)
            node.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
            return
        nodes.extend(VisualTreeHelper.GetChild(node, i) for i in range(VisualTreeHelper.GetChildrenCount(node)))
    raise Exception("Missing action: " + name)


def verify_comparison(panel):
    controls = read_field(panel, "schemeActions")
    plan_field = member(panel, "GetField", "plan")
    first = plan_field.GetValue(panel)
    click_named(controls, u"\u9884\u89c8\u65b9\u6848 B")
    second = plan_field.GetValue(panel)
    if first == second or second is None:
        raise Exception("Selecting B did not change the Rhino preview")
    controls.ControlObject.UpdateLayout()
    click_named(controls, u"\u5019\u8bca\u5cf0\u503c")
    preview = read_field(panel, "preview")
    flow = member(preview, "GetProperty", "Playback").GetValue(preview)
    if flow is None or member(flow, "GetProperty", "Time").GetValue(flow) <= 0:
        raise Exception("Missing queue peak in the selected scenario")
    click_named(controls, u"\u64ad\u653e\u5ba2\u6d41")
    if not read_field(panel, "playbackClock").IsRunning:
        raise Exception("Playback did not start")
    click_named(controls, u"\u9884\u89c8\u65b9\u6848 A")
    if member(preview, "GetProperty", "Playback").GetValue(preview) is not None:
        raise Exception("Switching schemes retained the old playback overlay")
    trace("PASS: switching audited candidates, locating queue peak and clearing playback")


def verify_composer(panel):
    import clr
    clr.AddReference("WindowsBase")
    clr.AddReference("PresentationFramework")
    clr.AddReference("PresentationCore")
    from System.Windows import Point
    from Eto.Forms import KeyEventArgs, KeyEventType, Keys
    editor = read_field(panel, "composer")
    def press(keys):
        event = KeyEventArgs(keys, KeyEventType.KeyDown, None)
        member(editor, "GetMethod", "OnKeyDown").Invoke(editor, Array[Object]([event]))
        return event.Handled

    area = read_field(panel, "conversationArea")
    welcome = area.Content
    action = read_field(panel, "composerAction")
    box, button = editor.ControlObject, action.ControlObject
    box.ApplyTemplate()
    button.ApplyTemplate()
    hint = box.Template.FindName("Hint", box)
    disc = button.Template.FindName("Disc", button)
    arrow = button.Template.FindName("SendIcon", button)
    if not hint.IsVisible or hint.Text != u"\u53d1\u6d88\u606f..." or not arrow.IsVisible or action.Enabled:
        raise Exception("Expected the lowered placeholder and disabled send arrow")
    hint_origin = hint.TranslatePoint(Point(0, 0), box)
    if hint_origin.Y < 10 or hint.Foreground.Color.R < 145:
        raise Exception("Placeholder inset or gray color was lost")
    from System.Windows.Media import SolidColorBrush
    if str(disc.Fill.Color) != "#FFEDF0EE":
        raise Exception("Expected a pale gray empty button")
    editor.Text = "   "
    press(Keys.Enter)
    if action.Enabled or area.Content != welcome:
        raise Exception("Whitespace entered the conversation")
    editor.Text = u"\u9996\u5c42\n\u5165\u53e3"
    if area.Content != welcome:
        raise Exception("Editing a multiline draft dismissed the welcome screen")
    if press(Keys.Shift | Keys.Enter) or area.Content != welcome:
        raise Exception("Shift+Enter should leave the draft open for a newline")
    box.UpdateLayout()
    caret = box.GetRectFromCharacterIndex(0)
    target = disc.Fill.GetAnimationBaseValue(SolidColorBrush.ColorProperty)
    if not action.Enabled or hint.IsVisible or not arrow.IsVisible or str(target) != "#FFB8EACD":
        raise Exception("Typing should enable a mint send button")
    if str(box.Foreground.Color) != "#FF000000" or str(box.CaretBrush.Color) != "#FF000000":
        raise Exception("Expected black input text and caret")
    if abs(caret.Y - hint_origin.Y) > 2 or abs(caret.X - hint_origin.X) > 3:
        raise Exception("Text starts at {0} while the placeholder starts at {1}".format(caret, hint_origin))
    editor.Text = ""
    if area.Content != welcome:
        raise Exception("Clearing a draft dismissed the welcome screen")
    editor.Text = "x" * 2001
    press(Keys.Enter)
    if editor.Text != "x" * 2001 or area.Content != welcome:
        raise Exception("Rejecting an overlong draft dismissed the welcome screen")
    editor.Text = u"\u5bfc\u51fa\u62a5\u544a"
    if not press(Keys.Enter) or editor.Text:
        raise Exception("Enter did not submit the first valid message")
    from System.Windows import SystemParameters
    if SystemParameters.ClientAreaAnimation and not (area.Content == welcome and welcome.ControlObject.HasAnimatedProperties):
        raise Exception("The welcome screen should fade after the first send")
    trace("PASS: inset placeholder, aligned first line, disabled and enabled send arrow")


def verify_pick_glow_and_drop(panel):
    from System import Action, String, Uri
    from System.IO import Path
    from Eto.Forms import DataObject, DragEventArgs, DragEffects, Keys, MouseButtons
    from Eto.Drawing import PointF
    flags = BindingFlags.NonPublic | BindingFlags.Instance
    assembly = panel.GetType().Assembly
    def component(name, arg):
        constructor = assembly.GetType("OutpatientRhino." + name).GetConstructors(flags)[0]
        return constructor.Invoke(Array[Object]([arg]))

    glow = member(panel, "GetMethod", "BeginBoundaryPick").Invoke(panel, None)
    layer = read_field(glow, "layer")
    target = glow.AdornedElement
    try:
        target.UpdateLayout()
        if glow not in layer.GetAdorners(target) or glow.IsHitTestVisible or glow.Effect is None:
            raise Exception("Expected a non-interactive glow on the plug-in panel")
        if not 0.25 <= glow.Opacity <= 0.56 or glow.Effect.Opacity > 0.3:
            raise Exception("The pick indicator is too bright or too faint")
        if abs(target.ActualWidth - panel.Width) > 20:
            raise Exception("Glow does not match the plug-in width")
    finally:
        glow.Dispose()
    if glow in (layer.GetAdorners(target) or []):
        raise Exception("Panel glow remained after disposal")
    trace("PASS: glow matches plugin width, ignores input and is removed")
    accepted = []
    upload = component("BriefUpload", Action[String](accepted.append))
    button = read_field(upload, "choose")
    path = Path.Combine(Path.GetTempPath(), str(Guid.NewGuid()) + ".txt")
    File.WriteAllText(path, "test")
    try:
        for candidate, valid in [(path + ".png", False), (path, True)]:
            data = DataObject()
            data.Uris = Array[Uri]([Uri(candidate)])
            args = DragEventArgs(button, data, DragEffects.Copy, PointF(2, 2), getattr(Keys, "None"), getattr(MouseButtons, "None"))
            member(button, "GetMethod", "OnDragOver").Invoke(button, Array[Object]([args]))
            if (args.Effects == DragEffects.Copy) != valid:
                raise Exception("Wrong drop effect")
            member(button, "GetMethod", "OnDragDrop").Invoke(button, Array[Object]([args]))
        if accepted != [path]:
            raise Exception("Upload did not accept exactly the supported local file")
        trace("PASS: dropping TXT selects its path; unsupported drop is rejected")
    finally:
        File.Delete(path)
        upload.Dispose()


def capture_panel(panel, target):
    import clr
    clr.AddReference("PresentationCore")
    from System.Windows.Media import PixelFormats
    from System.Windows.Media.Imaging import BitmapFrame, PngBitmapEncoder, RenderTargetBitmap
    visual = panel.ControlObject
    visual.UpdateLayout()
    image = RenderTargetBitmap(panel.Width, panel.Height, 96.0, 96.0, PixelFormats.Pbgra32)
    image.Render(visual)
    encoder = PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(image))
    with File.OpenWrite(target) as output:
        encoder.Save(output)


def main():
    path = Environment.GetEnvironmentVariable("OUTPATIENT_RHP_TO_LOAD")
    result, plugin_id = Rhino.PlugIns.PlugIn.LoadPlugIn(path)
    if result != Rhino.PlugIns.LoadPlugInResult.Success:
        raise Exception("Plugin load failed: " + str(result))
    Rhino.UI.Panels.OpenPanel(Guid("1d710de3-fcb6-478b-9b95-69231350ee79"))
    doc = Rhino.RhinoDoc.ActiveDoc
    if doc is None or object_count(doc):
        raise Exception("Smoke test requires a new empty Rhino document")
    panel = Rhino.UI.Panels.GetPanel(Guid("1d710de3-fcb6-478b-9b95-69231350ee79"), doc)
    if panel is None:
        raise Exception("Docked panel was not created")
    member(panel, "GetField", "composer")
    trace("loaded chat panel in Rhino " + str(Rhino.RhinoApp.Version))
    trace("plug-in: " + panel.GetType().Assembly.Location)
    if panel.GetType().Assembly.Location.lower() != path.lower():
        raise Exception("Rhino loaded a different plug-in build")
    live_chat = Environment.GetEnvironmentVariable("OUTPATIENT_SMOKE_LIVE_CHAT") == "1"
    width = Environment.GetEnvironmentVariable("OUTPATIENT_SMOKE_WIDTH")
    form = None
    if width:
        from Eto.Drawing import Size
        from Eto.Forms import Form
        panel = Activator.CreateInstance(panel.GetType())
        form = Form()
        form.Title = "Outpatient - narrow layout test"
        form.ClientSize = Size(int(width), 710)
        form.Content = panel
        form.Show()
    state = {"task": None, "preview_idle": False, "started": DateTime.UtcNow}

    def on_idle(sender, args):
        try:
            if state["task"] is None:
                if width and panel.Width < 200:
                    if (DateTime.UtcNow - state["started"]).TotalSeconds > 15:
                        raise Exception("Rhino did not lay out the narrow test panel")
                    return
                if width:
                    if abs(panel.Width - int(width)) > 10:
                        raise Exception("The requested narrow test width was not applied")
                    verify_columns(panel)
                for name in ("status", "options", "settings", "editProgram"):
                    if read_field(panel, name).Visible:
                        raise Exception("Unexpected startup control: " + name)
                add = read_field(panel, "add")
                if not add.Enabled or [item.Text for item in add.ContextMenu.Items] != [
                    u"添加任务书", u"选择建筑边界", u"打开首层需求草稿"]:
                    raise Exception("Missing startup actions")
                for name in ("generatePlan", "attachBrief", "selectBoundary"):
                    button = read_field(panel, name)
                    if not button.Enabled or not button.Visible or not button.Text:
                        raise Exception("Missing welcome button: " + name)
                landing = Environment.GetEnvironmentVariable("OUTPATIENT_SMOKE_LANDING")
                if landing:
                    capture_panel(panel, landing)
                if width:
                    verify_composer(panel)
                    verify_pick_glow_and_drop(panel)
                if live_chat:
                    composer = read_field(panel, "composer")
                    composer.Text = u"\u4f60\u597d"
                    state["phase"] = "greeting"
                    state["task"] = member(panel, "GetMethod", "SendFromComposerAsync").Invoke(panel, None)
                    return
                state["task"] = generate_example(panel)
                return
            if not state["task"].IsCompleted:
                if state.get("phase") == "greeting":
                    chat = read_field(panel, "chat")
                    rows = read_field(chat, "messages").Items
                    last = rows[rows.Count - 1].Control
                    if last.GetType().Name == "MarkdownReply":
                        native = read_field(last, "fallback")
                        view = read_field(last, "view")
                        if native.IsVisible and native.Text and str(view.Visibility) != "Collapsed":
                            raise Exception("Native reply appeared before the Markdown handoff")
                return
            if state.get("phase") == "greeting":
                state["task"].GetAwaiter().GetResult()
                verify_chat_reply(panel, None)
                state["phase"] = "example"
                request = u"\u751f\u6210\u793a\u4f8b"
                state["task"] = member(panel, "GetMethod", "SubmitAsync").Invoke(panel, Array[Object]([request]))
                return
            if state.get("phase") == "example":
                state["task"].GetAwaiter().GetResult()
                state["plan"] = read_field(panel, "plan")
                if state["plan"] is None:
                    raise Exception("Expected a preview before chat")
                composer = read_field(panel, "composer")
                composer.Text = u"\u963f\u8428"
                state["phase"] = "after_preview"
                state["task"] = member(panel, "GetMethod", "SendFromComposerAsync").Invoke(panel, None)
                return
            if state.get("phase") == "after_preview":
                state["task"].GetAwaiter().GetResult()
                verify_chat_reply(panel, state["plan"])
                if read_field(panel, "conversationHistory").Count != 2:
                    raise Exception("Chat after generating did not complete: " + read_field(panel, "status").Text)
                state["phase"] = "done"
            if not state["preview_idle"]:
                state["preview_idle"] = True
                return
            if read_field(panel, "conversationArea").Content.GetType().Name != "ChatTimeline":
                raise Exception("The welcome screen did not yield to the conversation after sending")
            if not live_chat:
                if not state.get("progress_verified"):
                    state["progress_verified"] = verify_agent_progress(panel, state)
                    return
                if width and not state.get("scroll_verified"):
                    state["scroll_verified"] = verify_scroll_and_reopen(panel, state)
                    return
            Rhino.RhinoApp.Idle -= on_idle
            state["task"].GetAwaiter().GetResult()
            plan = read_field(panel, "plan")
            if plan is None:
                label = read_field(panel, "status")
                raise Exception("No Rhino preview: " + label.Text)
            for name in ("settings", "editProgram"):
                if not read_field(panel, name).Visible:
                    raise Exception("Missing action after boundary selection: " + name)
            if object_count(doc):
                raise Exception("Preview unexpectedly added Rhino document objects")
            if read_field(panel, "resultWrite") is None:
                raise Exception("Chat result card did not expose a write action")
            if width:
                verify_comparison(panel)
            if width:
                form.ControlObject.UpdateLayout()
                result_state = read_field(panel, "resultState")
                trace("result content width: {0}".format(result_state.Width))
                if result_state.Width < panel.Width * 0.65:
                    raise Exception("The narrow layout clipped the result card")
                chat = read_field(panel, "chat")
                viewer = member(chat, "GetProperty", "NativeViewer").GetValue(chat)
                if viewer is None:
                    raise Exception("The Rhino transcript did not expose a native scroll viewer")
                trace("chat scroll: {0}/{1}".format(viewer.VerticalOffset, viewer.ScrollableHeight))
                if viewer.ScrollableHeight - viewer.VerticalOffset > 3:
                    raise Exception("The transcript did not scroll to the latest result")
            screenshot = Environment.GetEnvironmentVariable("OUTPATIENT_SMOKE_PREVIEW")
            if screenshot:
                capture_panel(panel, screenshot)
                trace("captured rendered chat panel")
            if width:
                viewport = viewer.Template.FindName("PART_ScrollContentPresenter", viewer)
                if str(chat.Border) != "None" or viewer.VerticalOffset <= 0 or viewport.OpacityMask is None:
                    raise Exception("Expected a borderless transcript with a top fade after scrolling")
                viewer.ScrollToTop()
                viewer.UpdateLayout()
                if viewer.VerticalOffset != 0 or viewport.OpacityMask is not None:
                    raise Exception("The first message must be fully visible at the top")
                trace("PASS: borderless transcript fades on scroll and clears at the top")
                long_text = (u"\u95e8\u8bca\u7a7a\u95f4" + "VeryLongRoomIdentifier" * 5) * 4
                member(chat, "GetMethod", "Say").Invoke(chat, Array[Object]([long_text, True]))
                for test_width in (560, 320):
                    form.ClientSize = Size(test_width, 710)
                    form.ControlObject.UpdateLayout()
                    viewer.UpdateLayout()
                    if (str(viewer.ComputedHorizontalScrollBarVisibility) == "Visible" or
                            viewer.ScrollableWidth > 1 or result_state.Width > viewer.ViewportWidth):
                        raise Exception("Transcript overflows at {0}: viewport={1}, extent={2}, card={3}".format(
                            test_width, viewer.ViewportWidth, viewer.ExtentWidth, result_state.Width))
                bar = viewer.Template.FindName("PART_VerticalScrollBar", viewer)
                track = bar.Template.FindName("PART_Track", bar)
                thumb_surface = track.Thumb.Template.FindName("Handle", track.Thumb)
                if not bar.IsVisible or thumb_surface.ActualWidth != 4:
                    raise Exception("Expected a four-unit scroll thumb")
                trace("PASS: long messages and result card fit after widening and narrowing")
            if live_chat:
                trace("PASS: live chat before boundary selection and after preview")
            trace("generated preview, with no document side effects")
            member(panel, "GetMethod", "WritePlan").Invoke(panel, None)
            count = object_count(doc)
            if count < 10:
                raise Exception("Expected room outlines, corridor, doors and labels")
            trace("committed {0} editable Rhino objects".format(count))
            target = Environment.GetEnvironmentVariable("OUTPATIENT_SMOKE_3DM")
            if target:
                options = Rhino.FileIO.FileWriteOptions()
                options.SuppressDialogBoxes = True
                if not doc.Write3dmFile(target, options):
                    raise Exception("Example 3dm export failed")
                trace("saved example .3dm")
            if not Rhino.RhinoApp.RunScript("_Undo", False) or object_count(doc):
                raise Exception("One Undo did not restore the empty document")
            trace("PASS: one Undo restored the empty document")
            if form:
                form.Close()
        except Exception as error:
            Rhino.RhinoApp.Idle -= on_idle
            trace("FAIL: " + str(error))
            if form:
                form.Close()

    Rhino.RhinoApp.Idle += on_idle


try:
    main()
except Exception as error:
    trace("FAIL: " + str(error))
