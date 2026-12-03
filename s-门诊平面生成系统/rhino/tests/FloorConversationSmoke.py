# -*- coding: utf-8 -*-
"""Replay saved floor data and real UI controls in a disposable Rhino. No model calls."""
import json
import os
import sys
import traceback
import clr
import Rhino

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field, write_field

for library in ("Eto", "WindowsBase", "PresentationCore", "PresentationFramework", "System.Text.Json"):
    clr.AddReference(library)

from Eto.Drawing import Point, Size
from Eto.Forms import Form
from System import Action, Activator, Array, DateTime, Object
from System.IO import File, MemoryStream
from System.Reflection import Assembly, BindingFlags
from System.Text.Json import JsonDocument, JsonDocumentOptions
from System.Windows import Application as WpfApplication, Point as WpfPoint, Rect, RoutedEventArgs
from System.Windows.Controls import Border, Button, CheckBox, Expander, Image, TextBlock
from System.Windows.Media import BrushMappingMode, DrawingVisual, Brushes, PixelFormats, RectangleGeometry, VisualBrush, VisualTreeHelper
from System.Windows.Media.Imaging import BitmapFrame, BitmapImage, BitmapCacheOption, PngBitmapEncoder, RenderTargetBitmap
from System.Windows.Threading import DispatcherPriority

FLAGS = BindingFlags.Instance | BindingFlags.NonPublic
TARGET = os.environ["MEDIPLAN_STREAM_TEST_DIR"]
PLUGIN = os.environ["MEDIPLAN_STREAM_TEST_RHP"]


def call(owner, name, *args):
    return owner.GetType().GetMethod(name, FLAGS).Invoke(owner, Array[Object](args))


def element(data):
    with JsonDocument.Parse(json.dumps(data, ensure_ascii=False), JsonDocumentOptions()) as document:
        return document.RootElement.Clone()


def wait_until(predicate, message):
    deadline = DateTime.UtcNow.AddSeconds(25)
    while not predicate() and DateTime.UtcNow < deadline:
        Rhino.RhinoApp.Wait()
    assert predicate(), message


def task_result(task):
    wait_until(lambda: task.IsCompleted, "UI task did not finish")
    return task.GetAwaiter().GetResult()


def descendants(node):
    yield node
    for index in range(VisualTreeHelper.GetChildrenCount(node)):
        for child in descendants(VisualTreeHelper.GetChild(node, index)):
            yield child


def screenshot(visual, name, embedded=None, viewport=None):
    visual.UpdateLayout()
    from math import ceil
    width, height = int(ceil(visual.ActualWidth)), int(ceil(visual.ActualHeight))
    drawing = DrawingVisual()
    context = drawing.RenderOpen()
    context.DrawRectangle(Brushes.White, None, Rect(0, 0, width, height))
    bounds = Rect(0, 0, visual.ActualWidth, visual.ActualHeight)
    native = VisualBrush(visual)
    native.ViewboxUnits = BrushMappingMode.Absolute
    native.Viewbox = bounds
    context.DrawRectangle(native, None, bounds)
    # WebView2 is a separate HWND. Composite its actual surface at the WPF visual's coordinates.
    if embedded is not None:
        core = embedded.CoreWebView2
        with MemoryStream() as render:
            fmt = core.GetType().GetMethod("CapturePreviewAsync").GetParameters()[0].ParameterType.GetEnumValues().GetValue(0)
            task_result(core.CapturePreviewAsync(fmt, render))
            render.Position = 0
            frame = BitmapImage()
            frame.BeginInit()
            frame.CacheOption = BitmapCacheOption.OnLoad
            frame.StreamSource = render
            frame.EndInit()
            left = embedded.TranslatePoint(WpfPoint(), visual)
            clip = viewport.TranslatePoint(WpfPoint(), visual)
            context.PushClip(RectangleGeometry(Rect(clip.X, clip.Y, viewport.ActualWidth, viewport.ActualHeight)))
            context.DrawImage(frame, Rect(left.X, left.Y, embedded.ActualWidth, embedded.ActualHeight))
            context.Pop()
    context.Close()
    bitmap = RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32)
    bitmap.Render(drawing)
    encoder = PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(bitmap))
    with File.Create(os.path.join(TARGET, name + ".png")) as stream:
        encoder.Save(stream)


def run():
    assembly = Assembly.LoadFile(PLUGIN)
    panel_type = assembly.GetType("OutpatientRhino.OutpatientPanel", True)
    panel = Activator.CreateInstance(panel_type)
    form = Form()
    form.Title = "MediPlan conversation stream verification"
    form.ClientSize, form.Location = Size(540, 900), Point(-3000, 0)
    form.Content = panel
    form.Show()
    document = Rhino.RhinoDoc.ActiveDoc
    write_field(panel, "floorDocument", document.RuntimeSerialNumber)
    with open(os.environ["MEDIPLAN_STREAM_FIXTURE"], "rb") as stream:
        draft = json.loads(stream.read().decode("utf-8-sig"))
    draft["approvals"] = {}
    # Explicit UI fixture: these findings exercise layout, not real model inference or verification.
    draft["agent_analysis"] = dict(model=u"界面测试替身，未调用模型", findings=[
        dict(title=u"医护与患者分别进入处置室", reading=u"医护工作室与治疗处置室至少一组共墙，医护与患者分别进入。",
             quote=u"至少一组共墙，并在共墙上设置医护工作门。处置室另设患者入口。", source=u"表13第2行（界面回放）"),
        dict(title=u"普通患者采血后返回原诊室复诊", reading=u"核对采血后返回原诊室的使用流线。",
             quote=u"采血后返回原诊室复诊。", source=u"界面回放样例", paths=[dict(name=u"采血后复诊", steps=[
                 dict(activity=u"南侧入院"), dict(activity=u"报到"), dict(activity=u"候诊"), dict(activity=u"诊察"), dict(activity=u"采血")])])])

    def rows(owner):
        return [item.Control for item in read_field(read_field(owner, "chat"), "messages").Items]

    def floors(owner):
        return [row for row in rows(owner) if row.GetType().Name == "FloorStreamMessage"]

    def present(value):
        call(panel, "PresentFloor", document, element(value), False)
        form.ControlObject.UpdateLayout()

    def property_of(owner, name):
        return owner.GetType().GetProperty(name, FLAGS).GetValue(owner)

    def buttons(row):
        return [node for node in descendants(row.ControlObject) if isinstance(node, Button) and node.IsVisible]

    def routes(turn):
        records = (json.loads(item.ToJsonString()) for item in read_field(turn, "entries"))
        return [(r["from"], r["to"]) for r in records if r["kind"] == "handoff"]

    def gray(brush):
        color = brush.Color
        assert color.R == color.G == color.B, str(color)
        return color.R

    def choose(label):
        row = floors(panel)[-1]
        button = next(b for b in buttons(row) if b.Content == label)
        assert button.IsEnabled, label
        button.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
        wait_until(lambda: read_field(panel, "running") is None, "operation still running")
        assert floors(panel)[-1] != row, (label, read_field(panel, "status").Text)
        form.ControlObject.UpdateLayout()

    def get_draft():
        return json.loads(read_field(panel, "floorDraft").GetRawText())

    def latest_turn():
        return [row for row in rows(panel) if row.GetType().Name == "CoordinatorTurn"][-1]

    def browser_of(turn):
        crew = read_field(turn, "crew")
        wait_until(lambda: read_field(crew, "ready") or read_field(crew, "failed"), "WebView not ready")
        assert not read_field(crew, "failed"), read_field(crew, "failureDetail")
        return read_field(crew, "view")

    def js(browser, code):
        return json.loads(task_result(browser.ExecuteScriptAsync(code)))

    def capture(browser, name):
        with MemoryStream() as render:
            core = browser.CoreWebView2
            fmt = core.GetType().GetMethod("CapturePreviewAsync").GetParameters()[0].ParameterType.GetEnumValues().GetValue(0)
            task_result(core.CapturePreviewAsync(fmt, render))
            File.WriteAllBytes(os.path.join(TARGET, name + ".png"), render.ToArray())

    def script(code):
        return js(browser, code)

    def settle_layout():
        target = DateTime.UtcNow.AddMilliseconds(280)
        wait_until(lambda: DateTime.UtcNow >= target, "layout timer")
        form.ControlObject.UpdateLayout()

    def expanded():
        return script("document.querySelector('.crew-toggle')?.getAttribute('aria-expanded')") == "true"

    def click_toggle():
        script("document.querySelector('.crew-toggle').click()")
        settle_layout()

    def assert_status(browser, name, status):
        selector = ".ui-acrc__node[data-status=" + status + "]"
        code = "Array.from(document.querySelectorAll(%s)).some(n => n.querySelector('.ui-acrc__name').textContent === %s)" % (
            json.dumps(selector), json.dumps(name))
        wait_until(lambda: js(browser, code), name + " " + status)

    try:
        settle_layout()
        visible = [n for n in descendants(panel.ControlObject) if getattr(n, "IsVisible", False)]
        mark = next(n for n in visible if isinstance(n, Image) and n.Tag == "mediplan")
        assert mark.Source.Drawing.IsFrozen and 42 <= mark.ActualWidth <= 46 and 42 <= mark.ActualHeight <= 46
        assert any(isinstance(n, TextBlock) and n.Text == "MediPlan" for n in visible)
        assert not any(isinstance(n, Image) and isinstance(n.Source, BitmapImage) for n in visible)
        screenshot(panel.ControlObject, "home")
        write_field(panel, "floorSavePath", os.path.join(TARGET, "fixture-draft.json"))
        File.WriteAllText(read_field(panel, "floorSavePath"), element(draft).GetRawText())
        present(draft)
        first = floors(panel)
        assert [property_of(row, "Kind") for row in first] == ["prompt"]
        old_confirm = next(b for b in buttons(first[0]) if b.Content == u"确认红线与进场点")
        view = first[0].Content.ControlObject
        assert gray(old_confirm.Background) <= 65 and gray(old_confirm.Foreground) == 255
        assert gray(view.BorderBrush) >= 180 and gray(view.Background) == 255
        assert all(gray(n.Foreground) <= 120 for n in descendants(view) if isinstance(n, TextBlock) and n.IsVisible and n.Text.startswith(u"核对"))
        for width in (320, 540):
            form.ClientSize = Size(width, 900)
            settle_layout()
            assert first[0].ControlObject.ActualWidth < width and first[0].Height < 380
            visible = [n.Text for n in descendants(panel.ControlObject) if isinstance(n, TextBlock) and n.IsVisible]
            assert not any(any(word in t for t in visible) for word in
                           (u"净面积 m²", u"首层建面", u"逐条核对", u"采血后复诊", u"医护与患者分别进入处置室")), visible
        present(draft)
        assert floors(panel) == first
        choose(u"确认红线与进场点")
        assert get_draft()["approvals"]["site"] and len(floors(panel)) == 2
        assert property_of(first[0], "Receipt") == u"已确认用地红线与进场点" and first[0].ControlObject.ActualHeight < 55
        old_confirm.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
        assert read_field(panel, "running") is None and len(floors(panel)) == 2
        assert not json.loads(property_of(first[0], "Draft").GetRawText())["approvals"]
        waiting = latest_turn()
        assert_status(browser_of(waiting), u"Rhino 面板", "waiting")
        call(read_field(panel, "chat"), "Bottom")
        settle_layout()
        waiting_browser = browser_of(waiting)
        capture(browser_of(waiting), "waiting-crew")
        options = [n for n in descendants(floors(panel)[-1].ControlObject) if isinstance(n, CheckBox) and n.IsVisible]
        assert options and not next(b for b in buttons(floors(panel)[-1]) if b.Content == u"采用所选做法").IsEnabled
        options[0].IsChecked = True
        settle_layout()
        current = floors(panel)[-1]
        assert gray(next(b for b in buttons(current) if b.Content == u"采用所选做法").Background) <= 65
        checked_box = options[0].Template.FindName("box", options[0])
        assert gray(checked_box.Background) <= 65
        screenshot(panel.ControlObject, "waiting-confirmation", waiting_browser, property_of(read_field(panel, "chat"), "NativeViewer"))
        choose(u"采用所选做法")
        assert get_draft()["cases"]["selected"] == [draft["cases"]["options"][0]["id"]]
        assert not get_draft()["approvals"].get("standards")
        choose(u"已核对原页与适用条件")
        assert get_draft()["approvals"]["standards"]
        assert len(floors(panel)) == 4 and sum(property_of(row, "Active") for row in floors(panel)) == 1
        # Inspect materials with the historical row's saved JSON after later choices changed.
        def inspect_dialog(method, title, inspect, *args):
            errors = []
            def read():
                window = None
                try:
                    window = next(w for w in WpfApplication.Current.Windows if w.Title == title)
                    window.UpdateLayout()
                    inspect(window)
                except Exception:
                    errors.append(traceback.format_exc())
                finally:
                    if window is not None:
                        window.Close()
            form.ControlObject.Dispatcher.InvokeAsync(Action(read), DispatcherPriority.ApplicationIdle)
            call(panel, method, *args)
            assert not errors, "\n".join(errors)

        def check_snapshot(window):
            evidence = next(n for n in descendants(window) if isinstance(n, Expander)
                            and n.Header.Text == u"当时的案例与选择")
            evidence.IsExpanded = True
            window.UpdateLayout()
            words = [n.Text for n in descendants(window) if isinstance(n, TextBlock)]
            assert u"净面积 m²" in words and u"待选择参考案例" in words and u"医护与患者分别进入处置室" in words
            assert not any(t.startswith(u"已采用 ") for t in words)
        inspect_dialog("ShowFloorSnapshot", u"需求草稿快照", check_snapshot, property_of(first[0], "Draft"))
        def check_evidence(window):
            words = [n.Text for n in descendants(window) if isinstance(n, TextBlock)]
            assert u"入口定位" in words and u"清单来源" in words
        inspect_dialog("ShowFloorEvidence", u"首层需求数据依据", check_evidence, property_of(first[0], "Draft"))
        # The actual release first validates the floor with requirements, then starts topology.
        # Stop it through the composer while the second backend request is alive.
        release = next(b for b in buttons(floors(panel)[-1]) if b.Content == u"确认配置并交接")
        read_field(panel, "useAdvice").Checked = False
        release.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
        release_turn = latest_turn()
        def topology_running():
            payload = read_field(read_field(release_turn, "crew"), "payload")
            return payload and any(n["id"] == "topology" and n["status"] == "active" for n in json.loads(payload)["root"]["children"])
        wait_until(topology_running, "real release did not dispatch topology: " + read_field(panel, "status").Text)
        read_field(panel, "composerAction").ControlObject.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
        wait_until(lambda: read_field(panel, "running") is None, "stopped backend still active")
        stopped_browser = browser_of(release_turn)
        assert_status(stopped_browser, u"需求分析智能体", "done")
        assert_status(stopped_browser, u"空间拓扑设计智能体", "stopped")
        assert_status(stopped_browser, u"Rhino 面板", "stopped")
        assert ("topology", "rhino") not in routes(release_turn), "cancel invented a return"
        assert get_draft()["approvals"]["release"]
        settle_layout()
        capture(stopped_browser, "user-stopped")
        # Replay coordinator protocol events for a controlled observation of long-running and returned states.
        turn_type = assembly.GetType("OutpatientRhino.CoordinatorTurn", True)
        chat = read_field(panel, "chat")
        turn = Activator.CreateInstance(turn_type, FLAGS, None, Array[Object]([Action(lambda: call(chat, "HoldReadingPosition")), None]), None)
        call(chat, "RestoreMessage", u"请解读任务书，并整理空间拓扑。", True)
        bubble = rows(panel)[-1].Items[0].Control.ControlObject
        assert 225 <= gray(bubble.Background) < 250
        call(chat, "Add", turn)
        event = dict(stage="coordinator", event="call", action="extract", name=u"解读任务书", delegated=True,
                     handoff=dict(id="fixture-1", **{"from": "mediplan", "to": "requirements"}))
        call(turn, "Observe", element(event))
        form.ClientSize = Size(320, 760)
        call(chat, "Bottom")
        browser = browser_of(turn)
        assert_status(browser, u"需求分析智能体", "dispatched")
        call(turn, "Observe", element(dict(stage="task", status="received", task_ref="fixture-1", task_input_version="brief-v1")))
        assert_status(browser, u"需求分析智能体", "received")
        call(turn, "Observe", element(dict(stage="task", status="running", tools=["read_brief"], task_ref="fixture-1")))
        assert_status(browser, u"需求分析智能体", "active")
        assert not expanded()
        duration = DateTime.UtcNow.AddSeconds(5)
        wait_until(lambda: DateTime.UtcNow > duration, "visibility timer")
        assert script("document.querySelectorAll('.ui-acrc__node').length") == 2
        assert script("document.querySelectorAll('.ui-acrc__link').length") == 1
        assert not script("document.querySelector('.ui-acrc__ctx') !== null")
        for width in (540, 320):
            form.ClientSize = Size(width, 760)
            settle_layout()
            assert script("document.documentElement.scrollWidth <= window.innerWidth + 1"), "crew overflow"
        script("document.querySelector('.ui-acrc__node').click()")
        wait_until(lambda: script("!!document.querySelector('.ui-acrc__panel:popover-open')"), "node details did not open")
        script("document.querySelector('.ui-acrc__panel').dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true}))")
        wait_until(lambda: not script("!!document.querySelector('.ui-acrc__panel:popover-open')"), "Escape did not close details")
        capture(browser, "running")
        call(turn, "Observe", element(event))
        assert len(read_field(turn, "children")) == 1
        viewer = property_of(chat, "NativeViewer")
        viewer.ScrollToVerticalOffset(max(10, viewer.ScrollableHeight - 120))
        settle_layout()
        offset = viewer.VerticalOffset
        assert viewer.ScrollableHeight > offset + 10
        composer = read_field(panel, "composer").ControlObject
        def composer_pos():
            return (composer.PointToScreen(WpfPoint()).Y, composer.ActualHeight, composer.ActualWidth)
        location = composer_pos()
        click_toggle()
        assert expanded() and abs(viewer.VerticalOffset - offset) < 2 and composer_pos() == location
        receipt = element(dict(id="fixture-1", **{"from": "requirements", "to": "mediplan"}))
        for count in range(2):
            call(turn, "EndCall", u"已完成", u"任务书已解读", element({}), receipt)
        dispatch = call(turn, "BeginDesign", "topology", u"设计空间拓扑")
        assert_status(browser, u"需求分析智能体", "done")
        assert_status(browser, u"空间拓扑设计智能体", "dispatched")
        call(turn, "AdvanceDesign", "topology", dispatch, "received", "topology-v1")
        assert_status(browser, u"空间拓扑设计智能体", "received")
        call(turn, "AdvanceDesign", "topology", dispatch, "running", "topology-v1")
        assert_status(browser, u"空间拓扑设计智能体", "active")
        settle_layout()
        assert expanded() and abs(viewer.VerticalOffset - offset) < 2 and composer_pos() == location
        assert routes(turn) == [("mediplan", "requirements"), ("requirements", "mediplan"), ("mediplan", "topology")]
        assert script("document.querySelectorAll('.ui-acrc__link').length") == 2
        assert script("Array.from(document.querySelectorAll('.ui-acrc__avatar svg'), s => s.dataset.agent)") == [
            "mediplan", "requirements", "topology"]
        assert len([r for r in rows(panel) if r == turn]) == 1
        # Inspect the expanded host and WebView, including nodes that might have been hidden by CSS.
        log = read_field(turn, "section")
        call(read_field(log, "toggle"), "OnClick")
        for width in (540, 320):
            form.ClientSize = Size(width, 760)
            settle_layout()
            call(chat, "Bottom")
            settle_layout()
            assert expanded()
            assert script("!document.querySelector('ol,#crew-history,.ui-acrc__last,.ui-acrc__foot,.ui-acrc__bar')")
            assert script("""(() => {
                const root = document.querySelector('.crew-pulse').cloneNode(true);
                root.querySelectorAll('style,button,.ui-acrc__sr,.ui-acrc__node').forEach(n => n.remove());
                return root.textContent.trim() === '';
            })()"""), "unexpected copy outside the nodes"
            assert script("document.documentElement.scrollWidth <= window.innerWidth + 1")
            assert not any(u"→" in n.Text for n in descendants(turn.ControlObject) if isinstance(n, TextBlock))
        call(read_field(log, "toggle"), "OnClick")
        form.ClientSize = Size(320, 760)
        settle_layout()
        click_toggle()
        call(turn, "EndDesign", "topology", dispatch, u"未完成", element(dict(input_version="topology-v1")))
        call(turn, "Finish", u"未完成")
        assert_status(browser, u"空间拓扑设计智能体", "failed")
        assert_status(browser, u"需求分析智能体", "done")
        assert_status(browser, u"主智能体", "partial")
        assert not expanded()
        click_toggle()
        from System import Action as SystemAction
        turn.GetType().GetProperty("ResizeCrew", FLAGS).SetValue(turn, SystemAction[SystemAction](lambda action: call(chat, "ResizeTranscriptRow", action)))
        for i in range(45):
            call(chat, "Explain", u"阅读位置验证 %d" % i)
        call(chat, "Bottom")
        settle_layout()
        call(chat, "ScrollBy", -75.0)
        settle_layout()
        marker = rows(panel)[-10].ControlObject
        y = marker.PointToScreen(WpfPoint()).Y
        assert abs(viewer.VerticalOffset - viewer.ScrollableHeight) > 40, (viewer.VerticalOffset, viewer.ScrollableHeight)
        crew_end = browser.PointToScreen(WpfPoint(0, browser.ActualHeight)).Y
        viewport_top = viewer.PointToScreen(WpfPoint()).Y
        assert crew_end <= viewport_top and viewport_top < y < viewport_top + viewer.ViewportHeight, (crew_end, viewport_top, y)
        old_offset = viewer.VerticalOffset
        click_toggle()
        assert abs(marker.PointToScreen(WpfPoint()).Y - y) < 2, ("an earlier crew resize moved the visible text",
                y, marker.PointToScreen(WpfPoint()).Y, old_offset, viewer.VerticalOffset, viewer.ScrollableHeight)
        click_toggle()
        assert abs(marker.PointToScreen(WpfPoint()).Y - y) < 2, "reopening moved the visible text"
        replacement = Activator.CreateInstance(panel_type)
        replacement.RestoreLivePanel(panel, "")
        form.Content = replacement
        panel.Dispose()
        panel = replacement
        settle_layout()
        assert len(floors(panel)) == 5 and sum(property_of(r, "Active") for r in floors(panel)) == 1
        restored = latest_turn()
        browser = browser_of(restored)
        assert_status(browser, u"主智能体", "partial")
        assert expanded() and script("document.querySelector('.ui-acrc__sr').textContent") == ""
        stopped = [r for r in rows(panel) if r.GetType().Name == "CoordinatorTurn"][-2]
        assert_status(browser_of(stopped), u"空间拓扑设计智能体", "stopped")
        assert_status(browser_of(stopped), u"需求分析智能体", "done")
        assert not json.loads(property_of(floors(panel)[0], "Draft").GetRawText())["approvals"]
        # An incomplete zone draft still requires editing. Complete data can be approved inline.
        zone = Activator.CreateInstance(panel_type)
        form.Content = zone
        try:
            call(read_field(zone, "conversationArea"), "Enter", False)
            with open(os.path.join(os.path.dirname(os.environ["MEDIPLAN_STREAM_FIXTURE"]), "l_shape.json"), "rb") as stream:
                program = json.loads(stream.read().decode("utf-8-sig"))["program"]
            def zone_draft(value):
                call(read_field(zone, "session"), "AcceptProgramDraft", element(value))
                call(zone, "ShowDraftCard")
                settle_layout()
            missing = dict(program)
            del missing["corridor_width_m"]
            zone_draft(missing)
            assert read_field(zone, "draftConfirm") is None
            zone_draft(program)
            confirm = read_field(zone, "draftConfirm").ControlObject
            confirm.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
            wait_until(lambda: read_field(zone, "running") is None, "zone approval did not finish")
            assert read_field(zone, "confirmed") and not confirm.IsEnabled
            checked = json.loads(read_field(zone, "program").ToJsonString())
            assert checked["rooms"] == program["rooms"] and checked["patient_route"] == program["patient_route"]
        finally:
            form.Content = panel
            zone.Dispose()
        # A fresh panel gives the two widths the same conversation, without prior turns in the viewport.
        proof = Activator.CreateInstance(panel_type)
        form.Content = proof
        try:
            proof_chat = read_field(proof, "chat")
            call(proof_chat, "RestoreMessage", u"请解读任务书，并整理空间拓扑。", True)
            proof_turn = Activator.CreateInstance(turn_type, FLAGS, None, Array[Object]([None, None]), None)
            call(proof_chat, "Add", proof_turn)
            call(proof_turn, "Observe", element(event))
            call(proof_turn, "Observe", element(dict(stage="task", status="running", tools=["read_brief"])))
            browser = browser_of(proof_turn)
            assert_status(browser, u"需求分析智能体", "active")
            call(proof_turn, "EndCall", u"已完成", u"任务书已解读", element({}), receipt)
            call(proof_turn, "BeginDesign", "topology", u"设计空间拓扑")
            assert_status(browser, u"空间拓扑设计智能体", "dispatched")
            click_toggle()
            call(read_field(read_field(proof_turn, "section"), "toggle"), "OnClick")
            wait_until(lambda: script("""!document.querySelector('.ui-acrc__light') &&
                !document.querySelector('.ui-acrc__tree').getAnimations({subtree: true}).some(a =>
                  a.animationName === 'ui-acrc-got' && a.playState === 'running')"""), "handoff animation did not finish")
            for width, height, name in ((540, 560, "after-handoff"), (320, 620, "narrow")):
                form.ClientSize = Size(width, height)
                settle_layout()
                viewport = property_of(proof_chat, "NativeViewer")
                assert expanded() and viewport.VerticalOffset < 1
                assert browser.TranslatePoint(WpfPoint(), viewport).Y >= 0
                screenshot(proof.ControlObject, name, browser, viewport)
            progress = call(proof, "BeginProgress", u"生成执行记录")
            stage_roles = [("task", "requirements"), ("gcn", "gcn"), ("topology", "topology"),
                           ("generation", "generation"), ("evaluation", "evaluation")]
            for stage, role in stage_roles:
                call(progress, "UpdateStage", element(dict(stage=stage, status="completed")), False)
            call(progress, "Finish", u"执行记录", None, None)
            call(progress, "SetExpanded", True)
            call(proof_chat, "Bottom")
            wait_until(lambda: read_field(progress, "ready"), "generation progress WebView did not start")
            stage_browser = read_field(progress, "browser")
            wait_until(lambda: js(stage_browser, """Array.from(document.querySelectorAll('.agent-avatar'))
                .filter(i => i.complete && i.naturalWidth === 32).length === 5"""), "stage marks did not load")
            sources = js(stage_browser, "Array.from(document.querySelectorAll('.agent-avatar'), i => i.getAttribute('src'))")
            assert sources == ["agent-marks.svg#" + role for _, role in stage_roles]
            capture(stage_browser, "progress-marks")
        finally:
            form.Content = panel
            proof.Dispose()
        return "PASS: home and shared dot marks, neutral native confirmation and user bubble, expanded crew without route text or history at 540/320px, default transcript, inline zone/site/case/standard confirmations, backend release and real user stop, retained successful step, immutable snapshots, stale buttons, single crew, deduplication, truthful routed handoffs, partial failure, manual details, 320/540px layout, composer and scroll anchor, restored state without animation."
    finally:
        form.Close()
        panel.Dispose()


document = Rhino.RhinoDoc.ActiveDoc
if TARGET and document and not document.Path and not document.Objects.Count:
    try:
        result = run()
    except Exception:
        result = "FAIL: " + traceback.format_exc()
    File.WriteAllText(os.path.join(TARGET, "result.txt"), result)
    document.Modified = False
    Rhino.RhinoApp.RunScript("_-Exit", False)
