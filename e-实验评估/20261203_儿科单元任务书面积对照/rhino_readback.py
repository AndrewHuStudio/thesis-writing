# -*- coding: utf-8 -*-
"""Run in a new, blank Rhino 9 instance with MEDIPLAN_AREA_CASE and MEDIPLAN_AREA_PLUGIN."""
import io
import json
import os
import traceback

import clr
import Rhino
import scriptcontext as sc
from System import Array, Object
from System.Reflection import Assembly, BindingFlags


CASE = os.environ["MEDIPLAN_AREA_CASE"]


def load(name):
    with io.open(os.path.join(CASE, name), encoding="utf-8-sig") as stream:
        return json.load(stream)


def write_and_measure():
    doc = sc.doc
    path = os.path.join(CASE, u"儿科单元.3dm")
    if doc.Path or doc.Objects.Count or os.path.exists(path):
        raise ValueError("Expected an empty disposable document and a new output file")
    doc.AdjustModelUnitSystem(Rhino.UnitSystem.Meters, False)
    clr.AddReference("System.Text.Json")
    from System.Text.Json import JsonDocument, JsonDocumentOptions

    def element(value):
        return JsonDocument.Parse(json.dumps(value), JsonDocumentOptions()).RootElement.Clone()

    assembly = Assembly.LoadFile(os.environ["MEDIPLAN_AREA_PLUGIN"])
    flags = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static
    frame = assembly.GetType("OutpatientRhino.BoundarySelection", True).GetMethod("FromRing", flags)
    selected = frame.Invoke(None, Array[Object]([doc, element(load("input.json")["site"])]))
    plan_type = assembly.GetType("OutpatientRhino.RhinoPlan", True)
    plan = plan_type.GetConstructors(flags)[0].Invoke(Array[Object]([selected, element(load("report.json"))]))
    plan_type.GetMethod("Write", flags).Invoke(plan, Array[Object]([doc]))
    if not doc.Write3dmFile(path, Rhino.FileIO.FileWriteOptions()):
        raise IOError("Cannot save the Rhino plan")
    model = Rhino.FileIO.File3dm.Read(path)
    try:
        if model.Settings.ModelUnitSystem != Rhino.UnitSystem.Meters:
            raise ValueError("Unexpected 3dm units")
        areas, rings, doors = {}, {}, []
        for obj in model.Objects:
            layer = model.AllLayers.FindIndex(obj.Attributes.LayerIndex).Name
            if layer not in (u"房间", u"走廊", u"门洞"):
                continue
            curve = obj.Geometry
            ok, points = curve.TryGetPolyline()
            if not ok:
                raise ValueError("Expected a polyline")
            coords = [[p.X, p.Y] for p in points]
            if layer == u"门洞":
                doors.append(coords)
                continue
            rid = "@corridor" if layer == u"走廊" else obj.Attributes.GetUserString("OutpatientRoomId")
            if not rid or rid in rings or not curve.IsClosed:
                raise ValueError("Invalid room identity or perimeter")
            rings[rid] = coords
            if layer == u"房间":
                mass = Rhino.Geometry.AreaMassProperties.Compute(curve)
                areas[rid] = mass.Area
                mass.Dispose()
        result = dict(rhino=str(Rhino.RhinoApp.Version), units=str(model.Settings.ModelUnitSystem),
                      room_areas_m2=areas, rings=rings, door_curves=doors)
    finally:
        model.Dispose()
    with open(os.path.join(CASE, "readback.json"), "wb") as stream:
        stream.write(json.dumps(result, ensure_ascii=True, indent=2).encode("utf-8"))


def when_idle(sender, args):
    if Rhino.Commands.Command.InCommand():
        return
    Rhino.RhinoApp.Idle -= when_idle
    try:
        write_and_measure()
    except Exception:
        with open(os.path.join(CASE, "rhino-error.txt"), "wb") as stream:
            stream.write(traceback.format_exc().encode("utf-8"))
    finally:
        Rhino.RhinoApp.RunScript("_-Exit _No", False)


sc.sticky["mediplan_area_readback"] = when_idle
Rhino.RhinoApp.Idle += when_idle
