# -*- coding: utf-8 -*-
"""Disposable Rhino. MEDIPLAN_FLOOR_CHECK contains synthetic floor.json and approved.json."""
import json
import os
import sys
import traceback

import clr
import Rhino

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from session_inspection import read_field

clr.AddReference("Eto")
from Eto.Forms import Form
from System import Activator, Array, DateTime, Object
from System.IO import File
from System.Reflection import Assembly, BindingFlags


work = os.environ["MEDIPLAN_FLOOR_CHECK"]
log = os.path.join(work, "floor-result.txt")
doc = Rhino.RhinoDoc.ActiveDoc


def run():
    assert doc and not doc.Path and not doc.Objects.Count
    asm = Assembly.LoadFile(os.environ["TOPOLOGY_SMOKE_RHP"])
    panel = Activator.CreateInstance(asm.GetType("OutpatientRhino.OutpatientPanel", True))
    form = Form()
    form.Content = panel
    form.Show()

    def call(name, *args):
        method = panel.GetType().GetMethod(name, BindingFlags.Instance | BindingFlags.NonPublic)
        return method.Invoke(panel, Array[Object](args))

    def field(name):
        return read_field(panel, name)

    owned = []
    draft_dir = os.path.normcase(os.path.realpath(os.path.join(os.environ["LOCALAPPDATA"], "OutpatientRhino", "drafts")))
    existing = set(os.listdir(draft_dir)) if os.path.isdir(draft_dir) else set()

    def remember_copy(path):
        if (path and os.path.dirname(os.path.normcase(os.path.realpath(path))) == draft_dir
                and os.path.basename(path) not in existing and os.path.basename(path).startswith(u"首层需求-")):
            owned.append(path)

    def steps():
        external = os.path.join(work, "floor.json")
        original = File.ReadAllText(external)
        yield call("ResumeFloorAsync", external, doc)
        path = field("floorSavePath")
        assert path and path != external and File.Exists(path)
        remember_copy(path)
        yield call("ResumeFloorAsync", path, doc)
        assert field("floorSavePath") == path
        saved = File.ReadAllText(path)
        stamp = File.GetLastWriteTimeUtc(path)
        yield call("SubmitAsync", u"用已经有的资料，告诉我入口到候诊最值得核对哪一段。只核对。")
        assert File.ReadAllText(path) == saved and File.GetLastWriteTimeUtc(path) == stamp
        assert str(field("topology").ValueKind) == "Undefined"
        yield call("SubmitAsync", u"把药房移到二层，核对首层面积和患者去向，其他功能保留。")
        current_file = File.ReadAllText(path)
        updated = json.loads(current_file)
        assert field("floorSavePath") == path and File.ReadAllText(external) == original
        assert [s["id"] for s in updated["spaces"]] == ["M01", "M02"], (
            field("status").Text, [t["assistant"] for t in field("conversationHistory").ToArray()])
        assert updated["area_account"]["scheduled_net_m2"] == 96
        assert updated["site"] == json.loads(saved)["site"]
        routes = json.dumps(updated["route_tasks"], ensure_ascii=False)
        assert any(level in routes for level in (u"二层", u"二楼", "2F", "F2", "L2", u"2层"))
        yield call("SubmitAsync", u"探索平面拓扑")
        exploration = json.loads(field("topology").GetRawText())
        assert json.loads(field("topologyInput").GetRawText()) == updated
        assert "floor_packet" not in exploration
        assert {r["id"] for r in exploration["input"]["brief"]["rooms"]} == {"M01", "M02"}
        assert File.ReadAllText(path) == current_file
        # Simulate a second window changing only this test's working copy.
        changed = dict(updated, test_writer="other-window")
        current = File.ReadAllText(path).rstrip()
        assert current.endswith("}")
        File.WriteAllText(path, current[:-1] + u', "test_writer":"other-window"}')
        yield call("SubmitAsync", u"只把候诊面积改为四十平方米")
        assert json.loads(File.ReadAllText(path)) == changed
        yield call("SubmitAsync", u"探索平面拓扑")
        assert json.loads(field("topology").GetRawText())["checksum"] == exploration["checksum"]
        yield call("ResumeFloorAsync", os.path.join(work, "approved.json"), doc)
        remember_copy(field("floorSavePath"))
        yield call("FloorAction", "release", None)
        graph = json.loads(field("topology").GetRawText())
        packet = json.loads(field("topologyInput").GetRawText())
        assert packet["schema_version"] == "floor_topology_input.v1"
        assert graph["floor_packet"]["checksum"] == packet["checksum"] and graph["scope"] == "floor"
        assert not graph["handoff"] and str(field("report").ValueKind) == "Undefined"
        assert sum(n["kind"] == "room" for n in graph["nodes"]) == len(packet["space_instances"])
        File.WriteAllText(log, "PASS: read only, same file, 104 -> 96 m2, explored revised draft, external edit protected; %d floor instances, packet %s" %
                          (len(packet["space_instances"]), packet["checksum"]))

    sequence = steps()
    state = dict(task=next(sequence))
    deadline = DateTime.UtcNow.AddMinutes(7)

    def advance(sender, args):
        try:
            if not state["task"].IsCompleted:
                assert DateTime.UtcNow < deadline, "Rhino floor acceptance timed out"
                return
            state["task"].GetAwaiter().GetResult()
            state["task"] = next(sequence)
            return
        except StopIteration:
            pass
        except Exception:
            File.WriteAllText(log, "FAIL: " + traceback.format_exc())
        Rhino.RhinoApp.Idle -= advance
        for path in owned:
            if File.Exists(path):
                File.Delete(path)
        form.Close()
        panel.Dispose()
        Rhino.RhinoApp.RunScript("_-Exit", False)

    Rhino.RhinoApp.Idle += advance


try:
    run()
except Exception:
    File.WriteAllText(log, "FAIL: " + traceback.format_exc())
    if doc and not doc.Path and not doc.Modified:
        Rhino.RhinoApp.RunScript("_-Exit", False)
