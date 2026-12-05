using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Microsoft.Web.WebView2.Wpf;

namespace OutpatientRhino;

// Rhino's bundled WebView2 hosts a child HWND. Clip that window to the WPF
// transcript viewport as the card moves; ClipToBounds alone only clips WPF visuals.
internal static class TranscriptClip
{
    [DllImport("gdi32.dll")] private static extern IntPtr CreateRectRgn(int left, int top, int right, int bottom);
    [DllImport("user32.dll")] private static extern int SetWindowRgn(IntPtr window, IntPtr region, bool redraw);
    [DllImport("gdi32.dll")] private static extern bool DeleteObject(IntPtr handle);

    internal static ScrollContentPresenter? FindViewport(Visual visual)
    {
        for (DependencyObject? node = visual; node != null; node = VisualTreeHelper.GetParent(node))
            if (node is ScrollContentPresenter presenter) return presenter;
        return null;
    }

    internal static void Attach(WebView2 view)
    {
        ScrollContentPresenter? viewport = null;
        (IntPtr, int, int, int, int)? previous = null;
        view.Loaded += (_, _) =>
        {
            viewport = FindViewport(view);
            view.LayoutUpdated += Clip;
            Clip(null, EventArgs.Empty);
        };
        view.Unloaded += (_, _) => { view.LayoutUpdated -= Clip; viewport = null; previous = null; };

        void Clip(object? sender, EventArgs args)
        {
            if (viewport == null || !view.IsVisible || view.Handle == IntPtr.Zero ||
                PresentationSource.FromVisual(view)?.CompositionTarget is not { } target) return;
            var origin = viewport.TranslatePoint(new Point(), view);
            var bounds = new Rect(origin, viewport.RenderSize);
            bounds.Intersect(new Rect(view.RenderSize));
            var scale = target.TransformToDevice;
            var begin = bounds.IsEmpty ? new Point() : scale.Transform(bounds.TopLeft);
            var end = bounds.IsEmpty ? new Point() : scale.Transform(bounds.BottomRight);
            var region = (view.Handle, (int)Math.Ceiling(begin.X), (int)Math.Ceiling(begin.Y),
                          (int)Math.Floor(end.X), (int)Math.Floor(end.Y));
            if (previous == region) return;
            var handle = CreateRectRgn(region.Item2, region.Item3, region.Item4, region.Item5);
            if (handle == IntPtr.Zero) return;
            if (SetWindowRgn(region.Item1, handle, true) == 0) DeleteObject(handle);
            else previous = region; // The window owns a successful region.
        }
    }
}
