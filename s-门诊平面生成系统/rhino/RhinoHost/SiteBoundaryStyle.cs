using System.Drawing;
using Rhino.Display;
using Rhino.Geometry;

namespace OutpatientRhino;

internal static class SiteBoundaryStyle
{
    internal static readonly Color Redline = Color.FromArgb(229, 57, 53);
    internal static readonly Color Setback = Color.FromArgb(40, 120, 208);
    internal const int RedlineWidth = 3;
    internal const int SetbackWidth = 2;
    private static readonly Color SetbackDimension = Color.FromArgb(24, 79, 128);

    internal readonly record struct EdgeDimension(Point3d Start, Point3d End, Vector3d Offset, Vector3d Tick, double Metres);

    internal static bool CounterClockwise(Point3d[] ring)
    {
        if (ring.Length < 4) return false;
        var origin = ring[0];
        return ring.Zip(ring.Skip(1), (a, b) => Vector3d.CrossProduct(a - origin, b - origin).Z).Sum() > 0;
    }

    internal static EdgeDimension[] Dimensions(Point3d[] ring, double metresPerUnit, bool setback)
    {
        if (ring.Length < 4) return [];
        var side = CounterClockwise(ring) ? 1 : -1;
        var dimensions = new List<EdgeDimension>(ring.Length - 1);
        for (var i = 0; i < ring.Length - 1; i++)
        {
            var edge = ring[i + 1] - ring[i];
            var length = edge.Length;
            if (!(length > 0) || !double.IsFinite(length)) continue;
            var metres = length * metresPerUnit;
            edge /= length;
            var normal = new Vector3d(edge.Y, -edge.X, 0) * side;
            var offset = normal * ((setback ? Math.Min(3, metres * .2) : 4) / metresPerUnit);
            var tick = (edge + normal) * ((setback ? Math.Min(.75, metres * .08) : 1) / metresPerUnit);
            dimensions.Add(new(ring[i], ring[i + 1], offset, tick, metres));
        }
        return dimensions.ToArray();
    }

    internal static void DrawDimensions(DisplayPipeline display, EdgeDimension[] dimensions, bool setback,
        Func<Point3d, double, bool>? labelNearEntry = null)
    {
        var ink = setback ? SetbackDimension : Color.DarkSlateGray;
        foreach (var edge in dimensions)
        {
            var a = edge.Start + edge.Offset;
            var b = edge.End + edge.Offset;
            display.DrawLine(a, b, ink, 1);
            display.DrawLine(edge.Start, a + edge.Offset * .2, ink, 1);
            display.DrawLine(edge.End, b + edge.Offset * .2, ink, 1);
            display.DrawLine(a - edge.Tick, a + edge.Tick, ink, 1);
            display.DrawLine(b - edge.Tick, b + edge.Tick, ink, 1);
            var center = (a + b) * .5;
            if (labelNearEntry != null && display.Viewport.GetWorldToScreenScale(center, out var pixels) &&
                labelNearEntry(center - edge.Offset, pixels))
                center = a + (b - a) * (setback ? .68 : .32);
            display.Draw2dText($"{edge.Metres:0.##} m", ink, center + edge.Offset * .35, true, 13);
        }
    }

    internal static void Draw(DisplayPipeline display, Point3d[] points, bool setback)
    {
        if (points.Length < 3) return;
        if (setback)
            display.DrawPatternedPolyline(points, Setback, 0x00ff00ff, SetbackWidth, true);
        else
            display.DrawPatternedPolyline(points, Redline, 0x00f00fff, RedlineWidth, true);
    }
}
