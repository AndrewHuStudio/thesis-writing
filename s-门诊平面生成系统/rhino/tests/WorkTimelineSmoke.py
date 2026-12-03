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
from System import Action, Activator, Array, DateTime, Int64, Object
from System.IO import File
from System.Reflection import Assembly, BindingFlags
from System.Text.Json import JsonDocument, JsonDocumentOptions
from System.Threading import Thread
from System.Windows import Point as WpfPoint, Rect, Size as WpfSize, SystemParameters, UIElement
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


def visible_text_blocks(node):
    if isinstance(node, TextBlock) and node.IsVisible:
        yield node
    for index in range(VisualTreeHelper.GetChildrenCount(node)):
        for block in visible_text_blocks(VisualTreeHelper.GetChild(node, index)):
            yield block


def visible_text(node):
    return (block.Text for block in visible_text_blocks(node))


def find_visual(node, type_name):
    if node.GetType().Name == type_name:
        return node
    for index in range(VisualTreeHelper.GetChildrenCount(node)):
        found = find_visual(VisualTreeHelper.GetChild(node, index), type_name)
        if found is not None:
            return found
    return None


def completed_caption(turn):
    seconds = field(turn, "elapsed") // 1000
    duration = ("%ds" % seconds if seconds < 60 else "%dm %ds" % divmod(seconds, 60))
    return u"已完成 " + duration


def verify_summary_arrow(turn_type):
    turn = Activator.CreateInstance(turn_type, flags, None, Array[Object]([None, None]), None)
    try:
        section = field(turn, "section")
        toggle = field(section, "toggle")
        title = field(section, "title")
        toggle.ApplyTemplate()
        arrow = toggle.Template.FindName("Arrow", toggle)
        initial_caption = title.Text
        assert initial_caption.startswith(u"正在思考 "), initial_caption
        assert not toggle.IsChecked and arrow.RenderTransform.Value.IsIdentity, "New thinking rows must start collapsed"
        for expanded in (True, False):
            toggle.IsChecked = expanded
            toggle.Measure(WpfSize(320, 64))
            toggle.Arrange(Rect(WpfPoint(0, 0), toggle.DesiredSize))
            arrow_left = arrow.TransformToAncestor(toggle).TransformBounds(arrow.RenderedGeometry.Bounds).Left
            title_right = title.TranslatePoint(WpfPoint(title.ActualWidth, 0), toggle).X
            gap = arrow_left - title_right
            assert 0 < gap <= 4, "Thinking arrow gap %.2f (expanded: %s)" % (gap, expanded)
        call(turn, "Observe", element({"event": "speaking", "action": "final"}))
        deadline = DateTime.UtcNow.AddSeconds(4)
        while title.Text == initial_caption and DateTime.UtcNow < deadline:
            Thread.Sleep(20)
            toggle.Dispatcher.Invoke(Action(lambda: None), DispatcherPriority.ApplicationIdle)
        assert title.Text.startswith(u"正在思考 ") and title.Text != initial_caption, title.Text
        call(turn, "Finish", u"已完成")
        assert title.Text == completed_caption(turn) and not field(turn, "clock").IsRunning, title.Text
        static = BindingFlags.Static | BindingFlags.NonPublic
        hover = clr.GetClrType(UIElement).GetField("IsMouseOverPropertyKey", static).GetValue(None)
        focus = clr.GetClrType(UIElement).GetField("IsKeyboardFocusedPropertyKey", static).GetValue(None)
        try:
            assert not toggle.IsChecked and arrow.StrokeThickness == 1.25
            neutral = arrow.Stroke
            toggle.SetValue(hover, True)
            call(toggle, "OnClick")
            assert toggle.IsChecked and arrow.RenderTransform.Angle == 90
            assert arrow.StrokeThickness == 1.25
            toggle.ClearValue(hover)
            toggle.SetValue(focus, True)
            call(toggle, "OnClick")
            assert not toggle.IsChecked and arrow.RenderTransform.Value.IsIdentity
            assert arrow.StrokeThickness == 1.25 and arrow.Stroke == neutral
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
        turn = Activator.CreateInstance(turn_type, flags, None, Array[Object]([None, None]), None)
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
        opening_note = field(first, "liveNote")
        opening_row = field(first, "steps").Items[0].Control
        call(first, "Append", u"说明")
        assert field(first, "steps").Items.Count == 1
        assert field(first, "liveNote") == opening_note and opening_note.Text == u"第一段说明"
        call(field(field(first, "section"), "toggle"), "OnClick")
        layout()
        opening_block = next(visible_text_blocks(opening_row.ControlObject))
        assert opening_block == opening_note and opening_block.FontSize == 14
        assert abs(opening_block.LineHeight - 23.1) < .01
        dispatch(first)
        dispatch(first)
        delegated_title = field(field(first, "section"), "title")
        assert delegated_title.Text == u"工作记录与工具调用", delegated_title.Text
        trace = field(first, "steps").Items
        owner = field(first, "child")
        assert trace.Count == 2 and trace[0].Control == opening_row and trace[1].Control == owner
        agent_group = field(owner, "section")
        assert field(agent_group, "title").Text == u"解读任务书"
        assert field(agent_group, "activityIcon").Tag == "requirements" and field(agent_group, "activityIcon").Source.Drawing.IsFrozen
        assert field(agent_group, "activityIcon").Width == 20
        rows = field(owner, "steps").Items
        observe(first, "task", status="running", tools=["read_brief"])
        original = rows[0].Control
        tool_icon = field(original, "activityIcon")
        assert tool_icon.Width == 13
        assert VisualTreeHelper.GetParent(tool_icon).Width == field(agent_group, "activityIcon").Width
        agent_toggle = field(agent_group, "toggle")
        layout()
        agent_arrow = agent_toggle.Template.FindName("Arrow", agent_toggle)
        assert not agent_toggle.IsChecked and agent_arrow.RenderTransform.Value.IsIdentity
        assert not field(original, "title").IsVisible
        neutral = agent_arrow.Stroke
        focus = clr.GetClrType(UIElement).GetField("IsKeyboardFocusedPropertyKey", BindingFlags.Static | BindingFlags.NonPublic).GetValue(None)
        agent_toggle.SetValue(focus, True)
        try:
            call(agent_toggle, "OnClick")
            assert agent_arrow.RenderTransform.Angle == 90 and agent_arrow.Stroke == neutral and agent_arrow.StrokeThickness == 1.4
        finally:
            agent_toggle.ClearValue(focus)
        layout()
        labels = (delegated_title, field(agent_group, "title"), field(original, "title"))
        starts = [label.TranslatePoint(WpfPoint(0, 0), first.ControlObject).X for label in labels]
        assert max(starts) - min(starts) < 1, starts
        observe(first, "task", status="running", tools=["read_brief"], activity=u"已读取原文")
        assert rows.Count == 1 and rows[0].Control == original
        observe(first, "task", status="running", tools=["interpret_brief"])
        assert field(agent_group, "title").Text == u"解读空间需求"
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
        assert u"执行者 · 需求分析智能体" not in texts
        transfer = element({"from": "requirements", "to": "mediplan", "id": "extract"})
        call(first, "EndCall", u"已完成", u"已核对任务书", element({}), transfer)
        call(first, "EndCall", u"已完成", u"已核对任务书", element({}), transfer)
        assert delegated_title.Text == u"工作记录与工具调用", delegated_title.Text
        assert trace.Count == 2
        saved = [json.loads(item.ToJsonString()) for item in field(first, "entries")]
        assert len([entry for entry in saved if entry["kind"] == "handoff"]) == 2
        call(first, "Append", u"下一步核对空间清单。")
        layout()
        assert next(visible_text(trace[2].Control.ControlObject)) == u"下一步核对空间清单。"
        call(first,"Finish",u"已完成")
        assert delegated_title.Text == u"工作记录与工具调用", delegated_title.Text
        assert field(field(first,"section"),"toggle").IsChecked and field(second,"toggle").IsChecked
        call(field(agent_group, "toggle"), "OnClick")
        layout()
        assert not field(agent_group, "toggle").IsChecked
        assert u"第 2 段 · 「核对首层出入口。」" not in visible_text(first.ControlObject)
        restored = new_turn()
        snapshot = call(first, "Capture", None)
        snapshot["elapsed"] = Int64(127000)
        call(restored, "Restore", snapshot, None)
        assert field(field(restored, "section"), "title").Text == u"工作记录与工具调用" and field(restored, "elapsed") == 127000
        restored_trace = field(restored, "steps").Items
        assert restored_trace.Count == 3
        layout()
        restored_block = next(visible_text_blocks(restored_trace[0].Control.ControlObject))
        assert restored_block.Text == opening_note.Text and restored_block.LineHeight == opening_block.LineHeight
        assert not field(field(restored_trace[1].Control, "section"), "toggle").IsChecked
        assert list(visible_text(restored_trace[2].Control.ControlObject)) == list(visible_text(trace[2].Control.ControlObject))

        # Search reports stay inside the work log until the reader opens it.
        research = new_turn()
        observe(research, "coordinator", event="call", action="design_research", name=u"案例与规范调研", delegated=True,
                handoff={"from": "mediplan", "to": "requirements", "id": "design_research"})
        observe(research, "task", status="running", tools=["recommend_cases"])
        owner = field(research, "child")
        results = field(owner, "searchReceipts").Items[0].Control
        assert not results.ControlObject.IsVisible
        field(field(research, "section"), "toggle").IsChecked = True
        field(field(owner, "section"), "toggle").IsChecked = True
        layout()
        search = field(results, "search")
        case_header = field(results, "cases")
        search_toggle, case_toggle = field(search, "toggle"), field(case_header, "toggle")
        assert not search_toggle.IsChecked and not case_header.Visible
        observe(research, "task", status="running", search_phase=u"搜索网页案例")
        observe(research, "task", status="running", search_phase=u"核对项目页")
        layout()
        sources = field(results, "sources")
        links = field(sources, "chips").Children
        assert not search_toggle.IsChecked and not sources.IsVisible
        cases = [dict(name=u"门诊建筑案例 %d · 医院首层空间组织" % num,
                      url="https://www.gooood.cn/case-%d.htm" % num) for num in range(5)]
        cases[-1]["source"] = "reviewed_catalog"
        for case in cases:
            observe(research, "task", status="running", case_preview=case)
        layout()
        assert links.Count == 0 and not case_header.Visible and field(results, "cards").Content is None
        observe(research, "task", status="completed", tool="recommend_cases", cases={"options": cases})
        layout()
        assert search_toggle.IsChecked and links.Count == 4
        assert sources.IsVisible and not case_header.Visible and field(results, "cards").Content is None, "Sources must render before the image cards"
        deadline = DateTime.UtcNow.AddSeconds(3)
        while not case_header.Visible and DateTime.UtcNow < deadline:
            Thread.Sleep(16)
            layout()
        assert case_header.Visible and case_toggle.IsChecked
        assert field(field(research, "section"), "toggle").IsChecked
        assert field(field(owner, "section"), "toggle").IsChecked
        strip = field(sources, "strip")
        assert list(visible_text(sources)).count(cases[0]["name"]) == 1
        assert links[0].ToolTip.endswith(cases[0]["url"])
        positions = [link.TranslatePoint(WpfPoint(0, 0), sources) for link in links]
        assert max(point.Y for point in positions) - min(point.Y for point in positions) < 1
        assert all(left.X < right.X for left, right in zip(positions, positions[1:]))
        chip_start = links[0].TranslatePoint(WpfPoint(0, 0), research.ControlObject).X
        tool_start = field(search, "title").TranslatePoint(WpfPoint(0, 0), research.ControlObject).X
        assert abs(chip_start - tool_start) < 1, (chip_start, tool_start)
        preview_strip = find_visual(case_header.ControlObject, "CasePreviewStrip")
        assert preview_strip is not None and preview_strip.Content.Children.Count == 5
        first_card = preview_strip.Content.Children[0].Content
        assert first_card.CornerRadius.TopLeft == 8 and first_card.Child.Children.Count == 2
        assert strip.TranslatePoint(WpfPoint(0, 0), results.ControlObject).Y < preview_strip.TranslatePoint(WpfPoint(0, 0), results.ControlObject).Y
        for row in (strip, preview_strip):
            edge = row.Template.FindName("PART_ScrollContentPresenter", row)
            assert row.ScrollableWidth > 0 and str(row.ComputedHorizontalScrollBarVisibility) == "Collapsed"
            if not SystemParameters.HighContrast:
                assert edge.OpacityMask is not None and abs(edge.OpacityMask.EndPoint.X - row.ViewportWidth) < 1
            row.ScrollToRightEnd()
            layout()
            assert abs(row.HorizontalOffset - row.ScrollableWidth) < 1 and edge.OpacityMask is None
            row.ScrollToLeftEnd()
        layout()
        call(search_toggle, "OnClick")
        layout()
        assert not sources.IsVisible and preview_strip.IsVisible
        call(case_toggle, "OnClick")
        layout()
        assert not preview_strip.IsVisible
        assert abs(case_header.ControlObject.ActualHeight - case_toggle.ActualHeight) < 1
        observe(research, "task", status="running", tools=["retrieve_standards"])
        observe(research, "task", status="completed", tool="retrieve_standards", standards={"clauses": [], "gaps": [u"缺少本地适用条文"]})
        standards = field(owner, "steps").Items[1].Control
        assert field(standards, "detail").Text == u"查看规范缺口"
        call(field(standards, "toggle"), "OnClick")
        layout()
        assert u"缺少本地适用条文" in visible_text(standards.ControlObject)
        call(research, "EndCall", u"已完成", u"案例与规范已返回", element({}), element({}))
        call(research, "Finish", u"已完成")
        assert field(field(owner, "section"), "title").Text == u"检索了 5 个建筑案例 · 记录了规范检索缺口"
        assert field(owner, "searchReceipts").Items.Count == 1
        restored_research = new_turn()
        restored_owner = call(restored_research, "Restore", call(research, "Capture", owner), None)
        restored_results = field(restored_owner, "searchReceipts").Items[0].Control
        restored_cases = field(restored_results, "cases")
        restored_search = field(restored_results, "search")
        assert not field(restored_cases, "toggle").IsChecked and not field(restored_search, "toggle").IsChecked
        call(field(restored_cases, "toggle"), "OnClick")
        layout()
        assert cases[4]["name"] in visible_text(restored_cases.ControlObject)
        assert find_visual(restored_cases.ControlObject, "CasePreviewStrip").Content.Children.Count == 5

        # A later coordinator error must leave the returned tool successful.
        interrupted = new_turn()
        observe(interrupted, "coordinator", event="call", action="inspect", name=u"查阅需求资料", delegated=False)
        tool_title = field(field(interrupted, "section"), "title")
        assert tool_title.Text.startswith(u"正在思考 "), tool_title.Text
        call(interrupted,"EndCall",u"已完成",u"已查阅清单",element({}),element({}))
        observe(interrupted,"coordinator",event="thinking")
        call(interrupted,"EndCall",u"运行失败",u"模型回复未完整返回。",element({}),element({}))
        call(interrupted,"Finish",u"部分完成")
        assert not field(field(interrupted, "section"), "toggle").IsChecked
        trace=field(interrupted,"steps").Items
        assert trace.Count==2 and field(trace[0].Control,"detail").Text==u"已完成"
        assert field(trace[1].Control,"detail").Text==u"运行失败"
        assert field(interrupted, "failedStep") == u"处理工具返回结果" and field(interrupted, "state") == u"部分完成"
        crew_data = json.loads(field(field(interrupted, "crew"), "payload"))
        assert crew_data["root"]["status"] == "partial"

        # Reach the bottom, scroll away, then append genuine row controls below the viewport.
        follow = new_turn()
        dispatch(follow)
        call(field(field(follow, "section"), "toggle"), "OnClick")
        call(field(field(field(follow, "child"), "section"), "toggle"), "OnClick")
        for i in range(20):
            observe(follow,"task",status="running",tools=["step-%d" % i])
        call(chat,"Follow")
        layout()
        viewer = chat.GetType().GetProperty("NativeViewer", flags).GetValue(chat)
        assert viewer.ScrollableHeight>200 and abs(viewer.VerticalOffset-viewer.ScrollableHeight)<2
        target_offset = viewer.VerticalOffset - 170
        call(chat,"ScrollBy",-170.0)
        deadline = DateTime.UtcNow.AddSeconds(2)
        while abs(viewer.VerticalOffset - target_offset) >= 1 and DateTime.UtcNow < deadline:
            Thread.Sleep(16)
            layout()
        offset = viewer.VerticalOffset
        assert abs(offset - target_offset) < 1, "Wheel scroll did not reach the requested reading position"
        assert not field(chat,"followsLatest")
        for i in range(20,23):
            observe(follow,"task",status="running",tools=["step-%d" % i])
            call(chat,"Follow")
        layout()
        assert abs(offset-viewer.VerticalOffset)<1
        call(follow,"EndCall",u"运行失败",u"模拟读取错误",element({}),transfer)
        call(follow,"Finish",u"部分完成")
        failed_title=field(field(follow,"section"),"title").Text
        assert failed_title == u"工作记录与工具调用" and field(follow, "failedStep") == "step-22"
        crew_data = json.loads(field(field(follow, "crew"), "payload"))
        assert crew_data["root"]["status"] == "partial" and crew_data["root"]["children"][0]["status"] == "failed"
        follow_trace = field(follow, "steps").Items
        assert follow_trace.Count == 1
        child = follow_trace[0].Control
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
        return "PASS: collapsed defaults and neutral arrows; batch search links and image cards; independent disclosures and restore; right fades; scrolling at 320px."
    finally:
        form.Close()
        chat.Dispose()


try:
    result = run()
except Exception:
    result = "FAIL: "+traceback.format_exc()
File.WriteAllText(os.path.join(target,"timeline-smoke.txt"),result)
Rhino.RhinoApp.RunScript("_-Exit", False)
