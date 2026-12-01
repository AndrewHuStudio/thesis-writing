"""Run only in a disposable empty Rhino document via the explicit OUTPATIENT_LIVE_TEST directory."""
import os
import traceback
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import generate_example, read_field
import Rhino
from System import DateTime, Environment, Guid
from System.Diagnostics import Process
from System.Reflection import BindingFlags


def main():
    work = Environment.GetEnvironmentVariable("OUTPATIENT_LIVE_TEST")
    if not work:
        raise Exception("This test requires a dedicated Rhino session")
    output = os.path.join(work, "live-test.log")
    def log(line):
        with open(output, "a") as sink:
            sink.write(line + "\n")
    def field(panel, name):
        return read_field(panel, name)

    doc = Rhino.RhinoDoc.ActiveDoc
    if doc is None or doc.Objects.Count != 0 or doc.Path:
        raise Exception("Expected an empty disposable document")
    serial = int(doc.RuntimeSerialNumber)
    pid = int(Process.GetCurrentProcess().Id)
    sentinel = doc.Objects.AddPoint(Rhino.Geometry.Point3d.Origin)
    panel_id = Guid("1d710de3-fcb6-478b-9b95-69231350ee79")
    Rhino.RhinoApp.RunScript("_OutpatientPlanner", False)
    state = {"first": None, "started": DateTime.UtcNow}

    def tick(sender, args):
        try:
            if (DateTime.UtcNow - state["started"]).TotalMinutes > 5:
                raise Exception("Timed out waiting for live reload")
            shell = Rhino.UI.Panels.GetPanel(panel_id, doc)
            if shell is None or shell.Content is None: return
            panel = shell.Content
            assembly = panel.GetType().Assembly
            if panel.GetType().FullName != "OutpatientRhino.OutpatientPanel": return
            build = os.path.basename(os.path.dirname(assembly.Location))
            if state["first"] is None:
                field(panel, "composer").Text = "live-reload draft"
                state.update(first=build, task=generate_example(panel))
                log("first view " + build)
                return
            if not state["task"].IsCompleted: return
            state["task"].GetAwaiter().GetResult()
            if "ready" not in state:
                if field(panel, "plan") is None: raise Exception("Failed to create local test preview")
                state["ready"] = True
                log("READY pid={0} doc={1} build={2}".format(pid, serial, build))
                return
            if build == state["first"]: return
            if int(Rhino.RhinoDoc.ActiveDoc.RuntimeSerialNumber) != serial or doc.Objects.FindId(sentinel) is None:
                raise Exception("Document or existing geometry changed")
            if field(panel, "composer").Text != "live-reload draft" or field(panel, "plan") is None:
                raise Exception("Draft or selected preview did not survive the swap")
            if int(doc.Objects.Count) != 1:
                raise Exception("Refreshing wrote geometry into the document")
            tag = next((a.Value for a in assembly.GetCustomAttributes(False)
                        if a.GetType().Name == "AssemblyMetadataAttribute" and a.Key == "OutpatientReloadTest"), "")
            if tag and state.get("tag") != tag:
                state["tag"] = tag
                log("PASS {0} pid={1} doc={2} objects=1 draft=preserved preview=preserved".format(tag, pid, serial))
            if tag == "second":
                doc.Objects.Delete(sentinel, True)
                Rhino.RhinoApp.Idle -= tick
                log("DONE")
        except Exception:
            Rhino.RhinoApp.Idle -= tick
            log("FAIL " + traceback.format_exc())
    Rhino.RhinoApp.Idle += tick


main()
