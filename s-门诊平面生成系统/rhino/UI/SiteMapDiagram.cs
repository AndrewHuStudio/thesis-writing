using System.Text.Json;
using Media = System.Windows.Media;
using Wpf = System.Windows;

namespace OutpatientRhino;

internal sealed class SiteMapBoundary
{
    internal bool IsSetback { get; }
    internal Wpf.Point[] Ring { get; }
    internal double Area { get; }
    internal Media.Pen Pen { get; }

    internal SiteMapBoundary(JsonElement value, bool setback)
    {
        IsSetback = setback;
        var ring = value.ValueKind == JsonValueKind.Array
            ? value.EnumerateArray().Select(BoundarySelection.Coordinates).ToArray() : [];
        if (ring.Length >= 3 && (ring[0][0] != ring[^1][0] || ring[0][1] != ring[^1][1]))
            ring = [.. ring, ring[0]];
        Ring = ring.Length >= 4 ? ring.Select(p => new Wpf.Point(p[0], p[1])).ToArray() : [];
        Area = BoundarySelection.PolygonArea(ring);
        var color = setback ? SiteBoundaryStyle.Setback : SiteBoundaryStyle.Redline;
        Pen = new Media.Pen(ChatChrome.Brush(color.R, color.G, color.B), setback ? 1 : 1.15)
        {
            DashStyle = setback ? new Media.DashStyle([5, 3], 0) : new Media.DashStyle([6, 2, 1, 2], 0),
            LineJoin = Media.PenLineJoin.Round
        };
    }
}

internal sealed class SiteMapDiagram : Wpf.FrameworkElement
{
    private static readonly Media.Brush Surface = ChatChrome.Brush(247, 248, 250);
    private static readonly Media.Brush RedFill = ChatChrome.Brush(253, 237, 236);
    private static readonly Media.Brush BlueFill = ChatChrome.Brush(230, 239, 252);
    private readonly List<(Wpf.Point[] Points, Media.Brush? Fill, Media.Pen? Pen)> shapes = [];
    private readonly Wpf.Point? entry;
    private readonly bool compact;

    internal SiteMapDiagram(JsonElement map, SiteMapBoundary redline, SiteMapBoundary setback, bool compact)
    {
        ClipToBounds = true;
        this.compact = compact;
        shapes.Add((redline.Ring, RedFill, null));
        shapes.Add((setback.Ring, BlueFill, null));
        var roomFill = ChatChrome.Brush(236, 236, 236);
        var circulationFill = ChatChrome.Brush(196, 196, 196);
        var detail = new Media.Pen(ChatChrome.Brush(158, 158, 158), .7);
        if (map.Value("rooms") is { ValueKind: JsonValueKind.Object } rooms)
            foreach (var room in rooms.EnumerateObject()) Shape(room.Value, roomFill, detail);
        Shape(map.Value("corridor"), circulationFill, detail);
        var footprint = new Media.Pen(ChatChrome.Brush(83, 91, 99), 1.5);
        foreach (var poly in map.Items("polygons"))
        {
            Shape(poly.Value("exterior"), null, footprint);
            foreach (var hole in poly.Items("holes")) Shape(hole, null, footprint);
        }
        Shape(map.Value("fixed_reference"), null, new Media.Pen(Media.Brushes.Gray, 1.4) { DashStyle = Media.DashStyles.Dot });
        shapes.Add((redline.Ring, null, redline.Pen));
        shapes.Add((setback.Ring, null, setback.Pen));
        Shape(map.Value("pending_line"), null, new Media.Pen(ChatChrome.Brush(153, 88, 22), 2) { DashStyle = Media.DashStyles.DashDot });
        if (map.Value("entry") is { ValueKind: JsonValueKind.Array } point) entry = Point(point);
    }

    private static Wpf.Point Point(JsonElement p) => new(p[0].GetDouble(), p[1].GetDouble());

    private void Shape(JsonElement ring, Media.Brush? fill, Media.Pen pen)
    {
        if (ring.ValueKind == JsonValueKind.Array && ring.GetArrayLength() >= 3)
            shapes.Add((ring.EnumerateArray().Select(Point).ToArray(), fill, pen));
    }

    protected override void OnRender(Media.DrawingContext dc)
    {
        base.OnRender(dc);
        var canvas = new Wpf.Rect(0, 0, ActualWidth, ActualHeight);
        dc.DrawRoundedRectangle(Surface, null, canvas, 8, 8);
        var points = shapes.SelectMany(s => s.Points).ToArray();
        var inset = compact ? 10 : 30;
        if (points.Length == 0 || ActualWidth <= 2 * inset || ActualHeight <= 2 * inset) return;
        var left = points.Min(p => p.X);
        var top = points.Max(p => p.Y);
        var width = points.Max(p => p.X) - left;
        var height = top - points.Min(p => p.Y);
        var scale = Math.Min((ActualWidth - 2 * inset) / width, (ActualHeight - 2 * inset) / height);
        if (!double.IsFinite(scale)) return;
        Wpf.Point Map(Wpf.Point p) => new((ActualWidth - width * scale) / 2 + (p.X - left) * scale,
            (ActualHeight - height * scale) / 2 + (top - p.Y) * scale);
        foreach (var (ring, fill, pen) in shapes)
        {
            if (ring.Length == 0) continue;
            var path = new Media.StreamGeometry();
            using (var line = path.Open())
            {
                line.BeginFigure(Map(ring[0]), fill != null, true);
                line.PolyLineTo(ring.Skip(1).Select(Map).ToArray(), true, false);
            }
            dc.DrawGeometry(fill, pen, path);
        }
        if (entry is { } e) dc.DrawEllipse(Media.Brushes.Black, null, Map(e), 3, 3);
    }
}
