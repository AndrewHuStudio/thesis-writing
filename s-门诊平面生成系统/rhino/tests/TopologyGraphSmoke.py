# -*- coding: utf-8 -*-
"""Run a disposable Rhino with TOPOLOGY_SMOKE_RHP and TOPOLOGY_SMOKE_LOG."""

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
from System import Activator, Array, DateTime, Object, Type
from System.IO import File
from System.Reflection import Assembly, BindingFlags, TargetInvocationException
from System.Windows import RoutedEventArgs
from System.Windows.Controls import Button


FLAGS = BindingFlags.Instance | BindingFlags.NonPublic
LOG = os.environ["TOPOLOGY_SMOKE_LOG"]


def invoke(owner, name, *args):
    try:
        return owner.GetType().GetMethod(name, FLAGS).Invoke(owner, Array[Object](args))
    except TargetInvocationException as error:
        raise error.InnerException


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count
    assembly = Assembly.LoadFile(os.environ["TOPOLOGY_SMOKE_RHP"])
    panel = Activator.CreateInstance(assembly.GetType("OutpatientRhino.OutpatientPanel", True))
    form = Form()
    form.ClientSize, form.Location = Size(480, 740), Point(-2800, 0)
    form.Content = panel
    form.Show()
    invoke(panel, "LoadExample", True)
    model_run = os.environ.get("TOPOLOGY_SMOKE_GCN") == "1"
    if not model_run:
        read_field(panel, "program")["optional_connections"].Clear()
    scale = Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Meters, doc.ModelUnitSystem)
    ring = [(0, 0), (18, 0), (18, 14), (12, 14), (12, 9), (0, 9), (0, 0)]
    vertices = Array[Rhino.Geometry.Point3d]([Rhino.Geometry.Point3d(x * scale, y * scale, 0) for x, y in ring])
    boundary_id = doc.Objects.AddPolyline(vertices)
    selection = assembly.GetType("OutpatientRhino.BoundarySelection", True)
    pick = selection.GetMethod("FromObject", BindingFlags.Static | BindingFlags.NonPublic)
    boundary = pick.Invoke(None, Array[Object]([doc, Rhino.DocObjects.ObjRef(boundary_id)]))
    invoke(panel, "SetBoundary", boundary, True, None, True)
    write_field(panel, "confirmed", True)
    state = dict(phase="topology", task=invoke(panel, "SubmitAsync", u"进入平面拓扑"))
    deadline = DateTime.UtcNow.AddSeconds(160)

    def finish():
        Rhino.RhinoApp.Idle -= on_idle
        form.Close()
        panel.Dispose()
        doc.Modified = False
        Rhino.RhinoApp.RunScript("_-Exit", False)

    def on_idle(sender, args):
        try:
            if not state["task"].IsCompleted:
                if DateTime.UtcNow > deadline:
                    raise Exception("Native topology workflow timed out")
                return
            state["task"].GetAwaiter().GetResult()
            if state["phase"] == "topology":
                graph = read_field(panel, "topology")
                draft = json.loads(graph.GetRawText())
                assert draft["status"] == "awaiting_review" and len(draft["alternatives"]) >= 2
                assert len(set(c["signature"] for c in draft["alternatives"])) == len(draft["alternatives"])
                state["phase"] = "selected"
                state["task"] = invoke(panel, "SelectDesign", graph, "central")
                return
            if state["phase"] == "selected":
                graph = read_field(panel, "topology")
                assert str(graph.ValueKind) == "Object", read_field(panel, "status").Text
                assert read_field(panel, "topologyCard") is not None, read_field(panel, "status").Text
                assert read_field(panel, "topologyCard").Visible, "The user cannot open the returned graph"
                payload = json.loads(graph.GetRawText())
                state["checksum"] = payload["checksum"]
                assert str(read_field(panel, "report").ValueKind) == "Undefined"
                assert payload["selected"] == "central" and payload["handoff"] and len(payload["nodes"]) == 6
                assert sum(bool(edge["modes"]) for edge in payload["edges"]) == 5 + int(model_run)
                if model_run:
                    staff = next(e for e in payload["edges"] if e["kind"] == "access" and e["pair"] == ["P01", "S01"])
                    assert staff["model_evidence"]["rank"] == 1 and staff["modes"] == ["staff"]
                dialog_type = assembly.GetType("OutpatientRhino.TopologyGraphDialog", True)
                ctor = dialog_type.GetConstructor(FLAGS, None, Array[Type]([graph.GetType()]), None)
                dialog = ctor.Invoke(Array[Object]([graph]))
                try:
                    canvas = read_field(dialog, "canvas")
                    buttons = [item for item in canvas.Children if isinstance(item, Button)]
                    assert len(buttons) == 6 and canvas.Children.Count == len(buttons) + len(payload["edges"])
                    corridor = next(button for button in buttons if button.ToolTip == u"公共走廊")
                    corridor.RaiseEvent(RoutedEventArgs(Button.ClickEvent))
                    details = read_field(dialog, "details").Text
                    assert u"诊室" in details and u"通行" in details
                finally:
                    dialog.Dispose()
                state["phase"] = "generate"
                if os.environ.get("TOPOLOGY_SMOKE_CHAT") == "1":
                    state["task"] = invoke(panel, "SubmitAsync", u"我确认这张拓扑图，按它生成平面图。")
                else:
                    state["task"] = invoke(panel, "GenerateFromTopology")
                return
            result = read_field(panel, "report")
            assert str(result.ValueKind) == "Object", (
                str(read_field(panel, "status").Text), [t["assistant"] for t in read_field(panel, "conversationHistory").ToArray()])
            report = json.loads(result.GetRawText())
            assert report["status"] == "completed"
            assert report["topology"]["selected_design"]["checksum"] == state["checksum"]
            doors = report["layout"]["doors"]
            assert len(report["layout"]["rooms"]) == 4 and len(doors) == 4 + int(model_run)
            if model_run:
                assert any(set(door["pair"]) == set(["P01", "S01"]) for door in doors)
                assert report["topology"]["access_gcn"]["selected_count"] == 1
            assert read_field(panel, "plan") is not None and doc.Objects.Count == 1
            replay = invoke(panel, "GenerateFromTopology")
            assert replay.IsCompleted and not panel.HasActiveRequest
            replay.GetAwaiter().GetResult()
            assert read_field(panel, "report").GetRawText() == result.GetRawText()
            File.WriteAllText(LOG, "PASS: revision %s, checksum %s, 4 rooms, %d doors, gcn_adopted=%s, chat=%s" %
                              (report["topology"]["selected_design"]["revision"], state["checksum"], len(doors), model_run,
                               os.environ.get("TOPOLOGY_SMOKE_CHAT", "0")))
        except Exception:
            File.WriteAllText(LOG, "FAIL: " + traceback.format_exc())
        finish()

    Rhino.RhinoApp.Idle += on_idle


try:
    File.WriteAllText(LOG, "Starting Rhino topology smoke")
    run()
except Exception:
    File.WriteAllText(LOG, "FAIL: " + traceback.format_exc())
    doc = Rhino.RhinoDoc.ActiveDoc
    if doc and not doc.Path and not doc.Modified:
        Rhino.RhinoApp.RunScript("_-Exit", False)
