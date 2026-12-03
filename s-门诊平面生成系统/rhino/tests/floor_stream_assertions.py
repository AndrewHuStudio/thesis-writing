# -*- coding: utf-8 -*-
"""Assertions shared with the end-to-end import/confirm/resume smoke test."""
from System.Windows.Controls import Button, Expander


def verify_stream_card(panel, form, stage, field, children, screenshot):
    from Eto.Drawing import Size
    host = field(panel, "floorCard").ControlObject
    view = next(node for node in children(host) if node.GetType().Name == "FloorReviewView")
    for width in (320, 540):
        form.ClientSize = Size(width, 880)
        form.ControlObject.UpdateLayout()
        assert width - 85 < view.ActualWidth <= width
        assert 60 < view.ActualHeight < 380, (width, view.ActualHeight)
        screenshot(panel.ControlObject, "%s-%d.png" % (stage, width), viewport=True)
    controls = list(children(view))
    assert all(not node.IsExpanded for node in controls if isinstance(node, Expander)), "Reference material must be collapsed by default"
    buttons = [node.Content for node in controls if isinstance(node, Button) and node.ActualHeight > 0]
    assert u"调整场地或空间配置" not in buttons
    if stage == "site":
        assert u"确认红线与进场点" in buttons
        assert u"检索规范条文" not in buttons and u"重选门诊主入口" not in buttons
    if stage == "cases":
        assert u"查找参考案例" in buttons and u"跳过案例" in buttons
        assert u"检索规范条文" not in buttons
    if stage == "standards":
        assert u"检索规范条文" in buttons and u"确认红线与进场点" not in buttons
