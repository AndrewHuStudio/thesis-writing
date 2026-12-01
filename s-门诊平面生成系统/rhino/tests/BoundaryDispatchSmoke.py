# -*- coding: utf-8 -*-
"""Run against configured models in a disposable Rhino /new process."""
import json
import os
import traceback

import clr
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field
import Rhino
for library in ("Eto", "WindowsBase", "PresentationFramework"):
    clr.AddReference(library)
from Eto.Drawing import Point, Size
from Eto.Forms import Form
from Rhino.Geometry import Point3d
from Rhino.Input.Custom import GetBaseClass
from System import Activator, Array, DateTime, TimeSpan
from System.Collections.Generic import Dictionary
from System.IO import File
from System.Reflection import Assembly, BindingFlags
from System.Windows.Threading import DispatcherTimer

flags = BindingFlags.Instance | BindingFlags.NonPublic
target = os.environ["BOUNDARY_DISPATCH_DIR"]


def field(obj, name):
    return read_field(obj, name)


def turns(panel):
    rows = field(field(panel, "chat"), "messages").Items
    return [row.Control for row in rows if row.Control.GetType().Name == "CoordinatorTurn"]


def cancel_pick(panel, doc):
    doc.Objects.UnselectAll()
    timer = DispatcherTimer()
    timer.Interval = TimeSpan.FromMilliseconds(120)

    def cancel(sender, args):
        GetBaseClass.PostCustomMessage("cancel")

    timer.Tick += cancel
    timer.Start()
    try:
        assert panel.PickLiveBoundary(doc) == Rhino.Commands.Result.Cancel
    finally:
        timer.Stop()
        timer.Tick -= cancel


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count, "expected an empty disposable document"
    scale = Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Meters, doc.ModelUnitSystem)
    corners = [(0, 0), (62, 0), (62, 36), (0, 36), (0, 0)]
    shape = doc.Objects.AddPolyline(Array[Point3d]([Point3d(x * scale, y * scale, 0) for x, y in corners]))
    panel_type = Assembly.LoadFile(os.environ["BOUNDARY_DISPATCH_RHP"]).GetType("OutpatientRhino.OutpatientPanel", True)
    scenarios = [
        ("first", None),
        ("analysis", u"选好建筑外边界后请先分析这个进深对门诊候诊区自然采光的影响。"),
        ("cases", u"我选好边界后，请先查找有来源的门诊建筑案例供我对照。")
    ]
    try:
        for key, intent in scenarios:
            panel = Activator.CreateInstance(panel_type)
            form = Form()
            form.ClientSize, form.Location = Size(360, 740), Point(-3000, 0)
            form.Content = panel
            form.Show()
            try:
                history = field(panel, "conversationHistory")
                if intent:
                    earlier = Dictionary[str, str]()
                    earlier["user"], earlier["assistant"] = intent, u"我会等你选定边界。"
                    history.Enqueue(earlier)
                editor = field(panel, "composer")
                editor.Text = u"未发送的草稿"
                if key == "first":
                    cancel_pick(panel, doc)
                    assert not turns(panel) and history.Count == 0 and field(panel, "boundary") is None
                doc.Objects.UnselectAll()
                assert doc.Objects.Select(shape, True)
                assert panel.PickLiveBoundary(doc) == Rhino.Commands.Result.Success
                assert len(turns(panel)) == 1 and field(panel, "pendingBoundaryCard") is not None
                deadline = DateTime.UtcNow.AddMinutes(6)
                while field(panel, "running") is not None and DateTime.UtcNow < deadline:
                    Rhino.RhinoApp.Wait()
                assert field(panel, "running") is None, "coordinator timeout"
                turn = turns(panel)[0]
                entries = [json.loads(e.ToJsonString()) for e in field(turn, "entries")]
                result = {"scenario": key, "prior_intent": intent, "state": field(turn, "state"),
                          "actions": [e["id"] for e in entries if e.get("kind") == "handoff" and e["from"] == "mediplan"]}
                if history.Count == int(bool(intent)) + 1:
                    last = list(history)[-1]
                    assert last["event"] == "boundary_selected" and not last.ContainsKey("user")
                    result["answer"] = last["assistant"]
                File.WriteAllText(os.path.join(target, key + ".json"), json.dumps(result, ensure_ascii=False, indent=2))
                assert result["state"] == u"已完成" and result.get("answer"), result
                assert len(turns(panel)) == 1 and editor.Text == u"未发送的草稿"
                assert field(panel, "program") is None and doc.Objects.Count == 1
                if key == "analysis":
                    assert any(term in result["answer"] for term in (u"采光", u"自然光", u"进深")), result
                if key == "cases":
                    assert "recommend_cases" in result["actions"], result
                if key == "first":
                    boundary = field(panel, "boundary")
                    cancel_pick(panel, doc)
                    assert field(panel, "boundary") == boundary and len(turns(panel)) == 1 and history.Count == 1
            finally:
                form.Close()
                panel.Dispose()
    finally:
        doc.Objects.Delete(shape, True)
        doc.Modified = False


try:
    run()
    outcome = "PASS: native pick, one turn per success, draft preserved, cancel before/after selection, analysis and cases."
except Exception:
    outcome = "FAIL: " + traceback.format_exc()
File.WriteAllText(os.path.join(target, "result.txt"), outcome)
Rhino.RhinoApp.RunScript("_-Exit", False)
