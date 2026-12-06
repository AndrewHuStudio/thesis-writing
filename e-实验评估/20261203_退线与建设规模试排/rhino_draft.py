# -*- coding: utf-8 -*-
"""Write through the installed MediPlan RhinoPlan and measure the saved drawing."""
import io
import hashlib
import json
import os
import traceback

import clr
import Rhino
import scriptcontext as sc
from System import Array, Object
from System.Drawing import Color
from System.Reflection import Assembly, BindingFlags

CASE = os.environ["MEDIPLAN_SETBACK_CASE"]


def write_plan():
    from Rhino.DocObjects import Layer, ObjectAttributes
    from Rhino.Geometry import Point3d
    clr.AddReference("System.Text.Json")
    from System.Text.Json import JsonDocument, JsonDocumentOptions

    def element(text):
        return JsonDocument.Parse(text, JsonDocumentOptions()).RootElement.Clone()

    doc = sc.doc
    path = os.path.join(CASE, u"普通门诊首层草案.3dm")
    if os.environ.get("MEDIPLAN_REREAD") == "1":
        return measure_file(path, os.environ["MEDIPLAN_SETBACK_PLUGIN"])
    if doc.Path or doc.Objects.Count or os.path.exists(path):
        raise ValueError("Expected a blank document and a new output path")
    doc.AdjustModelUnitSystem(Rhino.UnitSystem.Meters, False)
    with io.open(os.path.join(CASE, u"场地与规模.json"), encoding="utf-8") as stream:
        ring = json.load(stream)["building_setback"]
    with io.open(os.path.join(CASE, u"平面生成报告.json"), encoding="utf-8") as stream:
        report = element(stream.read())
    plugin = os.environ["MEDIPLAN_SETBACK_PLUGIN"]
    assembly = Assembly.LoadFile(plugin)
    flags = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static
    frame = assembly.GetType("OutpatientRhino.BoundarySelection", True).GetMethod("FromRing", flags)
    selected = frame.Invoke(None, Array[Object]([doc, element(json.dumps(dict(boundary=ring)))]))
    plan_type = assembly.GetType("OutpatientRhino.RhinoPlan", True)
    plan = plan_type.GetConstructors(flags)[0].Invoke(Array[Object]([selected, report]))
    plan_type.GetMethod("Write", flags).Invoke(plan, Array[Object]([doc]))
    layer = Layer()
    layer.Name = u"建筑退线"
    layer.Color = Color.RoyalBlue
    attr = ObjectAttributes()
    attr.LayerIndex = doc.Layers.Add(layer)
    attr.Name = u"蓝色建筑退线"
    doc.Objects.AddPolyline(Array[Point3d]([Point3d(x, y, 0) for x, y in ring]), attr)
    Rhino.RhinoApp.RunScript("_SetView _World _Top", False)
    if not doc.Views.ActiveView.Maximized:
        doc.Views.ActiveView.Maximized = True
    Rhino.RhinoApp.RunScript("_Zoom _Extents", False)
    if not doc.Write3dmFile(path, Rhino.FileIO.FileWriteOptions()):
        raise IOError("Rhino failed to save")
    measure_file(path, plugin)


def measure_file(path, plugin):
    saved = Rhino.FileIO.File3dm.Read(path)
    try:
        records = []
        for obj in saved.Objects:
            layer_name = saved.AllLayers.FindIndex(obj.Attributes.LayerIndex).Name
            role = {u"房间": "room", u"门洞": "door", u"走廊": "corridor", u"建筑退线": "setback"}.get(layer_name)
            if not role:
                continue
            ok, line = obj.Geometry.TryGetPolyline()
            if not ok:
                raise ValueError("Expected polyline geometry")
            records.append(dict(layer=role, room_id=obj.Attributes.GetUserString("OutpatientRoomId"),
                                points=[[p.X, p.Y] for p in line]))
        with open(plugin, "rb") as stream:
            plugin_hash = hashlib.sha256(stream.read()).hexdigest()
        data = dict(units=str(saved.Settings.ModelUnitSystem), rhino=str(Rhino.RhinoApp.Version),
                    plugin_sha256=plugin_hash, objects=records)
        encoded = json.dumps(data, ensure_ascii=True, indent=2).encode("utf-8")
        with open(os.path.join(CASE, u"Rhino回读.json"), "wb") as stream:
            stream.write(encoded)
    finally:
        saved.Dispose()


def idle(sender, args):
    if Rhino.Commands.Command.InCommand():
        return
    Rhino.RhinoApp.Idle -= idle
    try:
        write_plan()
    except Exception:
        with open(os.path.join(CASE, "rhino-error.txt"), "wb") as stream:
            stream.write(traceback.format_exc().encode("utf-8"))
    finally:
        Rhino.RhinoApp.RunScript("_-Exit _No", False)


sc.sticky["mediplan_setback_write"] = idle
Rhino.RhinoApp.Idle += idle
