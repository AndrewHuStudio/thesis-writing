# -*- coding: utf-8 -*-
"""Round-trip actual Rhino sessions, in a disposable /new process, optionally loading an unregistered development build."""
import json
import os
import sys
import traceback

import Rhino
from System import Activator, Array, DateTime, Guid, Object
from System.IO import File
from System.Reflection import Assembly, BindingFlags
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field


def invoke(owner, name, *args):
    flags = BindingFlags.Instance | BindingFlags.NonPublic
    return owner.GetType().GetMethod(name, flags).Invoke(owner, Array[Object](args))


def complete(task):
    deadline = DateTime.UtcNow.AddMinutes(2)
    while not task.IsCompleted and DateTime.UtcNow < deadline:
        Rhino.RhinoApp.Wait()
    assert task.IsCompleted, "Backend request timed out"
    task.GetAwaiter().GetResult()


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count
    development_build = os.environ.get("MEDIPLAN_SNAPSHOT_RHP")
    if development_build:
        current_type = Assembly.LoadFile(development_build).GetType("OutpatientRhino.OutpatientPanel", True)
    else:
        assert Rhino.RhinoApp.RunScript("_OutpatientPlanner", False)
        registered = Rhino.UI.Panels.GetPanel(Guid("1d710de3-fcb6-478b-9b95-69231350ee79"), doc)
        current_type = registered.GetType()
    old_file = os.path.join(os.path.dirname(os.path.dirname(current_type.Assembly.Location)),
                            "Host-0.5.7", "OutpatientRhino.rhp")
    old_type = Assembly.LoadFile(old_file).GetType("OutpatientRhino.OutpatientPanel", True)
    for source_type in (old_type, current_type):
        source = Activator.CreateInstance(source_type)
        restored = Activator.CreateInstance(current_type)
        try:
            invoke(source, "LoadExample", True)
            complete(invoke(source, "GeneratePlansAsync", False, True, False))
            report = read_field(source, "report")
            assert json.loads(report.GetRawText())["status"] == "completed"
            read_field(source, "composer").Text = u"待编辑的清单"
            restored.RestoreLivePanel(source, "")
            data = restored.CaptureLiveSession()
            assert data["composerText"] == u"待编辑的清单"
            assert data["report"].GetRawText() == report.GetRawText()
            assert data["selectedScheme"].GetRawText() == read_field(source, "selectedScheme").GetRawText()
            assert data["confirmed"] and not data["written"] and not doc.Objects.Count
            assert read_field(restored, "plan") is not None
            assert any(row["kind"] == "resultRun" for row in data["transcript"])
        finally:
            restored.Dispose()
            source.Dispose()

    fixture = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                           "backend", "examples", u"片区综合医院_首层需求草稿.json")
    panel = Activator.CreateInstance(current_type)
    restored = Activator.CreateInstance(current_type)
    draft_dir = os.path.normcase(os.path.realpath(os.path.join(os.environ["LOCALAPPDATA"], "OutpatientRhino", "drafts")))
    existing = set(os.listdir(draft_dir)) if os.path.isdir(draft_dir) else set()
    try:
        complete(invoke(panel, "ResumeFloorAsync", fixture, doc))
        draft = read_field(panel, "floorDraft").GetRawText()
        restored.RestoreLivePanel(panel, "")
        data = restored.CaptureLiveSession()
        assert data["floorDraft"].GetRawText() == draft
        assert data["floorDocument"] == doc.RuntimeSerialNumber
        assert data["floorSavePath"] == read_field(panel, "floorSavePath")
        assert len([row for row in data["transcript"] if row["kind"] == "requirements"]) == 1
        assert not doc.Objects.Count
    finally:
        path = read_field(panel, "floorSavePath")
        restored.Dispose()
        panel.Dispose()
        if (path and os.path.isfile(path) and os.path.dirname(os.path.normcase(os.path.realpath(path))) == draft_dir
                and os.path.basename(path) not in existing and os.path.basename(path).startswith(u"首层需求-")):
            File.Delete(path)

    pending = Activator.CreateInstance(current_type)
    try:
        invoke(pending, "LoadExample", True)
        task = invoke(pending, "GeneratePlansAsync", False, True, False)
        assert pending.HasActiveRequest
        read_field(pending, "running").Cancel()
        complete(task)
        assert not pending.HasActiveRequest and str(read_field(pending, "report").ValueKind) == "Undefined"
        serial = doc.RuntimeSerialNumber
        task = invoke(pending, "GeneratePlansAsync", False, True, False)
        assert pending.HasActiveRequest
        assert Rhino.RhinoApp.RunScript("_-New _None", False)
        assert Rhino.RhinoDoc.ActiveDoc.RuntimeSerialNumber != serial
        complete(task)
        assert str(read_field(pending, "report").ValueKind) == "Undefined"
        assert u"切换" in read_field(pending, "status").Text
        assert not Rhino.RhinoDoc.ActiveDoc.Objects.Count
    finally:
        pending.Dispose()


try:
    run()
    result = "PASS: previous and current previews, selected scheme, editor text, floor draft, cancellation and document switch."
except Exception:
    result = "FAIL: " + traceback.format_exc()
File.WriteAllText(os.path.join(os.environ["MEDIPLAN_TEST_DIR"], "result.txt"), result)
Rhino.RhinoApp.RunScript("_-Exit", False)
