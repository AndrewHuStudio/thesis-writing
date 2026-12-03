# -*- coding: utf-8 -*-
"""Verify immutable boundary overlays and generated geometry in a disposable Rhino document."""
import json
import os
import sys
import traceback
import clr
import Rhino

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field

for library in ("Eto", "PresentationFramework", "System.Text.Json"):
    clr.AddReference(library)
from Eto.Forms import Form
from Eto.Drawing import Point, Size
from System import Activator, Array, DateTime, Double, Object
from System.IO import File
from System.Reflection import Assembly, BindingFlags

flags = BindingFlags.Instance | BindingFlags.NonPublic
log = os.environ["SITE_MAP_SMOKE_LOG"]


def invoke(owner, name, *args):
    return owner.GetType().GetMethod(name, flags).Invoke(owner, Array[Object](args))


def ring(points):
    return Array[Array[Double]]([Array[Double](p) for p in points])


def maps(panel):
    rows = panel.CaptureLiveSession()["transcript"]
    return [json.loads(r["value"].GetRawText()) for r in rows if r["kind"] == "siteMap"]


def exercise():
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count
    plugin = Assembly.LoadFile(os.environ["SITE_MAP_SMOKE_RHP"])
    panel_type = plugin.GetType("OutpatientRhino.OutpatientPanel", True)
    panel = Activator.CreateInstance(panel_type)
    form = Form()
    form.Location, form.ClientSize = Point(-2700, 0), Size(480, 740)
    form.Content = panel
    form.Show()
    land = [(100,200),(140,200),(140,230),(100,230),(100,200)]
    setback = [(104,204),(133,204),(133,220),(119,220),(119,226),(104,226),(104,204)]
    invoke(panel, "LoadExample", True)
    read_field(panel, "program")["optional_connections"].Clear()

    def steps():
        yield invoke(panel, "AcceptSiteLine", doc, ring(land), False)
        first = maps(panel)
        assert len(first) == 1 and first[0]["setback"] is None and not first[0]["polygons"]
        assert read_field(panel, "boundary") is None and first[0]["fixed_reference"] is None
        yield invoke(panel, "GeneratePlansAsync", False, False, False)
        draft = maps(panel)[-1]
        assert draft["footprint_area_m2"] > 0 and not draft["setback"] and draft["entry"]
        yield invoke(panel, "AcceptSiteLine", doc, ring(setback), True)
        picked = maps(panel)[-1]
        assert picked["comparison"] and picked["setback"][0] == list(setback[0]) and picked["polygons"] == draft["polygons"]
        yield invoke(panel, "SubmitAsync", u"进入平面拓扑")
        graph = read_field(panel, "topology")
        assert str(graph.ValueKind) == "Object", read_field(panel, "status").Text
        yield invoke(panel, "SelectDesign", graph, "central")
        yield invoke(panel, "GenerateFromTopology")
        result = maps(panel)[-1]
        assert result["rooms"] and result["polygons"] and 0 < result["footprint_area_m2"] < 554 and not result["comparison"]
        assert all(p[0] >= 104 and p[1] >= 204 for poly in result["polygons"] for p in poly["exterior"])
        plan = read_field(panel, "plan")
        parts = plan.GetType().GetProperty("Parts", flags).GetValue(plan)
        assert any(part.GetType().GetProperty("Group").GetValue(part) == u"生成外轮廓" for part in parts)
        assert maps(panel)[:1] == first and len(maps(panel)) == 4
        yield invoke(panel, "AcceptSiteLine", doc, ring([(99,199),(141,199),(141,231),(99,231),(99,199)]), True)
        rejected = maps(panel)[-1]
        assert rejected["pending_line"] and rejected["setback"] == result["setback"]
        assert rejected["polygons"] == result["polygons"]
        restored = Activator.CreateInstance(panel_type)
        try:
            restored.RestoreLivePanel(panel, "")
            assert maps(restored) == maps(panel)
        finally:
            restored.Dispose()
        File.WriteAllText(log, "PASS: land-only layout, reselect/compare, topology handoff, setback layout, persistent world XY maps. Area %.2f m2" % result["footprint_area_m2"])

    actions = steps()
    task = [next(actions)]
    deadline = DateTime.UtcNow.AddMinutes(4)
    def idle(sender, event):
        try:
            if not task[0].IsCompleted and DateTime.UtcNow < deadline:
                return
            assert task[0].IsCompleted, "timeout"
            task[0].GetAwaiter().GetResult()
            task[0] = next(actions)
            return
        except StopIteration:
            pass
        except Exception:
            File.WriteAllText(log, "FAIL: " + traceback.format_exc())
        Rhino.RhinoApp.Idle -= idle
        form.Close()
        panel.Dispose()
        doc.Modified = False
        Rhino.RhinoApp.RunScript("_-Exit", False)
    Rhino.RhinoApp.Idle += idle


try:
    File.WriteAllText(log, "Starting Rhino site map smoke")
    exercise()
except Exception:
    File.WriteAllText(log, "FAIL: " + traceback.format_exc())
