# -*- coding: utf-8 -*-
"""Run inside Rhino with the MediPlan panel open. Mutate only a separate test panel."""
import Rhino
import clr
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
from System import Activator, Array, Guid, IntPtr, Object
from System.Reflection import BindingFlags
from System.Windows import Point, SystemParameters
from Eto.Forms import Panel

FLAGS = BindingFlags.Instance | BindingFlags.NonPublic

def field(obj, name):
    return obj.GetType().GetField(name, FLAGS).GetValue(obj)

def call(obj, name, *args):
    return obj.GetType().GetMethod(name, FLAGS).Invoke(obj, Array[Object](args))

def verify_reply_teardown(chat_type):
    chat = Activator.CreateInstance(chat_type, True)
    host = Panel()
    host.DataContext = Object()
    host.Content = chat
    try:
        reply = call(chat, "AddMarkdownReply")
        call(chat, "DisposeRows")
        assert reply.IsDisposed and field(chat, "messages").Items.Count == 0
        host.Content = None
    finally:
        chat.Dispose()
        host.Dispose()

def run():
    panels = Rhino.UI.Panels.GetPanels(Guid("1d710de3-fcb6-478b-9b95-69231350ee79"), Rhino.RhinoDoc.ActiveDoc)
    registered = next(item for item in panels if item.ControlObject.IsVisible)
    panel = registered.Content if registered.Content.GetType().Name == "OutpatientPanel" else registered
    bar = field(panel, "caption")
    assert bar is not None, "Rhino caption is missing"
    expected_title = field(panel, "chatTitle") if field(panel, "activeChat") is not None else ""
    assert field(bar, "title").Text == expected_title
    previous = None
    content_y = panel.ControlObject.PointToScreen(Point()).Y
    for name in ["back", "pin", "more", "history", "create", "close"]:
        button = field(bar, name)
        assert button.Content.Width == button.Content.Height == 12, name
        assert button.Content.RenderTransform.Y == 1.6, name
        assert button.Template == field(bar, "back").Template, name
        top = button.PointToScreen(Point())
        bottom = button.PointToScreen(Point(0, button.ActualHeight))
        assert bottom.Y <= content_y + 1 and 0 < content_y - top.Y < 55, name
        assert previous is None or top.X > previous, name
        previous = top.X
    close = field(bar, "close")
    edge = panel.ControlObject.PointToScreen(Point(panel.ControlObject.ActualWidth, 0)).X
    assert abs(close.PointToScreen(Point(close.ActualWidth, 0)).X - edge) < 6, "close must follow Rhino's gear"
    if not SystemParameters.HighContrast:
        neutral = close.Content.Stroke.Color.ToString()
        assert neutral in ("#FF838489", "#FFC0C0C0")
        assert field(bar, "more").Content.Stroke.Color.ToString() == neutral
        active = field(panel, "pinnedByPanel") != IntPtr.Zero
        glyph = field(bar, "pin").Content
        assert glyph.Stroke.Color.ToString() == ("#FF000000" if active else neutral)
        assert glyph.Fill.Color.A == (255 if active else 0)
    sandbox = Activator.CreateInstance(panel.GetType())
    restored = None
    try:
        chat = field(sandbox, "chat")
        verify_reply_teardown(chat.GetType())
        for i in range(9):
            call(chat, "RestoreMessage", "question " + str(i), True)
            call(chat, "RestoreMessage", "answer " + str(i), False)
        first = field(sandbox, "activeChat")
        assert first and field(sandbox, "chatTitle") == "question 0"
        field(sandbox, "composer").Text = "draft one"
        call(sandbox, "GoHome")
        call(sandbox, "GoHome")
        assert field(sandbox, "activeChat") is None and field(sandbox, "archivedChats").Count == 1
        assert field(sandbox, "composer").Text == ""
        call(chat, "RestoreMessage", "second thread", True)
        second = field(sandbox, "activeChat")
        call(sandbox, "OpenConversation", first)
        assert field(sandbox, "composer").Text == "draft one"
        exported = call(sandbox, "ConversationMarkdown")
        for i in range(9):
            assert "question " + str(i) in exported and "answer " + str(i) in exported
        assert "second thread" not in exported
        restored = Activator.CreateInstance(panel.GetType())
        restored.RestoreLivePanel(sandbox, "")
        call(restored, "OpenConversation", second)
        assert field(restored, "chatTitle") == "second thread"
        assert "answer 0" not in call(restored, "ConversationMarkdown")
    finally:
        if restored is not None: restored.Dispose()
        sandbox.Dispose()

if __name__ == "__main__":
    run()
