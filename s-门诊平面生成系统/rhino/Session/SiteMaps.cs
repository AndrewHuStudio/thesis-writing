using System.Text.Json;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private static BoundarySelection WorldFrame(RhinoDoc doc, double[][] ring) =>
        BoundarySelection.FromRing(doc, JsonSerializer.SerializeToElement(new { boundary = ring }));

    private static double[][]? Ring(JsonElement ring) => ring.ValueKind == JsonValueKind.Array
        ? ring.EnumerateArray().Select(BoundarySelection.Coordinates).ToArray() : null;

    private double[][]? SelectedSetback(RhinoDoc? doc) => HasFloor
        ? Ring(session.FloorDraft.Value("site").Value("setback").Value("ring_m"))
        : doc?.RuntimeSerialNumber == session.SiteDocument ? session.BuildingSetback : null;

    private static double[][]? FixedWorldRing(BoundarySelection? frame, RhinoDoc? doc) =>
        frame?.Source == Guid.Empty ? frame.Ring : WorldFootprint(frame, doc);

    private async Task PickSiteLine(bool setback)
    {
        if (session.Running != null) return;
        var doc = HasFloor ? FloorDocument() : RhinoDoc.ActiveDoc ?? throw new InvalidOperationException("请打开 Rhino 文档。");
        var label = setback ? "建筑退线" : "用地红线";
        var ring = FloorSitePreview.PickRedline(doc, GetBoundaryWithFrame, label);
        if (ring == null) return;
        using var review = BeginReview("选择" + label);
        if (HasFloor)
        {
            await FloorAction("edit_site", setback ? (object)new { setback_m = ring } : new { propose_redline_m = ring });
            return;
        }
        await AcceptSiteLine(doc, ring, setback);
    }

    private async Task AcceptSiteLine(RhinoDoc doc, double[][] ring, bool isSetback)
    {
        if (session.Running != null) return;
        session.Boundary?.VerifyDocument(doc);
        if (session.SiteFrame?.Document == doc.RuntimeSerialNumber) session.SiteFrame.VerifyDocument(doc);
        var land = isSetback ? SelectedSiteRedline(doc) : ring;
        var setback = isSetback ? ring : SelectedSetback(doc);
        var title = isSetback ? "已选择建筑退线" : "已选择用地红线";
        using var cancellation = new CancellationTokenSource();
        session.Running = cancellation;
        UpdateButtons();
        try
        {
            BoundarySelection frame;
            try
            {
                await backend.InvokeAsync("site_bounds", new { redline = land, setback }, false, _ => { },
                    cancellation.Token, reviewDirectory: reviewDirectory.Value);
                frame = WorldFrame(doc, setback ?? land!);
            }
            catch (InvalidOperationException error) when (RhinoDoc.ActiveDoc?.RuntimeSerialNumber == doc.RuntimeSerialNumber)
            {
                StartConversation(isSetback ? "选择建筑退线" : "选择用地红线");
                var current = session.SelectedScheme.Value("layout");
                AddSiteMap("选线未采用 · " + error.Message, SelectedSiteRedline(doc), SelectedSetback(doc),
                    current, session.PlacementFrame, pending: ring, pendingLabel: isSetback ? "本次所选建筑退线" : "本次所选用地红线");
                return;
            }
            cancellation.Token.ThrowIfCancellationRequested();
            frame.VerifyDocument(RhinoDoc.ActiveDoc);
            var prior = session.SelectedScheme.Value("layout");
            var priorFrame = session.PlacementFrame;
            var schemeId = session.SelectedScheme.String("id");
            var compare = priorFrame?.Document == doc.RuntimeSerialNumber && prior.Value("footprint").ValueKind == JsonValueKind.Object;
            StartConversation(title);
            InvalidateDesign();
            if (session.Boundary is { Source: var id, BriefGeometry: null } && id == Guid.Empty)
            {
                session.Boundary = null;
                session.EntranceEdge = null;
                RemoveBoundaryCard();
            }
            session.SiteDocument = doc.RuntimeSerialNumber;
            session.SiteRedline = land;
            session.BuildingSetback = setback;
            session.SiteFrame = frame;
            preview.SetSite(frame, land, setback);
            preview.Boundary = session.PlacementFrame;
            preview.Enabled = true;
            ClearPlan();
            AddSiteMap(title, land, setback, compare ? prior : default, compare ? priorFrame : null,
                comparison: compare, schemeId: schemeId);
        }
        finally { session.Running = null; UpdateButtons(); }
    }

    private void RecordFloorSiteChange(Dictionary<string, object?> request)
    {
        if (!request.Keys.Any(key => key.Contains("redline") || key.Contains("setback") || key.Contains("footprint"))
            && request["action"]?.ToString() is not ("clear_redline" or "suggest_redline")) return;
        var site = session.FloorDraft.Value("site");
        var pending = Ring(site.Value("pending_redline_m"));
        var pendingFixed = Ring(site.Value("pending_footprint_m"));
        string label = pendingFixed != null ? "所选固定轮廓待确认" : pending != null ? "所选用地红线待确认" :
            request.ContainsKey("setback_m") ? "已选择建筑退线" : "首层场地边界已更新";
        AddSiteMap(label, Ring(site.Value("redline").Value("ring_m")), SelectedSetback(RhinoDoc.ActiveDoc),
            pending: pendingFixed ?? pending, fixedRing: Ring(site.Value("footprint").Value("ring_m")),
            pendingLabel: pendingFixed != null ? "待确认固定轮廓" : null);
    }

    private void RecordSchemeMap(int index, BoundarySelection frame)
    {
        var layout = session.SelectedScheme.Value("layout");
        if (layout.Value("footprint").ValueKind != JsonValueKind.Object) return;
        var doc = RhinoDoc.ActiveDoc;
        AddSiteMap($"单区方案 {(char)('A' + index)} · 生成结果", SelectedSiteRedline(doc), SelectedSetback(doc), layout, frame);
    }

    private void AddSiteMap(string title, double[][]? land, double[][]? setback, JsonElement layout = default,
        BoundarySelection? frame = null, bool comparison = false, double[][]? pending = null, double[][]? fixedRing = null,
        string? schemeId = null, string? pendingLabel = null)
    {
        double[] World(JsonElement point)
        {
            var p = frame!.ToModel(BoundarySelection.Coordinates(point));
            return [p.X * frame.MetresPerUnit, p.Y * frame.MetresPerUnit];
        }
        double[][] Path(JsonElement ring) => ring.EnumerateArray().Select(World).ToArray();
        var footprint = layout.Value("footprint");
        var roomMap = layout.Value("rooms");
        var snapshot = JsonSerializer.SerializeToElement(new {
            title, units = "metres", coordinates = "world_xy", comparison, redline = land, setback, pending_line = pending, pending_label = pendingLabel,
            fixed_reference = fixedRing ?? FixedWorldRing(session.Boundary, RhinoDoc.ActiveDoc),
            rooms = roomMap.ValueKind == JsonValueKind.Object ? roomMap.EnumerateObject().ToDictionary(p => p.Name, p => Path(p.Value)) : null,
            corridor = layout.Value("corridor") is { ValueKind: JsonValueKind.Array } corridor ? Path(corridor) : null,
            entry = layout.Value("entry") is { ValueKind: JsonValueKind.Array } entry ? World(entry) : null,
            footprint_area_m2 = footprint.Number("area_m2"),
            polygons = footprint.Items("polygons").Select(p => new { exterior = Path(p.Value("exterior")), holes = p.Items("holes").Select(Path) }),
            scheme_id = layout.ValueKind == JsonValueKind.Object ? schemeId ?? session.SelectedScheme.String("id") : null
        });
        conversationArea.Enter();
        chat.Add(new SiteMapCard(snapshot));
    }
}
