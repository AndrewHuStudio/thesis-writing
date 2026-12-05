using System.Text.Json;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private SiteMapCard? activeSiteMap;
    private bool drawingSitePolyline;

    private static BoundarySelection WorldFrame(RhinoDoc doc, double[][] ring) =>
        BoundarySelection.FromSiteRing(doc, ring);

    private static double[][]? Ring(JsonElement ring) => ring.ValueKind == JsonValueKind.Array
        ? ring.EnumerateArray().Select(BoundarySelection.Coordinates).ToArray() : null;

    private double[][]? SelectedSetback(RhinoDoc? doc) => HasFloor
        ? Ring(session.FloorDraft.Value("site").Value("setback").Value("ring_m"))
        : doc?.RuntimeSerialNumber == session.SiteDocument ? session.BuildingSetback : null;

    private static double[][]? FixedWorldRing(BoundarySelection? frame, RhinoDoc? doc) =>
        frame?.Source == Guid.Empty ? frame.Ring : WorldFootprint(frame, doc);

    private Task CollectSiteForDesign() => CollectSiteForDesignAsync(false);

    private async Task CollectSiteForDesignAsync(bool setbackOnly)
    {
        PrepareInput();
        if (session.Running != null || waitingForBoundary != null) return;
        if (setbackOnly && SelectedSetback(RhinoDoc.ActiveDoc) == null)
        {
            await PickSetback();
            return;
        }
        var goal = session.SiteDesignRequest ?? "录入场地并按场地拟定可编辑的首层需求任务书";
        await CoordinateAsync(goal, siteAnalysis: true);
    }

    private async Task ContinueSiteAnalysis()
    {
        var doc = RhinoDoc.ActiveDoc;
        if (session.Running != null || waitingForBoundary != null || doc?.RuntimeSerialNumber != session.Document ||
            SelectedSiteRedline(doc) == null && SelectedSetback(doc) == null) return;
        var request = session.SiteDesignRequest ?? "分析场地并拟定首层需求任务书";
        var missing = SelectedSetback(doc) == null ? "建筑退线暂缺，列为待核实条件。" : "";
        session.SiteDesignRequest = null;
        DismissSuggestions();
        if (session.PendingDecision.String("blocked_action") == "site_next_step") SetPendingDecision(default);
        var goal = HasFloor ? "结合本次场地调整现有首层需求草稿" : "沿用适用的任务书和案例拟定可编辑的首层需求";
        await CoordinateAsync($"请分析当前场地，{goal}。{missing}用户委托：{request[..Math.Min(1850, request.Length)]}",
            initialActivity: "正在分析场地条件", siteAnalysis: true);
    }

    private sealed record SitePickResult(string Status, double? Area = null, string? Reason = null);

    private async Task PickSiteLine(bool setback, bool requireNewPick = false)
    {
        var owner = session;
        var doc = RhinoDoc.ActiveDoc;
        if (doc == null) return;
        var result = await ReadSiteLine(doc, setback, requireNewPick,
            () => !IsDisposed && session == owner && RhinoDoc.ActiveDoc?.RuntimeSerialNumber == doc.RuntimeSerialNumber,
            dispatched: false);
        if (result.Status == "adopted") await AfterSiteSelection(doc);
        else if (result.Status == "rejected") ShowStatus(result.Reason ?? "本次选线未采用。");
    }

    private async Task<SitePickResult> ExecuteSiteDecision(string operation, string option, Func<bool> current, bool requireNewPick)
    {
        var doc = RhinoDoc.ActiveDoc ?? throw new InvalidOperationException("请打开 Rhino 文档。");
        try
        {
            if (operation == "choose_redline")
                return await EditFloorSite(new { redline_choice = option }, false, current);
            if (option == "concept") return new("concept");
            var setback = operation == "pick_setback";
            return await ReadSiteLine(doc, setback, requireNewPick || (setback && SelectedSiteRedline(doc) != null), current,
                dispatched: true, draw: option == "draw");
        }
        catch (OperationCanceledException)
        {
            return new("cancelled", Reason: "已取消本次选线，可以重试。");
        }
        catch (InvalidOperationException error)
        {
            return new("rejected", Reason: error.Message);
        }
    }

    private async Task<SitePickResult> ReadSiteLine(RhinoDoc doc, bool setback, bool requireNewPick, Func<bool> current,
        bool dispatched, bool draw = false)
    {
        PrepareInput();
        if (!current() || session.Running != null || waitingForBoundary != null)
            return new("cancelled", Reason: "目前无法选择场地边界。");
        if (HasFloor) FloorDocument();
        var label = setback ? "建筑退线" : "用地红线";
        using var review = BeginReview((draw ? "绘制" : "选择") + label);
        var picked = draw ? await DrawSitePolyline(doc, label, current) : FloorSitePreview.PickRedline(doc, getter =>
        {
            getter.AcceptCustomMessage(true);
            using var input = new BoundaryPickInput(doc, (System.Windows.FrameworkElement)ControlObject);
            if (requireNewPick) getter.EnablePreSelect(false, true);
            return GetBoundaryWithFrame(getter);
        }, label);
        var ring = picked?.Ring;
        if (ring == null || !current()) return new("cancelled", Reason: "本次未取得闭合曲线，可以重试。");
        if (picked != null && reviewDirectory.Value is { } directory)
        {
            var measurements = new { picked.ObjectId, picked.Units, picked.MetresPerUnit, picked.ModelSpans,
                picked.MetreSpans, picked.AreaM2 };
            ReviewFile.TryRecord(Path.Combine(directory, "site-selection"), measurements);
        }
        if (HasFloor)
        {
            var edits = setback ? (object)new { setback_m = ring } : new { propose_redline_m = ring };
            return await EditFloorSite(edits, setback, current, dispatched);
        }
        return await ValidateSiteLine(doc, ring, setback, current, dispatched);
    }

    private async Task<FloorSitePreview.PickedSiteCurve?> DrawSitePolyline(RhinoDoc doc, string label, Func<bool> current)
    {
        drawingSitePolyline = true;
        try
        {
            UpdateButtons();
            RhinoApp.WriteLine($"使用 Rhino Polyline 绘制{label}，最后选择 Close（闭合）。");
            var id = await NativeSitePolyline.DrawAsync(doc);
            if (id == null || !current()) return null;
            return FloorSitePreview.ReadSiteCurve(doc, doc.Objects.FindId(id.Value)?.Geometry as Rhino.Geometry.Curve, id.Value, label);
        }
        finally
        {
            drawingSitePolyline = false;
            if (!IsDisposed) UpdateButtons();
        }
    }

    private async Task<SitePickResult> EditFloorSite(object edits, bool setback, Func<bool> current, bool dispatched = true)
    {
        var outcome = await ApplyFloorAction("edit_site", edits, null, currentDecision: current);
        if (outcome != "已完成" || !current())
            return new(outcome == "已取消" ? "cancelled" : "rejected", Reason: status.Text ?? "本次选线未保存，可以重试。");
        if (session.FloorDraft.Value("site").Value("pending_redline_m").ValueKind == JsonValueKind.Array)
        {
            if (!dispatched) await CoordinateAsync("请核对当前首层草稿中待采用的用地红线。");
            return new("choice_required");
        }
        var doc = FloorDocument();
        var ring = setback ? SelectedSetback(doc) : SelectedSiteRedline(doc);
        return ring != null ? new("adopted", BoundarySelection.PolygonArea(ring))
            : new("rejected", Reason: "保存后的场地状态缺少本次边界，请重选。");
    }

    private async Task AfterSiteSelection(RhinoDoc doc)
    {
        DismissSuggestions();
        if (session.SiteDesignRequest != null && doc.RuntimeSerialNumber == session.Document)
            await ContinueSiteAnalysis();
    }

    private async Task<bool> AcceptSiteLine(RhinoDoc doc, double[][] ring, bool isSetback) =>
        (await ValidateSiteLine(doc, ring, isSetback, () => doc.RuntimeSerialNumber == RhinoDoc.ActiveDoc?.RuntimeSerialNumber)).Status == "adopted";

    private async Task<SitePickResult> ValidateSiteLine(RhinoDoc doc, double[][] ring, bool isSetback, Func<bool> current,
        bool dispatched = false)
    {
        if (session.Running != null) return new("cancelled", Reason: "当前有任务正在运行。");
        PrepareInput();
        VerifyRequestDocument(doc.RuntimeSerialNumber);
        session.Boundary?.VerifyDocument(doc);
        if (session.SiteFrame?.Document == doc.RuntimeSerialNumber) session.SiteFrame.VerifyDocument(doc);
        var land = isSetback ? SelectedSiteRedline(doc) : ring;
        var setback = isSetback ? ring : SelectedSetback(doc);
        var title = isSetback ? "已选择建筑退线" : "已选择用地红线";
        var owner = session;
        using var cancellation = new CancellationTokenSource();
        session.Running = cancellation;
        UpdateButtons();
        try
        {
            BoundarySelection frame;
            double? area;
            try
            {
                var bounds = await backend.InvokeAsync("site_bounds", new { redline = land, setback,
                    selected = isSetback ? "setback" : "redline", reuse_setback = !isSetback && setback != null }, false, _ => { },
                    cancellation.Token, reviewDirectory: reviewDirectory.Value);
                if (bounds.Value("setback_outside").ValueKind == JsonValueKind.True) setback = null;
                area = bounds.Number(isSetback ? "buildable_area_m2" : "site_area_m2");
                frame = WorldFrame(doc, setback ?? land!);
            }
            catch (InvalidOperationException error) when (RhinoDoc.ActiveDoc?.RuntimeSerialNumber == doc.RuntimeSerialNumber)
            {
                if (!dispatched)
                    ShowStatus("已收到轮廓，但未采用。" + error.Message);
                return new("rejected", Reason: error.Message);
            }
            cancellation.Token.ThrowIfCancellationRequested();
            if (IsDisposed || owner != session || owner.Running != cancellation || !current())
                return new("cancelled", Reason: "选线所属的会话、文档或待决版本已变更。");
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
            ResetSiteEntrySelection(doc, land, setback);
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
            return new("adopted", area);
        }
        finally { if (owner.Running == cancellation) owner.Running = null; if (!IsDisposed) UpdateButtons(); }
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
        var label = session.Report.String("design_scope") == "concept" ? "首层概念平面" : "单区方案";
        AddSiteMap($"{label} {(char)('A' + index)} · 生成结果", SelectedSiteRedline(doc), SelectedSetback(doc), layout, frame);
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
        AddSiteMapCard(snapshot);
    }

    private SiteMapCard AddSiteMapCard(JsonElement snapshot, bool readOnly = false, SiteMapCard? prior = null)
    {
        var current = readOnly ? prior : activeSiteMap;
        if (current != null && current.CanApplySetback(snapshot))
        {
            chat.ResizeTranscriptRow(() => current.UpdateSnapshot(snapshot));
            if (!readOnly) current.EnablePickActions(!HasActiveRequest);
            chat.Follow();
            return current;
        }
        var owner = session;
        SiteMapCard? card = null;
        Task Pick(bool setback)
        {
            if (IsDisposed || activeSiteMap != card || session != owner || historicalView != null ||
                owner.Document == 0 || RhinoDoc.ActiveDoc?.RuntimeSerialNumber != owner.Document)
                return Task.CompletedTask;
            return SafelyAsync(() => PickSiteFromEntry(setback, requireNewPick: true));
        }

        card = new SiteMapCard(snapshot, readOnly ? null : Pick);
        if (!readOnly)
        {
            activeSiteMap?.HidePickActions();
            activeSiteMap = card;
            card.EnablePickActions(!HasActiveRequest);
        }
        conversationArea.Enter();
        chat.Add(card);
        return card;
    }
}
