# -*- coding: utf-8 -*-
"""Offline Rhino smoke test for the boundary card's position after restoring a panel."""
import os
import traceback

import clr
import Rhino
from System import Activator, Array, Object, UInt32
from System.IO import File
from System.Reflection import Assembly, BindingFlags

clr.AddReference("System.Text.Json")
from System.Text.Json import JsonDocument, JsonDocumentOptions

flags = BindingFlags.Instance | BindingFlags.NonPublic


def field(owner, name):
    return owner.GetType().GetField(name, flags).GetValue(owner)


def invoke(owner, name, *args):
    return owner.GetType().GetMethod(name, flags).Invoke(owner, Array[Object](args))


def order(panel):
    boundary = field(panel, "pendingBoundaryCard")
    return [
        "boundary" if item.Control == boundary else item.Control.GetType().Name
        for item in field(field(panel, "chat"), "messages").Items
    ]


def restore_snapshot(panel_type, snapshot):
    panel = Activator.CreateInstance(panel_type)
    try:
        invoke(panel, "RestoreConversationSnapshot", snapshot, True)
        return order(panel), panel.CaptureLiveSession()["boundary"]
    finally:
        panel.Dispose()


def run():
    doc = Rhino.RhinoDoc.ActiveDoc
    assert doc and not doc.Path and not doc.Objects.Count, "expected an empty test document"
    assembly = Assembly.LoadFile(os.environ["BOUNDARY_ORDER_RHP"])
    panel_type = assembly.GetType("OutpatientRhino.OutpatientPanel", True)
    boundary_type = assembly.GetType("OutpatientRhino.BoundarySelection", True)
    source = Activator.CreateInstance(panel_type)
    restored = Activator.CreateInstance(panel_type)
    try:
        chat = field(source, "chat")
        invoke(chat, "RestoreMessage", u"请读取建筑边界。", True)
        ring = JsonDocument.Parse('{"boundary":[[0,0],[18,0],[18,30],[0,30],[0,0]]}', JsonDocumentOptions())
        try:
            boundary = boundary_type.GetMethod("FromRing", BindingFlags.Static | BindingFlags.NonPublic).Invoke(
                None, Array[Object]([doc, ring.RootElement]))
        finally:
            ring.Dispose()
        invoke(source, "SetBoundary", boundary, True, None, False)
        invoke(chat, "RestoreMessage", u"已读取边界尺寸。", False)
        invoke(chat, "Explain", u"模拟后续模型连接中断。")
        expected = ["StackLayout", "boundary", "MarkdownReply", "Label"]
        assert order(source) == expected, order(source)

        restored.RestoreLivePanel(source, "")
        assert order(restored) == expected, "restored rows: %r" % order(restored)
        assert restored.CaptureLiveSession()["boundary"]["Area"] == 540

        snapshot = source.CaptureLiveSession()
        restored_order, saved_boundary = restore_snapshot(panel_type, snapshot)
        assert restored_order == expected and saved_boundary["Area"] == 540

        snapshot["boundary"]["Document"] = UInt32(0)
        restored_order, saved_boundary = restore_snapshot(panel_type, snapshot)
        assert restored_order == ["StackLayout", "MarkdownReply", "Label"] and saved_boundary is None

        legacy = source.CaptureLiveSession()
        rows = legacy["transcript"]
        legacy["transcript"] = Array[rows.GetType().GetElementType()]([row for row in rows if row["kind"] != "boundary"])
        restored_order, saved_boundary = restore_snapshot(panel_type, legacy)
        assert restored_order == ["StackLayout", "MarkdownReply", "Label", "boundary"] and saved_boundary["Area"] == 540
    finally:
        restored.Dispose()
        source.Dispose()


try:
    run()
    result = "PASS: boundary card order, history snapshot, stale boundary, and legacy snapshot fallback."
except Exception:
    result = "FAIL: " + traceback.format_exc()
File.WriteAllText(os.environ["BOUNDARY_ORDER_RESULT"], result)
