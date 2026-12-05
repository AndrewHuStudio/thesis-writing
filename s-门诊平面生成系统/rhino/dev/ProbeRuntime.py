# -*- coding: utf-8 -*-
"""Run the mounted panel's read-only room dictionary request inside the addressed Rhino."""
import json
import os
import traceback
import clr
import Rhino

clr.AddReference("System.Text.Json")
from System import Action, AppDomain, Array, DateTime, Guid, Object
from System.Diagnostics import Process
from System.IO import Directory, File
from System.Reflection import BindingFlags
from System.Text.Json import JsonElement
from System.Threading import CancellationTokenSource

pid = Process.GetCurrentProcess().Id
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out = os.path.join(root, "bin", "Live", "probes", str(pid), Guid.NewGuid().ToString("N"))
Directory.CreateDirectory(out)
flags = BindingFlags.Instance | BindingFlags.NonPublic


def probe():
    doc = Rhino.RhinoDoc.ActiveDoc
    panel = Rhino.UI.Panels.GetPanel(Guid("1d710de3-fcb6-478b-9b95-69231350ee79"), doc)
    bridge = AppDomain.CurrentDomain.GetData("OutpatientRhino.Live.Host")
    if bridge:
        mounted = bridge.GetType().GetField("mounted", flags).GetValue(bridge)
        if mounted: panel = mounted
    if not panel or panel.HasActiveRequest:
        raise RuntimeError("No idle MediPlan panel in this process")
    assembly = panel.GetType().Assembly
    client = panel.GetType().GetField("backend", flags).GetValue(panel)
    timer = CancellationTokenSource(20000)
    state = dict(pid=int(pid), timestamp=DateTime.UtcNow.ToString("o"), document=int(doc.RuntimeSerialNumber),
                 version=str(assembly.GetName().Version), assembly=str(assembly.Location),
                 build=str(assembly.ManifestModule.ModuleVersionId), result="checking")
    save(state)
    task = client.GetType().GetMethod("InvokeAsync", flags).Invoke(client, Array[Object]([
        "room_types", Object(), False, Action[JsonElement](lambda event: None), timer.Token, None, out, None]))

    def finished(sender, args):
        if not task.IsCompleted and not timer.IsCancellationRequested: return
        Rhino.RhinoApp.Idle -= finished
        try:
            if not task.IsCompleted: raise RuntimeError("Runtime probe timed out")
            reply = task.GetAwaiter().GetResult()
            state.update(room_types=len(json.loads(reply.GetRawText())["room_types"]), result="returned")
        except Exception:
            state.update(result="failed", error=traceback.format_exc())
        finally:
            timer.Dispose()
            save(state)

    Rhino.RhinoApp.Idle += finished


def save(state):
    File.WriteAllText(os.path.join(out, "panel.json"), json.dumps(state, ensure_ascii=True, default=str))


try:
    probe()
except Exception:
    save(dict(pid=int(pid), result="failed", error=traceback.format_exc()))
