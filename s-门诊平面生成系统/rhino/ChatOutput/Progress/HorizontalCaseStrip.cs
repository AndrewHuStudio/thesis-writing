using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace OutpatientRhino;

internal class HorizontalCaseStrip : ScrollViewer
{
    private Point? dragStart;
    private double dragOffset;

    internal HorizontalCaseStrip()
    {
        HorizontalScrollBarVisibility = ScrollBarVisibility.Hidden;
        VerticalScrollBarVisibility = ScrollBarVisibility.Disabled;
        PanningMode = PanningMode.HorizontalOnly;
        Focusable = true;
    }

    protected override void OnScrollChanged(ScrollChangedEventArgs e)
    {
        base.OnScrollChanged(e);
        if (e.OriginalSource != this || GetTemplateChild("PART_ScrollContentPresenter") is not ScrollContentPresenter viewport)
            return;
        var depth = Math.Min(24, ViewportWidth / 3);
        var remaining = ScrollableWidth - HorizontalOffset;
        if (remaining < 1 || depth <= 0 || SystemParameters.HighContrast)
        {
            viewport.OpacityMask = null;
            return;
        }
        // Reveal the chat background at the edge while there is more content to the right.
        var start = new Point(ViewportWidth - depth, 0);
        if (viewport.OpacityMask is LinearGradientBrush current && current.StartPoint == start) return;
        var fade = new LinearGradientBrush(Colors.Black, Colors.Transparent, start, new Point(ViewportWidth, 0))
        {
            MappingMode = BrushMappingMode.Absolute
        };
        fade.Freeze();
        viewport.OpacityMask = fade;
    }

    protected override void OnPreviewMouseLeftButtonDown(MouseButtonEventArgs e)
    {
        base.OnPreviewMouseLeftButtonDown(e);
        if (ScrollableWidth <= 0 || e.StylusDevice != null) return;
        dragStart = e.GetPosition(this);
        dragOffset = HorizontalOffset;
    }

    protected override void OnPreviewMouseMove(MouseEventArgs e)
    {
        base.OnPreviewMouseMove(e);
        if (dragStart is not { } start || e.LeftButton != MouseButtonState.Pressed) return;
        var distance = start.X - e.GetPosition(this).X;
        if (!IsMouseCaptured && (Math.Abs(distance) < SystemParameters.MinimumHorizontalDragDistance || !CaptureMouse())) return;
        ScrollToHorizontalOffset(dragOffset + distance);
        e.Handled = true;
    }

    protected override void OnPreviewMouseLeftButtonUp(MouseButtonEventArgs e)
    {
        base.OnPreviewMouseLeftButtonUp(e);
        dragStart = null;
        if (!IsMouseCaptured) return;
        ReleaseMouseCapture();
        e.Handled = true;
    }

    protected override void OnMouseLeave(MouseEventArgs e)
    {
        base.OnMouseLeave(e);
        if (!IsMouseCaptured) dragStart = null;
    }

    protected override void OnLostMouseCapture(MouseEventArgs e)
    {
        base.OnLostMouseCapture(e);
        if (e.OriginalSource == this) dragStart = null;
    }

    protected override void OnPreviewMouseWheel(MouseWheelEventArgs e)
    {
        base.OnPreviewMouseWheel(e);
        if (Keyboard.Modifiers != ModifierKeys.Shift || ScrollableWidth <= 0) return;
        ScrollToHorizontalOffset(HorizontalOffset - e.Delta * .6);
        e.Handled = true;
    }
}
