# -*- coding: utf-8 -*-
"""Exercise the active MediPlan chat in a disposable Rhino, using a synthetic boundary."""
import json
import os
import traceback
import clr
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field
import Rhino
for lib in ("Eto", "WindowsBase", "PresentationCore", "PresentationFramework"):
    clr.AddReference(lib)
from Eto.Drawing import Point, Size
from Eto.Forms import Form
from System import Activator, Array, DateTime, Object
from System.IO import File, MemoryStream
from System.Reflection import Assembly, BindingFlags
from System.Windows import Point as WpfPoint, Rect
from System.Windows.Media import DrawingVisual, PixelFormats, RectangleGeometry
from System.Windows.Media.Imaging import BitmapCacheOption, BitmapCreateOptions, BitmapFrame, PngBitmapEncoder, RenderTargetBitmap

flags = BindingFlags.Instance | BindingFlags.NonPublic
target = os.environ["COORDINATOR_TEST_DIR"]


def field(obj, name):
    return read_field(obj, name)


def call(obj, name, *args):
    return obj.GetType().GetMethod(name, flags).Invoke(obj, Array[Object](args))


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count
    assembly = Assembly.LoadFile(os.environ["COORDINATOR_TEST_RHP"])
    panel = Activator.CreateInstance(assembly.GetType("OutpatientRhino.OutpatientPanel", True))
    form = Form()
    form.ClientSize, form.Location = Size(482, 740), Point(-3000, 0)
    form.Content = panel
    form.Show()

    def shot(name):
        surface = panel.ControlObject
        surface.UpdateLayout()
        img = RenderTargetBitmap(panel.Width, panel.Height, 96, 96, PixelFormats.Pbgra32)
        img.Render(surface)
        # WebView2 paints in a separate HWND. Composite its actual pixels into the offscreen WPF capture.
        visual = DrawingVisual()
        draw = visual.RenderOpen()
        draw.DrawImage(img, Rect(0, 0, panel.Width, panel.Height))
        viewport = chat.ControlObject
        origin = viewport.TranslatePoint(WpfPoint(), surface)
        draw.PushClip(RectangleGeometry(Rect(origin.X, origin.Y, viewport.ActualWidth, viewport.ActualHeight)))
        for row in rows:
            if row.Control.GetType().Name != "MarkdownReply":
                continue
            browser = field(row.Control, "view")
            if not browser.IsVisible or browser.CoreWebView2 is None:
                continue
            pt = browser.TranslatePoint(WpfPoint(), surface)
            if pt.Y + browser.ActualHeight < origin.Y or pt.Y > origin.Y + viewport.ActualHeight:
                continue
            capture = browser.CoreWebView2.GetType().GetMethod("CapturePreviewAsync")
            png = capture.GetParameters()[0].ParameterType.GetEnumValues().GetValue(0)
            with MemoryStream() as buffer:
                task = browser.CoreWebView2.CapturePreviewAsync(png, buffer)
                until = DateTime.UtcNow.AddSeconds(5)
                while not task.IsCompleted and DateTime.UtcNow < until:
                    Rhino.RhinoApp.Wait()
                if not task.IsCompleted:
                    raise Exception("WebView screenshot timed out")
                task.GetAwaiter().GetResult()
                buffer.Position = 0
                frame = BitmapFrame.Create(buffer, BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad)
                draw.DrawImage(frame, Rect(pt.X, pt.Y, browser.ActualWidth, browser.ActualHeight))
        draw.Pop()
        draw.Close()
        img = RenderTargetBitmap(panel.Width, panel.Height, 96, 96, PixelFormats.Pbgra32)
        img.Render(visual)
        encoder = PngBitmapEncoder()
        encoder.Frames.Add(BitmapFrame.Create(img))
        with File.Create(os.path.join(target, name + ".png")) as output:
            encoder.Save(output)

    chat = field(panel, "chat")
    rows = field(chat, "messages").Items

    def turns():
        return [row.Control for row in rows if row.Control.GetType().Name == "CoordinatorTurn"]

    def entries(turn):
        return [json.loads(x.ToJsonString()) for x in field(turn, "entries")]

    def expanded(turn):
        return bool(field(field(turn, "section"), "toggle").IsChecked)

    def check_compact_measurement(turn):
        scope = field(turn, "steps")
        tool = next(row.Control for row in scope.Items
                    if row.Control.GetType().Name == "AnalysisDisclosure")
        header = field(tool, "toggle")
        header.ApplyTemplate()
        assert header.IsHitTestVisible and header.Focusable
        assert header.Template.FindName("Surface", header) is None
        assert field(tool, "title").Text == u"测量建筑边界"
        assert field(tool, "detail").Text == u"已完成"
        assert header.Template.FindName("Arrow", header).Visibility.ToString() == "Visible"
        assert field(tool, "title").Foreground.Color.R == field(tool, "title").Foreground.Color.G

    def check_reply_position(reply, label):
        web = field(reply, "view")
        task = web.CoreWebView2.ExecuteScriptAsync("""
            (() => { const block = document.querySelector('#root > div > :first-child');
                     const {x, y} = block.getBoundingClientRect(); return [x, y]; })()
        """)
        until = DateTime.UtcNow.AddSeconds(5)
        while not task.IsCompleted and DateTime.UtcNow < until:
            Rhino.RhinoApp.Wait()
        assert task.IsCompleted, "could not measure reply text"
        x, y = json.loads(task.GetAwaiter().GetResult())
        pos = web.TranslatePoint(WpfPoint(x, y), label)
        assert abs(pos.X) <= 1, ("reply left offset", pos.X)
        gap = pos.Y - label.ActualHeight
        assert 0 <= gap <= 14, ("summary to reply gap", gap)

    greeting = os.environ.get("COORDINATOR_SUMMARY_ONLY") == "1"
    if greeting:
        form.ClientSize = Size(610, 700)
        call(panel, "SubmitAsync", u"你好")
    else:
        scale = Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Meters, doc.ModelUnitSystem)
        points = [(0, 0), (24, 0), (20, 12), (0, 12), (0, 0)]
        pts = Array[Rhino.Geometry.Point3d]([Rhino.Geometry.Point3d(x*scale, y*scale, 0) for x, y in points])
        obj = doc.Objects.AddPolyline(pts)
        selection = assembly.GetType("OutpatientRhino.BoundarySelection")
        pick = selection.GetMethod("FromObject", BindingFlags.Static | BindingFlags.NonPublic)
        call(panel, "SetBoundary", pick.Invoke(None, Array[Object]([doc, Rhino.DocObjects.ObjRef(obj)])),
             True, None, True)
        assert len(turns()) == 0 and field(panel, "running") is None
        call(panel, "SubmitAsync", u"这块建筑边界最长的一边是多少米？")
    assert len(turns()) == 1 and not expanded(turns()[0])
    phase = [0]
    activity = []
    deadline = DateTime.UtcNow.AddMinutes(6)
    ticking = [False]

    def advance(sender, args):
        if ticking[0]:
            return
        ticking[0] = True
        try:
            assert DateTime.UtcNow < deadline, "timeout in phase %s" % phase[0]
            turn = turns()[-1]
            if field(panel, "running") is not None:
                if phase[0] == 1 and field(turn, "children").Count and not activity:
                    assert not expanded(turn)
                    shot("delegation")
                    activity.append(True)
                return
            state = field(turn, "state")
            if greeting:
                assert state == u"已完成" and not expanded(turn), state
                reply = rows[rows.Count - 1].Control
                assert reply.GetType().Name == "MarkdownReply"
                playback = field(reply, "playback")
                text = field(reply, "text")
                if playback.GetType().GetProperty("VisibleText", flags).GetValue(playback) != text:
                    return
                section = field(turn, "section")
                toggle, label = field(section, "toggle"), field(section, "title")
                panel.ControlObject.UpdateLayout()
                assert turn.Content.Items[0].Control == section, "run summary must be the first row"
                top = toggle.TranslatePoint(WpfPoint(), turn.ControlObject).Y
                assert 0 <= top < 3, top
                arrow = toggle.Template.FindName("Arrow", toggle)
                assert label.Text.startswith(u"已完成 "), label.Text
                check_reply_position(reply, label)
                gap = arrow.TranslatePoint(WpfPoint(), label).X - label.ActualWidth
                assert 1 <= gap <= 10 and toggle.ActualWidth < 160, (gap, toggle.ActualWidth)
                assert toggle.Template.FindName("Surface", toggle) is None
                shot("greeting-collapsed")
                stroke = arrow.Stroke
                toggle.Focus()
                assert arrow.Stroke == stroke and arrow.StrokeThickness == 1.25
                toggle.IsChecked = True
                note = field(turn, "steps").Items[0].Control
                assert note.TextColor.Rb == note.TextColor.Gb == note.TextColor.Bb == 104
                assert text == field(reply, "text") and reply.Visible
                shot("greeting-expanded")
                # Older panels saved a finished follow-up question as waiting and restored its text in a bubble.
                turn.GetType().GetField("state", flags).SetValue(turn, u"待你确认")
                from System import Int64
                turn.GetType().GetField("elapsed", flags).SetValue(turn, Int64(127000))
                restored = Activator.CreateInstance(panel.GetType())
                try:
                    restored.RestoreLivePanel(panel, "")
                    history = [r.Control for r in field(field(restored, "chat"), "messages").Items]
                    old_turn = next(row for row in history if row.GetType().Name == "CoordinatorTurn")
                    assert field(old_turn, "state") == u"已完成" and expanded(old_turn)
                    assert field(field(old_turn, "section"), "title").Text == u"已完成 2m 7s"
                    assert history[-1].GetType().Name == "MarkdownReply" and field(history[-1], "text") == text
                finally:
                    restored.Dispose()
                finish("PASS: completed summary, aligned compact reply, focused arrow, neutral trace and restored answer.")
                return
            if phase[0] == 0:
                assert state == u"已完成" and not expanded(turn), state
                assert not field(turn, "children").Count and field(panel, "program") is None
                assert any(e.get("tool") == u"测量建筑边界" for e in entries(turn))
                assert "24" in list(field(panel, "conversationHistory"))[-1]["assistant"]
                check_compact_measurement(turn)
                phase[0] = 1
                call(panel, "SubmitAsync", u"按当前边界，先拟一份有候诊和诊室的小型门诊空间清单。")
            elif phase[0] == 1:
                assert state == u"已完成" and not expanded(turn), state
                assert field(turn, "children").Count == 1 and field(panel, "program") is not None
                transfers = [(e.get("from"), e.get("to")) for e in entries(turn) if e.get("kind") == "handoff"]
                assert transfers == [("mediplan", "requirements"), ("requirements", "mediplan")]
                owner = field(panel, "briefAnalysis")
                assert field(owner, "resultSlot").Content is not None
                assert field(turn, "outputs").Visible
                assert "draft_program" in field(owner, "records")[0].ToJsonString()
                assert field(panel, "plan") is None and doc.Objects.Count == 1
                assert not field(panel, "confirmed"), "Proposing a room list must wait for the architect"
                final_reply = [r.Control for r in rows if r.Control.GetType().Name == "MarkdownReply"][-1]
                playback = field(final_reply, "playback")
                visible = playback.GetType().GetProperty("VisibleText", flags).GetValue(playback)
                if visible != field(final_reply, "text"):
                    return
                shot("answer")
                form.ClientSize = Size(320, 740)
                field(field(turn, "section"), "toggle").IsChecked = True
                agent_toggle = field(field(owner, "section"), "toggle")
                assert not agent_toggle.IsChecked
                agent_toggle.IsChecked = True
                assert field(owner, "steps").Visible and expanded(turn)
                assert field(field(turn, "section"), "title").Text.startswith(u"已完成 ")
                shot("history")
                restored = Activator.CreateInstance(panel.GetType())
                try:
                    restored.RestoreLivePanel(panel, "")
                    assert field(restored, "briefAnalysis") is not None
                    assert "draft_program" in field(field(restored, "briefAnalysis"), "records")[0].ToJsonString()
                finally:
                    restored.Dispose()
                archive = owner.GetType().GetMethod("SetFloorResult", flags)
                empty_draft = Activator.CreateInstance(archive.GetParameters()[1].ParameterType)
                archive.Invoke(owner, Array[Object]([None, empty_draft]))
                field(field(turn, "section"), "toggle").IsChecked = False
                panel.ControlObject.UpdateLayout()
                assert field(turn, "outputs").ControlObject.ActualHeight < 1, "archived card left a gap"
                phase[0] = 2
                call(panel, "SubmitAsync", u"帮我再看一下刚才的清单。")
                field(panel, "running").Cancel()
            else:
                assert state == u"已取消" and not field(turn, "children").Count
                assert field(panel, "program") is not None and doc.Objects.Count == 1
                finish("PASS: selection, measurement, delegation, final answer, re-open, 320px, reload and cancellation.")
        except Exception:
            from Eto.Forms import Label
            notes = [row.Control.Text for row in rows if isinstance(row.Control, Label)]
            current = turns()[-1]
            records = [record.ToJsonString() for agent in field(current, "children") for record in field(agent, "records")]
            finish(u"FAIL: " + traceback.format_exc() + u"\n" + u"\n".join(notes)
                   + u"\n" + json.dumps(entries(current), ensure_ascii=False) + u"\n" + u"\n".join(records))
        finally:
            ticking[0] = False

    def finish(result):
        Rhino.RhinoApp.Idle -= advance
        File.WriteAllText(os.path.join(target, "result.txt"), result)
        form.Close()
        panel.Dispose()
        doc.Modified = False
        Rhino.RhinoApp.RunScript("_-Exit", False)

    Rhino.RhinoApp.Idle += advance


try:
    run()
except Exception:
    File.WriteAllText(os.path.join(target, "result.txt"), "FAIL: " + traceback.format_exc())
    Rhino.RhinoApp.RunScript("_-Exit", False)
