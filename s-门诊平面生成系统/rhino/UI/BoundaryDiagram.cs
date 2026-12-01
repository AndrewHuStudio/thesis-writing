using System.Globalization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Media;

namespace OutpatientRhino;

internal sealed class BoundaryDiagram : FrameworkElement
{
    private static readonly Brush Fill = ChatChrome.Brush(237, 245, 240);
    private static readonly Brush Ink = ChatChrome.Brush(47, 64, 55);
    private static readonly Pen Outline = new(Ink, 1.4) { LineJoin = PenLineJoin.Round };
    private static readonly Typeface LabelFace = new("Microsoft YaHei UI");
    private readonly BoundarySelection boundary;

    internal BoundaryDiagram(BoundarySelection boundary)
    {
        this.boundary = boundary;
        ClipToBounds = true;
        AutomationProperties.SetName(this,
            $"建筑外边界，面积 {boundary.Area:0.##} 平方米，周长 {boundary.Perimeter:0.##} 米，{boundary.Ring.Length - 1} 条边");
    }

    protected override void OnRender(DrawingContext dc)
    {
        base.OnRender(dc);
        if (ActualWidth < 60 || ActualHeight < 40) return;
        dc.DrawRoundedRectangle(Brushes.White, null, new Rect(RenderSize), 7, 7);
        var ring = boundary.Ring;
        var minX = ring.Min(p => p[0]);
        var maxY = ring.Max(p => p[1]);
        var width = ring.Max(p => p[0]) - minX;
        var height = maxY - ring.Min(p => p[1]);
        var padding = Math.Min(72, ActualWidth * .21);
        var scale = Math.Min((ActualWidth - 2 * padding) / width, (ActualHeight - 48) / height);
        if (!double.IsFinite(scale) || scale <= 0) return;
        var left = (ActualWidth - width * scale) / 2;
        var top = (ActualHeight - height * scale) / 2;
        Point Map(double[] p) => new(left + (p[0] - minX) * scale, top + (maxY - p[1]) * scale);
        var points = ring.Select(Map).ToArray();
        var shape = new StreamGeometry();
        using (var path = shape.Open())
        {
            path.BeginFigure(points[0], true, true);
            path.PolyLineTo(points[1..^1], true, false);
        }
        dc.DrawGeometry(Fill, Outline, shape);
        var edges = points.Length - 1;
        var clockwise = points.Zip(points.Skip(1), (a, b) => a.X * b.Y - a.Y * b.X).Sum() > 0;
        var used = new List<Rect>();
        for (var i = 0; i < edges; i++)
            Label(i);

        void Label(int i)
        {
            var a = points[i];
            var b = points[i + 1];
            var direction = b - a;
            if (direction.Length < .01) return;
            direction.Normalize();
            var outward = new Vector(direction.Y, -direction.X) * (clockwise ? 1 : -1);
            var text = new FormattedText($"{boundary.EdgeLength(i):0.##} m", CultureInfo.CurrentUICulture,
                FlowDirection.LeftToRight, LabelFace, 11.5, Ink, VisualTreeHelper.GetDpi(this).PixelsPerDip);
            var size = new Size(text.Width + 9, text.Height + 2);
            if (size.Width > ActualWidth - 4 || size.Height > ActualHeight - 4) return;
            var distance = 4 + Math.Abs(outward.X) * size.Width / 2 + Math.Abs(outward.Y) * size.Height / 2;
            foreach (var (along, side) in new[] { (.5, 1), (.72, 1), (.28, 1), (.5, -1) })
            {
                var center = a + (b - a) * along + outward * (side * distance);
                var rect = new Rect(new Point(Math.Clamp(center.X - size.Width / 2, 2, ActualWidth - size.Width - 2),
                    Math.Clamp(center.Y - size.Height / 2, 2, ActualHeight - size.Height - 2)), size);
                if (used.Any(rect.IntersectsWith)) continue;
                dc.DrawRoundedRectangle(Brushes.White, null, rect, 4, 4);
                dc.DrawText(text, new Point(rect.X + 4.5, rect.Y + 1));
                rect.Inflate(2, 2);
                used.Add(rect);
                return;
            }
        }
    }
}
