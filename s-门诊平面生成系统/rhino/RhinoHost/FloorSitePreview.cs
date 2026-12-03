using System.Drawing;
using System.Text.Json;
using Rhino;
using Rhino.Display;
using Rhino.Geometry;
using Rhino.Input;
using Rhino.Input.Custom;

namespace OutpatientRhino;

internal sealed class FloorSitePreview : DisplayConduit
{
    private static readonly Color Red = Color.IndianRed;
    private static readonly Color Ink = Color.DarkSlateGray;
    internal BoundarySelection? Frame { get; private set; }
    private Point3d[] footprint = [];
    private Point3d[] outline = [];
    private Point3d[] setback = [];
    private bool counterClockwise;
    private (string Name, Point3d Position)[] entries = [];

    internal void Set(RhinoDoc doc, JsonElement site)
    {
        var ring = site.Value("redline").Value("ring_m");
        Frame = ring.ValueKind == JsonValueKind.Array
            ? BoundarySelection.FromRing(doc, JsonSerializer.SerializeToElement(new { boundary = ring })) : null;
        setback = Frame?.Path(site.Value("setback").Value("ring_m")) ?? [];
        footprint = Frame?.Path(site.Value("footprint").Value("ring_m")) ?? [];
        outline = Frame is { } f ? f.Ring.Select(f.ToModel).ToArray() : [];
        counterClockwise = outline.Zip(outline.Skip(1), (a, b) => a.X * b.Y - b.X * a.Y).Sum() > 0;
        entries = Frame is null ? [] : site.Items("entries").Where(e => e.Value("point_m").ValueKind == JsonValueKind.Array)
            .Select(e => (e.String("name")!, Frame.ToModel(BoundarySelection.Coordinates(e.Value("point_m"))))).ToArray();
        Enabled = Frame is not null;
        doc.Views.Redraw();
    }

    internal double[]? PickEntry(string name)
    {
        var frame = Frame ?? throw new InvalidOperationException("请先选定红线。");
        frame.VerifyDocument(RhinoDoc.ActiveDoc);
        using var curve = new PolylineCurve(frame.Ring.Select(frame.ToModel));
        using var get = new GetPoint();
        get.SetCommandPrompt($"沿用地红线点选{name}的位置");
        get.Constrain(curve, false);
        get.DynamicDraw += (_, e) => Marker(e.Display, e.CurrentPoint, name);
        if (get.Get() != GetResult.Point || !curve.ClosestPoint(get.Point(), out var t)) return null;
        var pt = curve.PointAt(t);
        return [pt.X * frame.MetresPerUnit, pt.Y * frame.MetresPerUnit];
    }

    internal static double[][]? PickRedline(RhinoDoc doc, Func<GetObject, GetResult> pick, string label = "用地红线")
    {
        using var get = new GetObject();
        get.SetCommandPrompt($"选择代表{label}的闭合折线，使用世界 XY 平面");
        get.GeometryFilter = Rhino.DocObjects.ObjectType.Curve;
        get.SubObjectSelect = false;
        if (pick(get) != GetResult.Object) return null;
        var curve = get.Object(0).Curve();
        if (curve is null || !curve.IsClosed || !curve.TryGetPolyline(out var line) ||
            line.Any(p => Math.Abs(p.Z) > doc.ModelAbsoluteTolerance))
            throw new InvalidOperationException("请在世界 XY 平面选择闭合折线。");
        var scale = BoundarySelection.MetreScale(doc);
        return line.Select(p => new[] { p.X * scale, p.Y * scale }).ToArray();
    }

    internal static double[][]? DrawRedline(RhinoDoc doc)
    {
        var scale = BoundarySelection.MetreScale(doc);
        var points = new List<Point3d>();
        while (points.Count <= 100)
        {
            using var get = new GetPoint();
            get.SetCommandPrompt(points.Count == 0 ? "点选红线起点" : "点选下一顶点，至少三点后按 Enter 闭合");
            get.Constrain(Plane.WorldXY, false);
            get.AcceptNothing(points.Count >= 3);
            get.DynamicDraw += (_, e) =>
            {
                if (points.Count > 0)
                    e.Display.DrawPolyline(points.Append(e.CurrentPoint), Red, 2);
            };
            var result = get.Get();
            if (result == GetResult.Nothing && points.Count >= 3) break;
            if (result != GetResult.Point) return null;
            if (points.Count >= 3 && get.Point().DistanceTo(points[0]) <= doc.ModelAbsoluteTolerance) break;
            points.Add(get.Point());
        }
        if (points.Count > 100) throw new InvalidOperationException("红线最多支持 100 条边。");
        return points.Append(points[0]).Select(p => new[]{p.X*scale, p.Y*scale}).ToArray();
    }

    // Use the nearest redline segment, including both incident edges when the entry is on a corner.
    internal static Vector3d InwardNormal(Point3d[] ring, Point3d point, bool ccw)
    {
        var distance = double.PositiveInfinity;
        var inward = Vector3d.Zero;
        for (var i = 1; i < ring.Length; i++)
        {
            var segment = new Line(ring[i - 1], ring[i]);
            var direction = segment.Direction;
            if (!direction.Unitize()) continue;
            var gap = segment.ClosestPoint(point, true).DistanceTo(point);
            if (gap > distance + RhinoMath.ZeroTolerance) continue;
            var normal = new Vector3d(-direction.Y, direction.X, 0);
            inward = Math.Abs(gap - distance) <= RhinoMath.ZeroTolerance ? inward + normal : normal;
            distance = Math.Min(distance, gap);
        }
        inward.Unitize();
        return ccw ? inward : -inward;
    }

    private void Marker(DisplayPipeline display, Point3d point, string name)
    {
        var inward = InwardNormal(outline, point, counterClockwise);
        if (inward.IsZero || !display.Viewport.GetWorldToScreenScale(point, out var pixels) || pixels <= 0) return;
        var depth = 32 / pixels;
        var back = point - inward * depth;
        var side = new Vector3d(-inward.Y, inward.X, 0) * (depth * .48);
        Point3d[] triangle = [point, back + side, back - side];
        display.DrawPolygon(triangle, Color.FromArgb(0, 115, 108), true);
        display.DrawPolygon(triangle, Color.WhiteSmoke, false);
        var tip = display.Viewport.WorldToClient(point);
        var tail = display.Viewport.WorldToClient(back);
        var entering = new Vector2d(tip.X - tail.X, tip.Y - tail.Y);
        if (!entering.Unitize()) return;
        var label = new Point2d(tip.X + entering.X * (name.Length * 7 + 8), tip.Y + entering.Y * 15);
        display.Draw2dText(name, Ink, label, true, 14);
    }

    protected override void CalculateBoundingBox(CalculateBoundingBoxEventArgs e)
    {
        if (Frame is { } f && e.RhinoDoc?.RuntimeSerialNumber == f.Document)
        {
            var box = new BoundingBox(f.Ring.Select(f.ToModel));
            box.Inflate(8 / f.MetresPerUnit);
            e.IncludeBoundingBox(box);
        }
    }

    protected override void PostDrawObjects(DrawEventArgs e)
    {
        if (Frame is not { } f || e.RhinoDoc?.RuntimeSerialNumber != f.Document || e.RhinoDoc.ModelUnitSystem != f.Units) return;
        var pts = outline;
        e.Display.DrawPolyline(pts, Red, 2);
        if (setback.Length > 2) e.Display.DrawPatternedPolyline(setback, Color.RoyalBlue, 0x00ff00ff, 2, true);
        if (footprint.Length > 2) e.Display.DrawPolyline(footprint, Color.SlateGray, 1);
        for (int i = 0; i < pts.Length-1; i++)
        {
            var edge = pts[i+1]-pts[i];
            if (!edge.Unitize()) continue;
            var normal = new Vector3d(edge.Y, -edge.X, 0) * (counterClockwise ? 1 : -1);
            var offset = normal * (4 / f.MetresPerUnit);
            var a = pts[i]+offset;
            var b = pts[i+1]+offset;
            e.Display.DrawLine(a, b, Ink, 1);
            e.Display.DrawLine(pts[i], a+offset*.2, Ink, 1);
            e.Display.DrawLine(pts[i+1], b+offset*.2, Ink, 1);
            var tick = (edge+normal) / f.MetresPerUnit;
            e.Display.DrawLine(a-tick, a+tick, Ink, 1);
            e.Display.DrawLine(b-tick, b+tick, Ink, 1);
            var center = (a + b) * .5;
            var scale = e.Display.Viewport.GetWorldToScreenScale(center, out var pixels) ? pixels : 1;
            if (entries.Any(entry => entry.Position.DistanceTo(center - offset) * scale < 65))
                center = a + (b - a) * .32;
            e.Display.Draw2dText($"{f.EdgeLength(i):0.##} m", Ink, center + offset * .35, true, 13);
        }
    }

    protected override void DrawForeground(DrawEventArgs e)
    {
        if (Frame is not { } f || e.RhinoDoc?.RuntimeSerialNumber != f.Document || e.RhinoDoc.ModelUnitSystem != f.Units) return;
        foreach (var (name, point) in entries) Marker(e.Display, point, name);
    }
}
