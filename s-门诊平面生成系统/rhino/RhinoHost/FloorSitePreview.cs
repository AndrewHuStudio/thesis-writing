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
    private static readonly Color Ink = Color.DarkSlateGray;
    internal BoundarySelection? Frame { get; private set; }
    private Point3d[] footprint = [];
    private Point3d[] outline = [];
    private Point3d[] setback = [];
    private SiteBoundaryStyle.EdgeDimension[] redlineDimensions = [], setbackDimensions = [];
    private bool setbackCounterClockwise;
    private bool boundaryPending;
    private System.Diagnostics.Stopwatch? entryGlow;
    private (string Name, Point3d Position)[] entries = [];
    private (string Id, string Name, Point3d Position)[] pending = [];
    private readonly HashSet<string> replaced = [];
    private string[] entryIds = [];

    internal bool CanMark => Frame != null && setback.Length >= 4 && !boundaryPending;

    private bool drawBoundaries;
    internal void Set(RhinoDoc doc, JsonElement site, bool drawBoundaries = true)
    {
        this.drawBoundaries = drawBoundaries;
        var ring = site.Value("redline").Value("ring_m");
        Frame = ring.ValueKind == JsonValueKind.Array
            ? BoundarySelection.FromSiteRing(doc, ring.EnumerateArray().Select(BoundarySelection.Coordinates).ToArray()) : null;
        setback = Frame?.Path(site.Value("setback").Value("ring_m")) ?? [];
        footprint = Frame?.Path(site.Value("footprint").Value("ring_m")) ?? [];
        outline = Frame is { } f ? f.Ring.Select(f.ToModel).ToArray() : [];
        var scale = Frame?.MetresPerUnit ?? 1;
        redlineDimensions = SiteBoundaryStyle.Dimensions(outline, scale, setback: false);
        setbackDimensions = SiteBoundaryStyle.Dimensions(setback, scale, setback: true);
        setbackCounterClockwise = SiteBoundaryStyle.CounterClockwise(setback);
        boundaryPending = new[] { "pending_redline_m", "pending_setback_m", "pending_footprint_m" }
            .Any(key => site.Value(key).ValueKind == JsonValueKind.Array);
        var confirmed = site.Items("entries").Where(e => e.String("status") == "confirmed" &&
            e.Value("point_m").ValueKind == JsonValueKind.Array).ToArray();
        entries = Frame is null ? [] : confirmed
            .Select(e => (e.String("name")!, Frame.ToModel(BoundarySelection.Coordinates(e.Value("point_m"))))).ToArray();
        entryIds = confirmed.Select(e => e.String("id")!).ToArray();
        pending = [];
        replaced.Clear();
        Enabled = Frame is not null;
        doc.Views.Redraw();
    }

    internal void SetPendingEntries(IEnumerable<(string Id, string Name, double[] Point)> points, RhinoDoc doc)
    {
        var frame = Frame;
        pending = frame == null || !CanMark ? [] :
            points.Select(e => (e.Id, e.Name, frame.ToModel(e.Point))).ToArray();
        replaced.Clear();
        foreach (var marker in pending) replaced.Add(marker.Id);
        doc.Views.Redraw();
    }

    internal bool OnSetback(double[] point, double toleranceMetres)
    {
        if (!CanMark || Frame is not { } frame) return false;
        using var curve = new PolylineCurve(setback);
        var model = frame.ToModel(point);
        return curve.ClosestPoint(model, out var t) &&
            model.DistanceTo(curve.PointAt(t)) * frame.MetresPerUnit <= toleranceMetres;
    }

    internal double[]? PickEntry(string name, int index, int total, Func<Func<GetResult>, GetResult> pick)
    {
        if (!CanMark || Frame is not { } frame)
            throw new InvalidOperationException("请先选定或核对建筑退线。");
        var doc = RhinoDoc.ActiveDoc ?? throw new InvalidOperationException("请打开 Rhino 文档。");
        frame.VerifyDocument(doc);
        RhinoApp.SetFocusToMainWindow(doc);
        using var curve = new PolylineCurve(setback);
        using var get = new GetPoint();
        get.SetCommandPrompt($"沿建筑退线点选〔{name}〕（{index}/{total}）");
        get.Constrain(curve, false);
        get.DynamicDraw += (_, e) =>
        {
            if (curve.ClosestPoint(e.CurrentPoint, out var parameter))
                Marker(e.Display, curve.PointAt(parameter), name, staged: true);
        };
        var timer = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromMilliseconds(60) };
        timer.Tick += (_, _) => { if (RhinoDoc.ActiveDoc?.RuntimeSerialNumber == frame.Document) doc.Views.Redraw(); };
        entryGlow = System.Diagnostics.Stopwatch.StartNew();
        if (System.Windows.SystemParameters.ClientAreaAnimation) timer.Start();
        doc.Views.Redraw();
        try
        {
            if (pick(get.Get) != GetResult.Point || !curve.ClosestPoint(get.Point(), out var t)) return null;
            frame.VerifyDocument(RhinoDoc.ActiveDoc);
            var pt = curve.PointAt(t);
            return [pt.X * frame.MetresPerUnit, pt.Y * frame.MetresPerUnit];
        }
        finally
        {
            timer.Stop();
            entryGlow = null;
            if (RhinoDoc.ActiveDoc?.RuntimeSerialNumber == frame.Document) doc.Views.Redraw();
        }
    }

    internal sealed record PickedSiteCurve(double[][] Ring, Guid ObjectId, string Units, double MetresPerUnit,
        double[] ModelSpans, double[] MetreSpans, double AreaM2);

    internal static PickedSiteCurve? PickRedline(RhinoDoc doc, Func<GetObject, GetResult> pick, string label = "用地红线")
    {
        using var get = new GetObject();
        get.SetCommandPrompt($"选择代表{label}的闭合折线，使用世界 XY 平面");
        get.GeometryFilter = Rhino.DocObjects.ObjectType.Curve;
        get.SubObjectSelect = false;
        if (pick(get) != GetResult.Object) return null;
        var reference = get.Object(0);
        return ReadSiteCurve(doc, reference.Curve(), reference.ObjectId, label);
    }

    internal static PickedSiteCurve ReadSiteCurve(RhinoDoc doc, Curve? curve, Guid objectId, string label)
    {
        if (curve is null || !curve.IsClosed)
            throw new InvalidOperationException($"{label}曲线未闭合，请用 Close（闭合）完成多段线，或选择已有的闭合折线。");
        if (!curve.TryGetPolyline(out var line))
            throw new InvalidOperationException($"{label}须为由直线段组成的折线。");
        if (line.Count is < 4 or > 101)
            throw new InvalidOperationException($"{label}须为 3–100 段的闭合折线。");
        if (line.Any(p => Math.Abs(p.Z) > doc.ModelAbsoluteTolerance))
            throw new InvalidOperationException($"{label}须位于世界 XY 平面。");
        var scale = BoundarySelection.MetreScale(doc);
        var spans = new[] { line.Max(p => p.X) - line.Min(p => p.X), line.Max(p => p.Y) - line.Min(p => p.Y) };
        var ring = line.Select(p => new[] { p.X * scale, p.Y * scale }).ToArray();
        ring[^1] = ring[0];
        return new PickedSiteCurve(ring, objectId, doc.ModelUnitSystem.ToString(), scale,
            spans, spans.Select(span => span * scale).ToArray(), BoundarySelection.PolygonArea(ring));
    }

    // Include both incident edges when the entry is on a corner.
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

    private void Marker(DisplayPipeline display, Point3d point, string name, bool staged = false)
    {
        var inward = InwardNormal(setback, point, setbackCounterClockwise);
        if (inward.IsZero || !display.Viewport.GetWorldToScreenScale(point, out var pixels) || pixels <= 0) return;
        var depth = 32 / pixels;
        var back = point - inward * depth;
        var side = new Vector3d(-inward.Y, inward.X, 0) * (depth * .48);
        Point3d[] triangle = [point, back + side, back - side];
        display.DrawPolygon(triangle, staged ? Color.FromArgb(162, 94, 21) : Color.FromArgb(0, 115, 108), true);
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
        if (drawBoundaries)
        {
            SiteBoundaryStyle.Draw(e.Display, outline, setback: false);
            SiteBoundaryStyle.Draw(e.Display, setback, setback: true);
        }
        if (footprint.Length > 2) e.Display.DrawPolyline(footprint, Color.SlateGray, 1);
        if (drawBoundaries)
        {
            SiteBoundaryStyle.DrawDimensions(e.Display, redlineDimensions, setback: false, NearEntry);
            SiteBoundaryStyle.DrawDimensions(e.Display, setbackDimensions, setback: true, NearEntry);
        }
    }

    private bool NearEntry(Point3d point, double pixels) =>
        pixels > 0 && (entries.Any(entry => entry.Position.DistanceTo(point) * pixels < 65) ||
                       pending.Any(entry => entry.Position.DistanceTo(point) * pixels < 65));

    protected override void DrawForeground(DrawEventArgs e)
    {
        if (Frame is not { } f || e.RhinoDoc?.RuntimeSerialNumber != f.Document || e.RhinoDoc.ModelUnitSystem != f.Units) return;
        if (entryGlow is { } glow)
        {
            var strength = System.Windows.SystemParameters.ClientAreaAnimation
                ? .5 + .5 * Math.Cos(glow.Elapsed.TotalSeconds * Math.Tau / 1.45) : .65;
            e.Display.DrawPolyline(setback, Color.FromArgb(40 + (int)(45 * strength), 118 + (int)(72 * strength), 220),
                strength > .55 ? 4 : 3);
        }
        for (var i = 0; i < entries.Length; i++)
            if (!replaced.Contains(entryIds[i])) Marker(e.Display, entries[i].Position, entries[i].Name);
        foreach (var (_, name, point) in pending) Marker(e.Display, point, name, staged: true);
    }
}
