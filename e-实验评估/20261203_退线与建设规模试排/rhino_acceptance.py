# -*- coding: utf-8 -*-
"""Exercise MediPlan's installed backend client in a disposable Rhino document."""
import io
import json
import os
import traceback
import clr
import Rhino
import scriptcontext as sc
from System import Action, Activator, Array, Object
from System.Reflection import Assembly, BindingFlags
from System.Threading import CancellationToken

clr.AddReference("System.Text.Json")
from System.Text.Json import JsonDocument, JsonDocumentOptions, JsonElement

CASE = os.environ["MEDIPLAN_SETBACK_CASE"]
STATE = {}


def read(name):
    with io.open(os.path.join(CASE, name), encoding="utf-8") as stream:
        return json.load(stream)


def invoke(operation, body):
    arg = JsonDocument.Parse(body, JsonDocumentOptions()).RootElement.Clone()
    method = STATE["method"]
    args = [operation, arg, False, STATE["progress"], getattr(CancellationToken, "None")]
    if len(method.GetParameters()) > len(args):
        args.append(os.path.dirname(os.path.dirname(CASE)))
    args.extend([None] * (len(method.GetParameters()) - len(args)))
    STATE["task"] = method.Invoke(STATE["client"], Array[Object](args))


def start():
    model = Rhino.FileIO.File3dm.Read(os.path.join(CASE, u"普通门诊首层草案.3dm"))
    try:
        if model.Settings.ModelUnitSystem != Rhino.UnitSystem.Meters:
            raise ValueError("Expected metres")
        limit, = [obj for obj in model.Objects if model.AllLayers.FindIndex(obj.Attributes.LayerIndex).Name == u"建筑退线"]
        ok, line = limit.Geometry.TryGetPolyline()
        if not ok or not line.IsClosed:
            raise ValueError("Expected a closed setback")
        STATE["ring"] = json.dumps([[p.X, p.Y] for p in line])
    finally:
        model.Dispose()
    flags = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance
    plugin = Assembly.LoadFile(os.environ["MEDIPLAN_SETBACK_PLUGIN"])
    client_type = plugin.GetType("OutpatientRhino.BackendClient", True)
    STATE.update(client=Activator.CreateInstance(client_type, True), method=client_type.GetMethod("InvokeAsync", flags),
                 progress=Action[JsonElement](lambda event: None), phase="draft")
    invoke("mediplan", u'{"message":"普通门诊首层250 m²，拟空间清单","building_setback":' + STATE["ring"] + '}')


def idle(sender, args):
    if Rhino.Commands.Command.InCommand():
        return
    try:
        if not STATE:
            start()
            return
        if not STATE["task"].IsCompleted:
            return
        result = STATE["task"].GetAwaiter().GetResult()
        if STATE["phase"] == "draft":
            program = result.GetProperty("artifacts").GetProperty("program").GetRawText()
            if json.loads(program) != read(u"空间清单.json"):
                raise ValueError("Native proposal differs from the reviewed program")
            STATE["phase"] = "run"
            invoke("run", '{"building_setback":' + STATE["ring"] + ',"program":' + program + '}')
            return
        report = json.loads(result.GetProperty("report").GetRawText())
        recorded = read(u"平面生成报告.json")
        if report["status"] != "completed" or report["layout"] != recorded["layout"]:
            raise ValueError("Native generation differs from the drawing")
        receipt = dict(rhino=str(Rhino.RhinoApp.Version), input_fields=["message", "building_setback"],
                       operations=["mediplan", "run"], matches_reviewed_program=True,
                       matches_written_layout=True, rooms=len(report["layout"]["rooms"]),
                       geometry_attempts=len(report["attempts"]))
        with open(os.path.join(CASE, u"Rhino插件链路核验.json"), "wb") as stream:
            stream.write(json.dumps(receipt, indent=2).encode("utf-8"))
    except Exception:
        with open(os.path.join(CASE, "rhino-pipe-error.txt"), "wb") as stream:
            stream.write(traceback.format_exc().encode("utf-8"))
    Rhino.RhinoApp.Idle -= idle
    Rhino.RhinoApp.RunScript("_-Exit _No", False)


sc.sticky["mediplan_setback_pipe"] = idle
Rhino.RhinoApp.Idle += idle
