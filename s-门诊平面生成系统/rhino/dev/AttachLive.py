"""Attach a development view to an already running older Rhino plug-in."""
import json
import os
import re
import Rhino
from System import AppDomain, Array, Guid, Object
from System.Diagnostics import Process
from System.Reflection import Assembly


def attach():
    plugin = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    live = os.path.join(plugin, "bin", "Live")
    with open(os.path.join(live, "watch.json"), "rb") as stream:
        request = json.loads(stream.read().decode("utf-8-sig"))
    if int(Process.GetCurrentProcess().Id) != request["rhino_pid"]:
        return
    build = request["build"]
    if not re.match(r"^[a-f0-9]{32}$", build):
        raise ValueError("Invalid development build id")
    if Rhino.UI.Panels.GetPanel(Guid("1d710de3-fcb6-478b-9b95-69231350ee79"), Rhino.RhinoDoc.ActiveDoc) is None:
        Rhino.RhinoApp.RunScript("_OutpatientPlanner", False)
    if AppDomain.CurrentDomain.GetData("OutpatientRhino.Live.Host") is None:
        assembly = Assembly.LoadFile(os.path.join(live, build, "OutpatientRhino.rhp"))
        bridge = assembly.GetType("OutpatientRhino.LiveHost", True)
        bridge.GetMethod("Listen").Invoke(None, Array[Object]([os.path.dirname(os.path.dirname(plugin))]))
    Rhino.UI.Panels.OpenPanel(Guid("1d710de3-fcb6-478b-9b95-69231350ee79"))


attach()
