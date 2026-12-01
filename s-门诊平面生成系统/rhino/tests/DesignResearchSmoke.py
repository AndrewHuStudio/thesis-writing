# -*- coding: utf-8 -*-
"""Exercise the real empty-start route and receipt widgets in a disposable Rhino."""
import json
import os
import sys
import traceback


def checkpoint(stage):
    with open(os.environ["RESEARCH_RESULT"] + ".progress", "a") as stream:
        stream.write(stage + "\n")


checkpoint("loading")
import clr
import Rhino
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field
for lib in ("Eto", "WindowsBase", "PresentationCore", "PresentationFramework"):
    clr.AddReference(lib)
from Eto.Drawing import Size, Point
from Eto.Forms import Form
from System import Activator, DateTime
from System.IO import File
from System.Reflection import Assembly, BindingFlags
from System.Windows import Application, RoutedEventArgs
from System.Windows.Controls import Button
from System.Windows.Media import VisualTreeHelper
from System.Windows.Threading import DispatcherTimer
from System import TimeSpan


def find_button(visual, caption):
    if isinstance(visual, Button) and (visual.IsDefault or str(visual.Content) == caption):
        return visual
    for i in range(VisualTreeHelper.GetChildrenCount(visual)):
        found = find_button(VisualTreeHelper.GetChild(visual, i), caption)
        if found is not None:
            return found


def wait(task, minutes=4):
    deadline = DateTime.UtcNow.AddMinutes(minutes)
    while not task.IsCompleted and DateTime.UtcNow < deadline:
        Rhino.RhinoApp.Wait()
    assert task.IsCompleted, "Run exceeded deadline"
    task.GetAwaiter().GetResult()


def run():
    checkpoint("panel")
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count
    assembly = Assembly.LoadFile(os.environ["RESEARCH_RHP"])
    panel = Activator.CreateInstance(assembly.GetType("OutpatientRhino.OutpatientPanel", True))
    form = Form()
    form.ClientSize, form.Location, form.Content = Size(350, 720), Point(-3000, 0), panel
    form.Show()
    notices = set()
    try:
        for request in (u"请帮我生成门诊平面。", u"直接生成"):
            checkpoint("composer")
            read_field(panel, "composer").Text = request
            method = panel.GetType().GetMethod("SendFromComposerAsync", BindingFlags.Instance | BindingFlags.NonPublic)
            task = method.Invoke(panel, None)
            deadline = DateTime.UtcNow.AddMinutes(6)
            while not task.IsCompleted and DateTime.UtcNow < deadline:
                Rhino.RhinoApp.Wait()
                rows = read_field(read_field(panel, "chat"), "messages").Items
                for turn in [r.Control for r in rows if r.Control.GetType().Name == "CoordinatorTurn"]:
                    for owner in read_field(turn, "children"):
                        for row in read_field(owner, "batch"):
                            header = row.Header if hasattr(row, "Header") else read_field(row, "<Header>k__BackingField")
                            surface = read_field(header, "searchHost")
                            if surface is not None and surface.Visible:
                                assert not read_field(owner, "searchWidgets").Count
                                notices.add("passive search")
            assert task.IsCompleted, "Run exceeded deadline"
            task.GetAwaiter().GetResult()
        history = list(read_field(panel, "conversationHistory"))
        assert len(history) == 2 and u"规模" in history[0]["assistant"]
        rows = read_field(read_field(panel, "chat"), "messages").Items
        turn = [r.Control for r in rows if r.Control.GetType().Name == "CoordinatorTurn"][-1]
        owner = list(read_field(turn, "children"))[0]
        widgets = list(read_field(owner, "searchWidgets"))
        assert len(widgets) == 2 and all(not read_field(w, "toggle").IsChecked for w in widgets)
        read_field(widgets[0], "toggle").IsChecked = True
        raw = json.loads(read_field(panel, "research").GetRawText())
        assert 0 < len(raw["cases"]["options"]) <= 5 and "standards" in raw and not doc.Objects.Count
        assert "passive search" in notices
        read_field(panel, "composer").Text = u"用示例建筑轮廓拟单区清单"
        checkpoint("drafting")
        wait(method.Invoke(panel, None))
        program = read_field(panel, "program")
        assert program is not None and not read_field(panel, "confirmed")
        checkpoint("reviewing")
        # A test architect explicitly accepts the draft in the actual modal editor of this disposable process.
        timer = DispatcherTimer()
        timer.Interval = TimeSpan.FromMilliseconds(200)
        approval_timeout = DateTime.UtcNow.AddSeconds(45)
        def approve(sender, args):
            for window in Application.Current.Windows:
                if window.Title == u"核对门诊空间清单":
                    if DateTime.UtcNow > approval_timeout:
                        timer.Stop()
                        window.Close()
                        return
                    button = find_button(window, u"确认空间清单")
                    if button is not None:
                        timer.Stop()
                        button.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
                        return
        timer.Tick += approve
        timer.Start()
        try:
            read_field(panel, "composer").Text = u"确认清单"
            wait(method.Invoke(panel, None))
        finally:
            timer.Stop()
            timer.Tick -= approve
        assert read_field(panel, "confirmed")
        checkpoint("generating")
        read_field(panel, "composer").Text = u"按已确认清单生成平面"
        wait(method.Invoke(panel, None))
        generated = json.loads(read_field(panel, "report").GetRawText())
        assert generated["status"] in ("completed", "no_layout_found") and not doc.Objects.Count
        assert bool(generated["layout"]) == (generated["status"] == "completed")
        return dict(case_sources=[c["source"] for c in raw["cases"]["options"]], gaps=raw["standards"]["gaps"],
                    reading=raw.get("reading", {}).get("case_id"), turns=len(history),
                    closed_widgets=len(widgets), final=history[-1]["assistant"], generation=generated["status"],
                    rooms=len(generated["program"]["rooms"]))
    finally:
        form.Close()
        panel.Dispose()


try:
    output = json.dumps(run(), ensure_ascii=False)
except Exception:
    output = "FAIL: " + traceback.format_exc()
File.WriteAllText(os.environ["RESEARCH_RESULT"], output)
Rhino.RhinoApp.RunScript("_-Exit", False)
