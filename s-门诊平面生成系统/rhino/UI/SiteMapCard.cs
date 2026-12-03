using System.Text.Json;
using Eto.Drawing;
using Eto.Forms;
using Media = System.Windows.Media;
using Wpf = System.Windows;

namespace OutpatientRhino;

internal sealed class SiteMapCard : Panel
{
    internal JsonElement Snapshot { get; }

    internal SiteMapCard(JsonElement snapshot)
    {
        Snapshot = snapshot.Clone();
        var column = ChatLayout.Column(5);
        column.Items.Add(new Label { Text = snapshot.String("title"), Font = new Font(SystemFont.Bold, 12), TextColor = ChatTimeline.Ink });
        column.Items.Add(new NativeControlHost(new SiteMapDiagram(snapshot)) { Height = 194 });
        var legend = new List<string>();
        AddBoundary("redline", "粗实线 · 用地", "用地红线未提供");
        AddBoundary("setback", "虚线 · 可建范围", "建筑退线未核实");
        if (snapshot.Value("fixed_reference").ValueKind == JsonValueKind.Array) legend.Add("灰点线 · 已有固定轮廓");
        if (snapshot.Value("pending_line").ValueKind == JsonValueKind.Array) legend.Add("点划线 · " + (snapshot.String("pending_label") ?? "待确认用地红线"));
        column.Items.Add(ChatTimeline.Text(string.Join("　", legend)));
        var last = snapshot.Value("comparison").ValueKind == JsonValueKind.True;
        column.Items.Add(ChatTimeline.Text(snapshot.Number("footprint_area_m2") is { } area
            ? $"{(last ? "上版方案对照" : "本版生成结果")} · 细实线为房间与走廊的外轮廓，面积 {area:0.##} m²。浅灰为房间，深灰为走廊，圆点为入口。"
            : "首层建筑外轮廓待生成。", muted: true));
        Content = ChatChrome.Rounded(column, Colors.White, new Padding(12), 9, outlined: true);

        void AddBoundary(string key, string name, string missing)
        {
            var points = snapshot.Items(key).Select(BoundarySelection.Coordinates).ToArray();
            if (points.Length < 4) { legend.Add(missing); return; }
            var first = points[0];
            var twiceArea = points.Zip(points.Skip(1), (a, b) =>
                (a[0] - first[0]) * (b[1] - first[1]) - (b[0] - first[0]) * (a[1] - first[1])).Sum();
            legend.Add($"{name} {Math.Abs(twiceArea) / 2:0.##} m²");
        }
    }
}

internal sealed class SiteMapDiagram : Wpf.FrameworkElement
{
    private readonly List<(Wpf.Point[] Points, Media.Brush? Fill, Media.Pen Pen)> shapes = [];
    private readonly Wpf.Point? entry;

    internal SiteMapDiagram(JsonElement map)
    {
        ClipToBounds = true;
        var roomFill = ChatChrome.Brush(236, 236, 236);
        var circulationFill = ChatChrome.Brush(196, 196, 196);
        var detail = new Media.Pen(ChatChrome.Brush(158, 158, 158), .7);
        if (map.Value("rooms") is { ValueKind: JsonValueKind.Object } rooms)
            foreach (var room in rooms.EnumerateObject()) Shape(room.Value, roomFill, detail);
        Shape(map.Value("corridor"), circulationFill, detail);
        var footprint = new Media.Pen(Media.Brushes.DimGray, 1.4);
        foreach (var poly in map.Items("polygons"))
        {
            Shape(poly.Value("exterior"), null, footprint);
            foreach (var hole in poly.Items("holes")) Shape(hole, null, footprint);
        }
        Shape(map.Value("fixed_reference"), null, new Media.Pen(Media.Brushes.Gray, 1) { DashStyle = Media.DashStyles.Dot });
        Shape(map.Value("redline"), null, new Media.Pen(Media.Brushes.Black, 2.5));
        Shape(map.Value("setback"), null, new Media.Pen(Media.Brushes.DimGray, 2) { DashStyle = Media.DashStyles.Dash });
        Shape(map.Value("pending_line"), null, new Media.Pen(Media.Brushes.DimGray, 1.8) { DashStyle = Media.DashStyles.DashDot });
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
        var points = shapes.SelectMany(s => s.Points).ToArray();
        if (points.Length == 0 || ActualWidth < 30 || ActualHeight < 30) return;
        var left = points.Min(p => p.X);
        var top = points.Max(p => p.Y);
        var width = points.Max(p => p.X) - left;
        var height = top - points.Min(p => p.Y);
        var scale = Math.Min((ActualWidth - 24) / width, (ActualHeight - 24) / height);
        if (!double.IsFinite(scale)) return;
        Wpf.Point Map(Wpf.Point p) => new((ActualWidth - width * scale) / 2 + (p.X - left) * scale,
            (ActualHeight - height * scale) / 2 + (top - p.Y) * scale);
        foreach (var (ring, fill, pen) in shapes)
        {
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
