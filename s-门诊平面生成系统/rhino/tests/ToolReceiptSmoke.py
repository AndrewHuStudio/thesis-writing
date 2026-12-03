# -*- coding: utf-8 -*-
"""Run in a disposable Rhino /new process with the FloorRequirementsSmoke environment."""
import io
import json
import os
import traceback

import clr
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field
import Rhino
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
clr.AddReference("System.Text.Json")
from Eto.Drawing import Point, Size
from Eto.Forms import Form
from System import Action, Activator, Array, Object, TimeSpan
from System.IO import File
from System.Reflection import Assembly, BindingFlags
from System.Text.Json import JsonDocument, JsonDocumentOptions
from System.Windows import Point as WpfPoint, RoutedEventArgs, SystemParameters, Visibility
from System.Windows.Controls import Button, CheckBox, TextBlock
from System.Windows.Media import VisualTreeHelper
from System.Windows.Threading import DispatcherPriority

flags = BindingFlags.Instance | BindingFlags.NonPublic
work = os.environ["OUTPATIENT_FLOOR_SMOKE"]
fixture = os.path.join(os.environ["OUTPATIENT_REPO_ROOT"], u"s-门诊平面生成系统", "backend", "examples",
                       u"片区综合医院_首层需求草稿.json")
doc = Rhino.RhinoDoc.ActiveDoc
if not doc or doc.Path or doc.Objects.Count:
    raise RuntimeError("Expected a disposable, empty Rhino document")


def field(subject, name):
    return read_field(subject, name)


def call(subject, name, *args):
    return subject.GetType().GetMethod(name, flags).Invoke(subject, Array[Object](args))


def element(value):
    parsed = JsonDocument.Parse(json.dumps(value, ensure_ascii=False), JsonDocumentOptions())
    try:
        return parsed.RootElement.Clone()
    finally:
        parsed.Dispose()


def descendants(node):
    yield node
    for index in range(VisualTreeHelper.GetChildrenCount(node)):
        for child in descendants(VisualTreeHelper.GetChild(node, index)):
            yield child


def texts(node):
    return [n.Text for n in descendants(node) if isinstance(n, TextBlock) and n.IsVisible]


def buttons(node, label):
    return [n for n in descendants(node) if isinstance(n, Button) and n.IsVisible and n.Content == label]


def click(button):
    button.RaiseEvent(RoutedEventArgs(Button.ClickEvent))


def layout(form):
    visual = form.ControlObject
    visual.UpdateLayout()
    visual.Dispatcher.Invoke(Action(lambda: None), DispatcherPriority.ApplicationIdle)
    visual.UpdateLayout()


def write_result(message):
    File.WriteAllText(os.path.join(work, "result.txt"), message)


def capture(visual, name):
    from System.Windows import Rect
    from System.Windows.Media import Brushes, DrawingVisual, PixelFormats, VisualBrush
    from System.Windows.Media.Imaging import BitmapFrame, PngBitmapEncoder, RenderTargetBitmap
    width, height = int(visual.ActualWidth + 1), int(visual.ActualHeight + 1)
    drawing = DrawingVisual()
    bounds = Rect(0, 0, width, height)
    ctx = drawing.RenderOpen()
    ctx.DrawRectangle(Brushes.White, None, bounds)
    ctx.DrawRectangle(VisualBrush(visual), None, bounds)
    ctx.Close()
    bitmap = RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32)
    bitmap.Render(drawing)
    encoder = PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(bitmap))
    with File.Create(os.path.join(work, name)) as stream:
        encoder.Save(stream)


def checks(panel, form, draft):
    owner = call(panel, "NewAnalysis")
    group = field(owner, "toolGroup")
    toggle = field(group, "toggle")
    rows = field(owner, "steps").Items

    def start(tool):
        call(owner, "Start", tool)
        call(owner, "UpdateStage", element({"status": "running", "tools": [tool]}))
        return rows[rows.Count - 1].Control

    def check_sweep(row, active):
        title = field(row, "title")
        sweep = field(row, "sweep")
        animated = active and title.IsVisible and SystemParameters.ClientAreaAnimation and not SystemParameters.HighContrast
        assert (sweep is not None) == animated
        if animated:
            assert title.Foreground.RelativeTransform == sweep and sweep.HasAnimatedProperties

    assert not toggle.IsChecked and not group.Visible
    field(field(owner, "section"), "toggle").IsChecked = True
    toggle.IsChecked = True
    row = start("retrieve_standards")
    layout(form)
    assert field(row, "title").IsVisible
    assert field(row, "toggle").ActualHeight <= 35
    check_sweep(row, True)
    check_sweep(group, False)
    if SystemParameters.ClientAreaAnimation and not SystemParameters.HighContrast:
        from System.Windows.Threading import Dispatcher, DispatcherFrame, DispatcherTimer
        layout(form)
        frame = DispatcherFrame()
        timer = DispatcherTimer()
        timer.Interval = TimeSpan.FromMilliseconds(180)
        samples = [field(row, "sweep").X]
        def tick(sender, args):
            samples.append(field(row, "sweep").X)
            if len(samples) == 3:
                timer.Stop()
                frame.Continue = False
        timer.Tick += tick
        timer.Start()
        Dispatcher.PushFrame(frame)
        assert max(samples) - min(samples) > .01, samples
    toggle.IsChecked = False
    check_sweep(row, True)
    call(owner, "UpdateStage", element({"status": "completed"}))
    check_sweep(row, False)
    call(owner, "Finish", element({"draft": draft}), u"已完成", None)
    assert not toggle.IsChecked and rows.Count == 1 and rows[0].Control == row

    gap = { "clauses": [], "gaps": [u"专题没有匹配条文。"] }
    second = start("retrieve_standards")
    call(owner, "Finish", element({"draft": {"standards": gap}}), u"已完成", None)
    assert not toggle.IsChecked and rows.Count == 2
    toggle.IsChecked = True
    field(row, "toggle").IsChecked = True
    field(second, "toggle").IsChecked = True
    layout(form)
    cited = texts(row.ControlObject)
    assert any(u"PDF 第 24 页 · 印刷第 16 页" in line for line in cited), cited
    assert any(u"5.2.6" in line for line in cited) and any(u"2024年局部修订" in line for line in cited)
    assert any(u"规则摘要" in line for line in cited) and not any(u"条文原文" in line for line in cited)
    assert any(u"适用条件" in line for line in cited) and any(u"待设计者核对" in line for line in cited)
    assert draft["standards"]["gaps"][0] in cited
    cache = os.path.join(os.environ["LOCALAPPDATA"], "OutpatientRhino", "standards", draft["standards"]["cached_file"])
    assert bool(buttons(row.ControlObject, u"打开规范 PDF")) == os.path.isfile(cache)
    assert not buttons(row.ControlObject, u"已核对原页与适用条件")
    absent = texts(second.ControlObject)
    assert gap["gaps"][0] in absent and any(u"未检索到" in line for line in absent)
    assert not any(u"PDF 第" in line for line in absent)
    field(second, "toggle").IsChecked = False
    case_row = start("recommend_cases")
    call(owner, "Finish", element({"draft": draft}), u"已完成", None)
    field(case_row, "toggle").IsChecked = True
    layout(form)
    sources = texts(case_row.ControlObject)
    assert any(u"项目网页 · " in line for line in sources) and any(u"已整理案例库 · " in line for line in sources)
    assert any(u"来源类型待核对" in line for line in sources)
    assert len(buttons(case_row.ControlObject, u"查看项目页")) == len(draft["cases"]["options"])
    assert not any(isinstance(n, CheckBox) for n in descendants(case_row.ControlObject))
    assert field(row, "toggle").IsChecked and not field(second, "toggle").IsChecked
    for width in (320, 540):
        form.ClientSize = Size(width, 850)
        layout(form)
        for receipt in (row, case_row):
            visual = receipt.ControlObject
            for n in descendants(visual):
                if isinstance(n, TextBlock) and n.IsVisible:
                    origin = n.TranslatePoint(WpfPoint(0, 0), visual)
                    assert origin.X >= -1 and origin.X + n.ActualWidth <= visual.ActualWidth + 1 <= width + 2
                    assert origin.Y + n.ActualHeight <= visual.ActualHeight + 2, (n.Text, origin.Y, visual.ActualHeight)
        title = next(n for n in descendants(case_row.ControlObject) if isinstance(n, TextBlock) and n.Text == draft["cases"]["options"][0]["name"])
        if width == 320:
            assert title.ActualHeight > title.LineHeight * 1.8, title.ActualHeight
            capture(row.ControlObject, "standards-320.png")
            capture(case_row.ControlObject, "case-sources-320.png")
    row4 = start("draft_program")
    call(owner, "UpdateStage", element({"status": "running", "tools": ["draft_program"]}))
    check_sweep(row4, False)
    row5 = rows[rows.Count - 1].Control
    assert row4 != row5 and field(owner, "callCount") == 5
    call(owner, "UpdateStage", element({"status": "awaiting_confirmation"}))
    check_sweep(row5, False)
    check_sweep(group, False)
    call(owner, "Finish", element({}), u"已完成", None)
    for state in (u"已取消", u"运行失败"):
        stopped = start("recommend_cases")
        call(owner, "Finish", element({}), state, u"测试回执")
        check_sweep(stopped, False)
        assert state in field(stopped, "detail").Text
    cloned = Activator.CreateInstance(panel.GetType())
    try:
        cloned.RestoreLivePanel(panel, "")
        chat = field(cloned, "chat")
        restored = field(chat, "messages").Items[field(chat, "messages").Items.Count - 1].Control
        assert field(restored, "callCount") == 7
        assert field(field(restored, "toolGroup"), "toggle").IsChecked
        assert field(field(restored, "steps").Items[0].Control, "toggle").IsChecked
        assert not field(field(restored, "steps").Items[1].Control, "toggle").IsChecked
    finally:
        cloned.Dispose()

    partial = call(panel, "NewAnalysis")
    call(partial, "Start", "extract")
    call(partial, "UpdateStage", element({"status":"running","tools":["interpret_brief"]}))
    finding = dict(source=u"原文1", quote=u"诊室靠近候诊区", title=u"候诊位置", reading=u"候诊区靠近诊室。")
    call(partial, "UpdateStage", element({"status":"running","model":"fixture","verified_findings":[finding]}))
    call(partial, "UpdateStage", element({"status":"running","tools":["interpret_journeys"]}))
    call(partial, "Finish", element({}), u"运行失败", u"儿童流线的回复被截断。")
    layout(form)
    shown = texts(partial.ControlObject)
    assert u"部分完成" in shown and finding["reading"] not in shown
    field(field(partial, "section"), "toggle").IsChecked = True
    field(field(partial, "toolGroup"), "toggle").IsChecked = True
    field(field(partial, "steps").Items[field(partial, "steps").Items.Count-1].Control, "toggle").IsChecked = True
    layout(form)
    shown = texts(partial.ControlObject)
    assert finding["reading"] in shown and u"儿童流线的回复被截断。" in shown
    assert field(panel, "floorCard") is None


def live_flow(panel, form):
    """Exercise business buttons and the backend in an isolated copy of the example draft."""
    def turn():
        return [item.Control for item in field(field(panel, "chat"), "messages").Items
                if item.Control.GetType().Name == "CoordinatorTurn"][-1]

    def owner():
        return field(turn(), "children")[0]

    def current():
        return json.loads(field(panel, "floorDraft").GetRawText())

    def press(label):
        layout(form)
        matches = buttons(field(panel, "floorCard").ControlObject, label)
        assert len(matches) == 1 and matches[0].IsEnabled, label
        click(matches[0])

    def capture_receipt(name):
        field(field(turn(), "section"), "toggle").IsChecked = True
        group = field(field(owner(), "section"), "toggle")
        rows = field(owner(), "steps").Items
        row = rows[rows.Count - 1].Control
        group.IsChecked = True
        field(row, "toggle").IsChecked = True
        layout(form)
        capture(row.ControlObject, name)
        field(row, "toggle").IsChecked = False
        group.IsChecked = False

    def dialog_action(method, title, inspect):
        from System.Windows import Application as WpfApplication
        errors = []
        def act():
            window = None
            try:
                window = next(w for w in WpfApplication.Current.Windows if w.Title == title)
                window.UpdateLayout()
                inspect(window)
            except Exception:
                errors.append(traceback.format_exc())
            finally:
                if window is not None and window.IsVisible:
                    window.Close()
        form.ControlObject.Dispatcher.InvokeAsync(Action(act), DispatcherPriority.ApplicationIdle)
        call(panel, method)
        assert not errors, "\n".join(errors)

    yield call(panel, "ResumeFloorAsync", fixture, doc)
    press(u"确认红线与进场点")
    yield None
    press(u"查找参考案例")
    yield None
    cases = current()["cases"]["options"]
    capture_receipt("catalog-320.png")
    def choose_cases(window):
        boxes = [n for n in descendants(window) if isinstance(n, CheckBox) and n.IsVisible]
        assert len(boxes) == len(cases) and len(boxes) >= 2
        boxes[0].IsChecked = boxes[1].IsChecked = True
        click(buttons(window, u"采用所选做法")[0])
    dialog_action("ShowFloorCases", u"选择参考案例", choose_cases)
    yield None
    assert len(current()["cases"]["selected"]) == 2
    # The fixture already has checked-page evidence. Review the test copy, then request fresh evidence.
    dialog_action("ShowFloorStandards", u"核对适用规范",
                  lambda window: click(buttons(window, u"已核对原页与适用条件")[0]))
    yield None
    assert all(c["review_status"] == "architect_confirmed" for c in current()["standards"]["clauses"])
    yield call(panel, "FloorAction", "retrieve_standards", None)
    report = current()["standards"]
    assert report["clauses"] or report["gaps"]
    capture_receipt("standards-320.png")
    counts = "cases %s; clauses %d; gaps %d" % (
        ",".join(c["source"] for c in cases), len(report["clauses"]), len(report["gaps"]))
    yield call(panel, "FloorAction", "recommend_cases", element({"urls": [c["url"] for c in cases]}))
    pages = current()["cases"]
    assert all(c["source"] == "project_page" for c in pages["options"])
    if pages["options"]:
        layout(form)
        def verify_pages(window):
            assert any(u"项目网页 · " in line for line in texts(window))
        dialog_action("ShowFloorCases", u"选择参考案例", verify_pages)
        capture_receipt("web-320.png")
    File.WriteAllText(os.path.join(work, "live-counts.txt"), counts + "; supplied URLs: %d project pages, %d gaps" %
                      (len(pages["options"]), len(pages["gaps"])))
    with io.open(fixture, encoding="utf-8-sig") as stream:
        incomplete = json.load(stream)
    incomplete["project"]["hospital_type"] = ""
    path = os.path.join(work, "missing-context.json")
    File.WriteAllText(path, json.dumps(incomplete, ensure_ascii=False))
    yield call(panel, "ResumeFloorAsync", path, doc)
    press(u"确认红线与进场点")
    yield None
    press(u"跳过案例")
    yield None
    assert current()["cases"]["status"] == "skipped"
    press(u"检索规范条文")
    yield None
    layout(form)
    missing = current()["standards"]
    assert not missing["clauses"]
    def verify_gaps(window):
        assert missing["gaps"][0] in texts(window)
        assert not buttons(window, u"已核对原页与适用条件")
    dialog_action("ShowFloorStandards", u"核对适用规范", verify_gaps)
    yield call(panel, "FloorAction", "confirm_standards", None)
    records = field(owner(), "records")
    assert json.loads(records[records.Count - 1].ToJsonString())["state"] == u"运行失败"
    call(panel, "FloorAction", "recommend_cases", None)
    yield "cancel"
    last = json.loads(field(owner(), "records")[0].ToJsonString())
    assert last["state"] == u"已停止" and last["calls"][-1]["state"] == u"已停止"


def run_live(panel, form):
    flow = live_flow(panel, form)
    state = dict(busy=False, wait=None)

    def advance(sender, args):
        if state["busy"]:
            return
        if field(panel, "running") is not None:
            turns = [row.Control for row in field(field(panel, "chat"), "messages").Items
                     if row.Control.GetType().Name == "CoordinatorTurn"]
            if state["wait"] == "cancel" and turns and field(field(turns[-1], "children")[0], "batch").Count:
                state["wait"] = None
                click(field(panel, "composerAction").ControlObject)
            return
        state["busy"] = True
        try:
            task = state["wait"]
            if task is not None and task != "cancel":
                task.GetAwaiter().GetResult()
            state["wait"] = next(flow)
        except StopIteration:
            end("PASS: live resume, retrieval, multi-select, adopt/skip, confirmation, standards gap, failed confirmation and in-flight cancellation")
        except Exception:
            end("FAIL: " + traceback.format_exc())
        finally:
            state["busy"] = False

    def end(message):
        Rhino.RhinoApp.Idle -= advance
        write_result(message)
        form.Close()
        panel.Dispose()
        Rhino.RhinoApp.RunScript("_-Exit", False)

    Rhino.RhinoApp.Idle += advance


def run():
    assembly = Assembly.LoadFile(os.environ["OUTPATIENT_FLOOR_RHP"])
    panel = Activator.CreateInstance(assembly.GetType("OutpatientRhino.OutpatientPanel", True))
    form = Form()
    form.ClientSize, form.Location = Size(320, 850), Point(-4000, 0)
    form.Content = panel
    form.Show()
    call(field(panel, "conversationArea"), "Enter", False)
    if os.environ.get("OUTPATIENT_LIVE_SOURCES") == "1":
        run_live(panel, form)
        return
    with io.open(fixture, encoding="utf-8-sig") as stream:
        draft = json.load(stream)
    # Exercise mixed provenance and wrapping without depending on a search engine's ranking.
    draft["cases"]["options"][0]["source"] = "project_page"
    draft["cases"]["options"][0]["name"] = u"门诊医技综合楼与急诊入口改造项目" * 4
    draft["cases"]["options"][-1].pop("source")
    draft["standards"]["clauses"][-1].pop("printed_page")
    draft["standards"]["gaps"] = [u"另一个专题尚缺少定位条文。"]
    try:
        checks(panel, form, draft)
        write_result("PASS: tools visible on dispatch, title sweep lifecycle, repeated calls, awaiting/cancel/error, snapshot isolation, approval ownership, mixed provenance, 320/540 wrapping and restored expansion")
    finally:
        form.Close()
        panel.Dispose()
    Rhino.RhinoApp.RunScript("_-Exit", False)


try:
    run()
except Exception:
    write_result("FAIL: " + traceback.format_exc())
    Rhino.RhinoApp.RunScript("_-Exit", False)
