# -*- coding: utf-8 -*-
"""Run in an empty Rhino /new process with DIRECT_GENERATION_RHP and DIRECT_GENERATION_LOG.

Uses the configured model on a synthetic boundary. The model may return a layout
that fails geometry checks; both a reviewed preview and a recorded failure are valid.
"""
import json
import os
import traceback

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field, write_field
import Rhino
import clr
for name in ("Eto", "WindowsBase", "PresentationCore", "PresentationFramework"):
    clr.AddReference(name)
from Eto.Forms import Label
from System import Activator, Array, Object
from System.IO import File
from System.Reflection import Assembly, BindingFlags


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    if doc is None or doc.Path or doc.Objects.Count:
        raise Exception("Expected a disposable empty Rhino document")
    flags = BindingFlags.Instance | BindingFlags.NonPublic
    assembly = Assembly.LoadFile(os.environ["DIRECT_GENERATION_RHP"])
    panel = Activator.CreateInstance(assembly.GetType("OutpatientRhino.OutpatientPanel", True))

    def call(name, args):
        return panel.GetType().GetMethod(name, flags).Invoke(panel, Array[Object](args))

    def transcript(owner):
        chat = read_field(owner, "chat")
        messages = chat.GetType().GetField("messages", flags).GetValue(chat)
        return [row.Control for row in messages.Items]

    def verify_decisions(owner, count):
        rows = transcript(owner)
        notes = [(i, row.Text) for i, row in enumerate(rows) if isinstance(row, Label)]
        proposal = next(i for i, text in notes if "192" in text and u"需求分析智能体" in text)
        layout = next(i for i, text in notes if str(count) in text and u"平面拓扑智能体" in text)
        calls = [i for i, row in enumerate(rows) if row.GetType().Name == "AgentProgressCard"]
        assert len(calls) == 2 and proposal < calls[0] < layout < calls[1], (proposal, layout, calls)
        tools = []
        for i in calls:
            assert rows[i].GetType().GetField("toggle", flags).GetValue(rows[i]).Visible
            events = rows[i].GetType().GetField("events", flags).GetValue(rows[i])
            tools.append([tool for event in events for tool in json.loads(event.ToJsonString()).get("tools", [])])
        assert tools[0] == ["draft_program"] and "draft_program" not in tools[1] and "access_gcn" in tools[1]

    scale = Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Meters, doc.ModelUnitSystem)
    ring = [(0, 0), (18, 0), (18, 14), (12, 14), (12, 9), (0, 9), (0, 0)]
    pts = Array[Rhino.Geometry.Point3d]([Rhino.Geometry.Point3d(x * scale, y * scale, 0) for x, y in ring])
    object_id = doc.Objects.AddPolyline(pts)
    selection = assembly.GetType("OutpatientRhino.BoundarySelection")
    pick = selection.GetMethod("FromObject", BindingFlags.Static | BindingFlags.NonPublic)
    boundary = pick.Invoke(None, Array[Object]([doc, Rhino.DocObjects.ObjRef(object_id)]))
    call("SetBoundary", [boundary, True, None, True])
    composer = read_field(panel, "composer")
    if os.environ.get("DIRECT_GENERATION_BUTTON") == "1":
        from System.Windows import RoutedEventArgs
        from System.Windows.Controls import Button
        button = read_field(panel, "boundaryActions").Items[0].Control
        button.ControlObject.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
        assert any(isinstance(row, Label) and u"需求分析智能体" in row.Text for row in transcript(panel))
        active = read_field(panel, "latestProgress")
        assert not active.GetType().GetField("toggle", flags).GetValue(active).Visible
        assert not read_field(panel, "status").Visible
        pending = None
    else:
        composer.Text = u"这就是医院的边界，你给我生成全部"
        pending = call("SendFromComposerAsync", [])

    def finish(sender, args):
        if (pending is not None and not pending.IsCompleted) or read_field(panel, "running") is not None:
            return
        Rhino.RhinoApp.Idle -= finish
        try:
            if pending is not None:
                pending.GetAwaiter().GetResult()
            raw = read_field(panel, "report")
            assert str(raw.ValueKind) == "Object", read_field(panel, "status").Text
            report = json.loads(raw.GetRawText())
            assert report["program"]["draft_source"] == "model_inference"
            verify_decisions(panel, len(report["program"]["rooms"]))
            assert report["attempts"] and report["prediction"]["access_scores"]
            assert report["boundary"]["summary"]["area_m2"] == 192
            if report["status"] == "completed":
                assert report["layout"] and read_field(panel, "plan") is not None
            else:
                assert report["status"] == "no_layout_found" and report["layout"] is None
            assert not read_field(panel, "confirmed") and doc.Objects.Count == 1
            assert doc.Objects.FindId(object_id) is not None

            incomplete = Activator.CreateInstance(panel.GetType())
            try:
                incomplete.GetType().GetMethod("SetBoundary", flags).Invoke(incomplete, Array[Object]([boundary, True, None, True]))
                draft = read_field(panel, "program").DeepClone()
                draft["corridor_width_m"] = None
                write_field(incomplete, "program", draft)
                read_field(incomplete, "composer").Text = u"生成平面"
                send = incomplete.GetType().GetMethod("SendFromComposerAsync", flags)
                task = send.Invoke(incomplete, None)
                assert task.IsCompleted
                task.GetAwaiter().GetResult()
                assert str(read_field(incomplete, "report").ValueKind) == "Undefined"
                assert read_field(incomplete, "draftEdit").Enabled
                assert read_field(incomplete, "draftGenerate") is None
                rows = transcript(incomplete)
                assert any(isinstance(row, Label) and u"清单还缺走廊净宽。" in row.Text for row in rows)
                assert not any(row.GetType().Name == "AgentProgressCard" for row in rows)
            finally:
                incomplete.Dispose()

            # A stale selection must not prevent the fixed panel from loading.
            assert doc.Objects.Delete(object_id, True)
            restored = Activator.CreateInstance(panel.GetType())
            try:
                restored.RestoreLivePanel(panel, "")
                assert read_field(restored, "boundary") is None
                assert read_field(restored, "plan") is None
                assert read_field(restored, "report").GetRawText() == raw.GetRawText()
                verify_decisions(restored, len(report["program"]["rooms"]))
                assert read_field(restored, "resultExport").Enabled
                assert read_field(restored, "resultWrite") is None
            finally:
                restored.Dispose()
            File.WriteAllText(log, "PASS: one send, %s, %d rooms, %d attempts, 0 generation writes, incomplete draft stopped, stale report restored" %
                              (report["status"], len(report["program"]["rooms"]), len(report["attempts"])))
        except Exception:
            File.WriteAllText(log, "FAIL: " + traceback.format_exc())
        finally:
            panel.Dispose()
            doc.Modified = False  # Only this test's temporary polyline was added and removed.
            Rhino.RhinoApp.RunScript("_-Exit", False)
    Rhino.RhinoApp.Idle += finish


log = os.environ["DIRECT_GENERATION_LOG"]
try:
    File.WriteAllText(log, "Starting direct generation")
    run()
except Exception:
    File.WriteAllText(log, "FAIL: " + traceback.format_exc())
    Rhino.RhinoApp.RunScript("_-Exit", False)
