# -*- coding: utf-8 -*-
"""Inspect the JSON received by an isolated Python process from a real Rhino panel."""
import json
import os
import sys
import traceback

import Rhino
import clr
from System import Activator, Array, DateTime, Guid, Object, UInt32
from System.IO import File
from System.Threading.Tasks import Task
from System.Reflection import Assembly, BindingFlags

clr.AddReference("System.Text.Json")
from System.Text.Json import JsonDocument, JsonDocumentOptions

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field, write_field

work = os.environ["MEDIPLAN_DOCUMENT_TEST"]
result_file = os.path.join(work, "result.txt")


def element(value):
    with JsonDocument.Parse(json.dumps(value), JsonDocumentOptions()) as doc:
        return doc.RootElement.Clone()


def call(panel, method, *args):
    return panel.GetType().GetMethod(method, BindingFlags.Instance | BindingFlags.NonPublic).Invoke(panel, Array[Object](args))


def wire():
    with open(os.path.join(work, "requests.jsonl"), "rb") as stream:
        return [json.loads(line.decode("utf8")) for line in stream]


def assert_floor(req):
    assert req["floor"]["source"]["sha256"] == "source-A"
    assert req["topology"]["checksum"] == req["confirmed_topology"] == "A-r2"
    assert req["task_state"]["project_goal"] == "project-A" and req["analysis"]["marker"] == "A-reading"
    assert req["case_report"]["marker"] == "A-case"


def assert_isolated(req):
    for key in ("floor", "topology", "confirmed_topology", "selected_scheme", "report", "research",
                "case_report", "program", "pending_decision", "analysis", "boundary", "site_redline"):
        assert not req.get(key), (key, req.get(key))
    assert not req["has_topology"] and not req["program_confirmed"]
    assert "project-A" not in json.dumps(req) and "A-r2" not in json.dumps(req)


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count
    a = os.path.join(work, "A.3dm")
    assert Rhino.RhinoApp.RunScript('_-SaveAs "' + a + '"', False)
    assert os.path.isfile(a)
    panel_type = Assembly.LoadFile(os.environ["MEDIPLAN_DOCUMENT_RHP"]).GetType("OutpatientRhino.OutpatientPanel", True)
    panel = Activator.CreateInstance(panel_type)
    restored = Activator.CreateInstance(panel_type)
    owned = [panel, restored]
    trace = []
    history = None

    def steps():
        call(panel, "StartConversation", "A-history")
        call(read_field(panel, "chat"), "RestoreMessage", "synthetic history A", True)
        history = read_field(panel, "activeChat")
        write_field(panel, "floorDraft", element(dict(source=dict(sha256="source-A"), site={}, spaces=[])))
        write_field(panel, "floorDocument", UInt32(doc.RuntimeSerialNumber))
        write_field(panel, "topology", element(dict(schema_version="space_topology.v1", scope="floor",
                                                   revision=2, checksum="A-r2", status="awaiting_review")))
        write_field(panel, "confirmedTopology", "A-r2")
        write_field(panel, "topologyInput", element(dict(schema_version="floor_topology_input.v1", checksum="A-packet")))
        write_field(panel, "taskState", element(dict(project_goal="project-A")))
        write_field(panel, "caseReport", element(dict(marker="A-case")))
        write_field(panel, "briefFindings", element(dict(marker="A-reading")))
        read_field(panel, "useAdvice").Checked = True
        call(panel, "GoHome")
        call(panel, "OpenConversation", history)
        assert panel.CaptureLiveSession()["useAdvice"]
        yield call(panel, "SubmitAsync", "A-one")
        assert_floor(wire()[-1]["request"])
        trace.append("same document navigation")
        restored.RestoreLivePanel(panel, "")
        yield call(restored, "SubmitAsync", "A-hot")
        assert_floor(wire()[-1]["request"])
        assert restored.CaptureLiveSession()["useAdvice"]
        assert restored.CaptureLiveSession()["topologyInput"].GetProperty("checksum").GetString() == "A-packet"
        trace.append("hot reload")
        # Use the actual close-capture and reopen-consumer entry points as used by a discarded registered panel.
        reopened = Activator.CreateInstance(panel_type)
        owned.append(reopened)
        call(reopened, "RestoreConversationSnapshot", call(restored, "CapturePanelState", True), True)
        yield call(reopened, "SubmitAsync", "A-reopened")
        assert_floor(wire()[-1]["request"])
        trace.append("registered panel close/reopen state")
        assert Rhino.RhinoApp.RunScript("_-New _None", False)
        call(reopened, "OpenConversation", history)
        assert any(row["kind"] == "user" for row in reopened.CaptureLiveSession()["transcript"])
        yield call(reopened, "SubmitAsync", "B-read")
        assert_isolated(wire()[-1]["request"])
        assert not Rhino.RhinoDoc.ActiveDoc.Objects.Count
        trace.append("distinct document history is read only")
        assert Rhino.RhinoApp.RunScript('_-Open "' + a + '"', False)
        yield call(reopened, "SubmitAsync", "A-return")
        assert_floor(wire()[-1]["request"])
        assert reopened.CaptureLiveSession()["useAdvice"]
        trace.append("A-B-A saved 3dm")
        pending = call(reopened, "SubmitAsync", "wait-switch")
        assert reopened.HasActiveRequest
        assert Rhino.RhinoApp.RunScript("_-New _None", False)
        yield pending
        yield call(reopened, "SubmitAsync", "after-switch")
        assert_isolated(wire()[-1]["request"])
        assert not reopened.HasActiveRequest
        trace.append("active request cancelled during document switch")
        # The startup RHP owns the registered shell. Mount the development panel as
        # LiveHost does, then use the native close/reopen events on this isolated process.
        assert Rhino.RhinoApp.RunScript("_OutpatientPlanner", False)
        panel_id = Guid("1d710de3-fcb6-478b-9b95-69231350ee79")
        shell = Rhino.UI.Panels.GetPanel(panel_id, Rhino.RhinoDoc.ActiveDoc)
        assert shell is not None
        shell.Content = reopened
        read_field(reopened, "composer").Text = "native reopen draft"
        call(reopened, "ClosePanel")
        assert reopened.Parent is None
        Rhino.UI.Panels.OpenPanel(panel_id)
        timeout = DateTime.UtcNow.AddSeconds(15)
        while reopened.Parent is None and DateTime.UtcNow < timeout:
            yield Task.Delay(100)
        assert reopened.Parent is not None, "Native panel did not reattach after Panels.OpenPanel"
        assert read_field(reopened, "composer").Text == "native reopen draft"
        yield call(reopened, "SubmitAsync", "native-reopened")
        assert_isolated(wire()[-1]["request"])
        trace.append("native close and reopen")

    sequence = steps()
    state = dict(task=next(sequence))
    deadline = DateTime.UtcNow.AddMinutes(3)

    def advance(sender, args):
        try:
            if not state["task"].IsCompleted:
                assert DateTime.UtcNow < deadline, "Rhino document validation timed out"
                return
            state["task"].GetAwaiter().GetResult()
            state["task"] = next(sequence)
            return
        except StopIteration:
            result = "PASS: " + ", ".join(trace)
        except Exception:
            result = "FAIL after " + ", ".join(trace) + ": " + traceback.format_exc()
        Rhino.RhinoApp.Idle -= advance
        File.WriteAllText(result_file, result)
        for view in owned:
            view.Dispose()
        Rhino.RhinoApp.RunScript("_-Exit", False)

    Rhino.RhinoApp.Idle += advance


try:
    run()
except Exception:
    File.WriteAllText(result_file, "FAIL: " + traceback.format_exc())
    Rhino.RhinoApp.RunScript("_-Exit", False)
