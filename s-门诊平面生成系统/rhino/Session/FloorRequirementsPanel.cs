using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using Eto.Drawing;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private readonly FloorSitePreview floorPreview = new();
    private Panel? floorCard;
    private readonly ButtonMenuItem resumeFloor = new() { Text = "打开首层需求草稿" };
    private static readonly JsonSerializerOptions FloorJson = new()
        { WriteIndented = true, Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };
    private static string DraftDirectory => Path.Combine(Environment.GetFolderPath(
        Environment.SpecialFolder.LocalApplicationData), "OutpatientRhino", "drafts");

    private bool HasFloor => session.FloorDraft.ValueKind == JsonValueKind.Object;
    private RhinoDoc FloorDocument(bool verifyFile = true)
    {
        var doc = RhinoDoc.ActiveDoc;
        if (doc == null || doc.RuntimeSerialNumber != session.FloorDocument)
            throw new InvalidOperationException("请回到这份首层需求关联的 Rhino 文档，或在当前文档打开草稿。");
        if (verifyFile && HasFloor && session.FloorSavePath is { } path) FloorDraftFile.Verify(path, session.FloorDraft);
        return doc;
    }

    private void ClearFloor()
    {
        ClearTopology();
        if (floorCard is FloorStreamMessage previous) previous.Archive("这份需求草稿已结束，保留以上结果供回看");
        presentedFloorDraft = default;
        briefAnalysis?.SetFloorResult(null);
        briefAnalysis = null;
        floorCard = null;
        floorEntryMarking = null;
        session.FloorDraft = session.SiteReview = default;
        session.SiteReviewFloorVersion = session.FloorSavePath = null;
        floorPreview.Enabled = false;
        RhinoDoc.ActiveDoc?.Views.Redraw();
    }

    private void BeginFloor(JsonElement draft, RhinoDoc doc, RequirementAnalysisCard owner, bool preserveMaterials = false,
        string? savedPath = null, bool showCard = true)
    {
        var target = savedPath ?? Path.Combine(DraftDirectory, $"首层需求-{DateTime.Now:yyyyMMdd-HHmmss}-{Guid.NewGuid():N}.json");
        if (savedPath == null)
        {
            Directory.CreateDirectory(DraftDirectory);
            FloorDraftFile.Save(target, draft, default, FloorJson);
        }
        ClearFloor();
        if (!preserveMaterials) SetBrief("", draft.Value("source").String("name") ?? "首层任务书");
        RetireDraft();
        ClearPlan();
        session.Program = null;
        session.Confirmed = false;
        session.Boundary = preview.Boundary = null;
        session.SiteFrame = null;
        session.SiteRedline = session.BuildingSetback = null;
        session.SiteEntrySelection = default;
        preview.SetSite(null, null, null);
        session.EntranceEdge = null;
        preview.Enabled = false;
        RemoveBoundaryCard();
        session.FloorDocument = doc.RuntimeSerialNumber;
        briefAnalysis = owner;
        session.FloorSavePath = target;
        ApplyFloorPreview(doc, draft, zoom: true, showCard);
    }

    private void AcceptFloor(JsonElement draft, bool confirmedEntries = false, bool showCard = true)
    {
        var doc = FloorDocument();
        Directory.CreateDirectory(DraftDirectory);
        if (session.FloorSavePath == null) throw new InvalidOperationException("缺少本地草稿路径。");
        FloorDraftFile.Save(session.FloorSavePath, draft, session.FloorDraft, FloorJson);
        if (confirmedEntries)
        {
            floorEntryMarking = null;
            if (session.PendingDecision.String("blocked_action") == "review_floor_entries") SetPendingDecision(default);
        }
        ApplyFloorPreview(doc, draft, zoom: false, showCard: showCard && !confirmedEntries);
        if (confirmedEntries) RefreshFloorPrompt(draft);
        if (showCard && floorPreview.CanMark && floorEntryMarking is { } marking &&
            session.PendingDecision.String("blocked_action") is null or "review_floor_entries")
            ShowEntryProgress(marking);
    }

    private void PresentFloor(RhinoDoc doc, JsonElement draft, bool zoom) => ApplyFloorPreview(doc, draft, zoom, true);

    private void ApplyFloorPreview(RhinoDoc doc, JsonElement draft, bool zoom, bool showCard)
    {
        if (HasFloor && !JsonElement.DeepEquals(session.FloorDraft, draft)) InvalidateDesign();
        session.FloorDraft = draft.Clone();
        floorPreview.Set(doc, draft.Value("site"));
        RefreshFloorEntryPreview(doc);
        if (zoom && floorPreview.Frame is { } f)
        {
            ZoomBoundary(doc, f);
            if (doc.Views.ActiveView?.ActiveViewport is { } viewport)
            {
                var screen = f.Ring.Select(point => viewport.WorldToClient(f.ToModel(point))).ToArray();
                var width = screen.Max(p => p.X) - screen.Min(p => p.X);
                var height = screen.Max(p => p.Y) - screen.Min(p => p.Y);
                var margin = Math.Min(46, Math.Min(viewport.Size.Width, viewport.Size.Height) * .25);
                if (width > 0 && height > 0 && margin > 0)
                    viewport.Magnify(Math.Min(.93, Math.Min((viewport.Size.Width - 2 * margin) / width,
                        (viewport.Size.Height - 2 * margin) / height)), false);
            }
        }
        if (showCard) ShowFloorCard();
        UpdateButtons();
    }

    private async Task OpenFloorDraft()
    {
        var doc = RhinoDoc.ActiveDoc ?? throw new InvalidOperationException("请打开 Rhino 文档。");
        using var dialog = new OpenFileDialog { Title = "打开首层需求草稿" };
        if (Directory.Exists(DraftDirectory)) dialog.Directory = new Uri(DraftDirectory + Path.DirectorySeparatorChar);
        dialog.Filters.Add(new FileFilter("需求草稿", ".json"));
        if (dialog.ShowDialog(composer) != DialogResult.Ok) return;
        await ResumeFloorAsync(dialog.FileName, doc);
    }

    private async Task ResumeFloorAsync(string path, RhinoDoc doc)
    {
        if (session.Running != null) return;
        PrepareInput();
        VerifyRequestDocument(doc.RuntimeSerialNumber);
        using var json = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
        var draft = json.RootElement.Clone();
        var turn = NewLocalTurn();
        var owner = turn.RequirementLog("resume");
        var outcome = await ExecuteAsync("requirements", new { action="resume", draft }, false, result =>
        {
            if (doc.RuntimeSerialNumber != RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
                throw new InvalidOperationException("已切换文档，请重新打开草稿。");
            var managed = string.Equals(Path.GetDirectoryName(Path.GetFullPath(path)), DraftDirectory,
                                        StringComparison.OrdinalIgnoreCase);
            var current = result.GetProperty("draft");
            if (managed) FloorDraftFile.Save(path, current, draft, FloorJson);
            BeginFloor(current, doc, owner, savedPath: managed ? path : null);
        }, analysis: owner, analysisStep: "resume", turn: turn);
        turn.Finish(outcome);
        if (outcome == "已完成" && NeedsFloorEntries) await RequestFloorEntryTypes();
    }

    private Task FloorAction(string action, object? edits = null) => ApplyFloorAction(action, edits, null);

    private async Task<string> ApplyFloorAction(string action, object? edits, JsonElement? topologyTask, CoordinatorTurn? turn = null,
        Func<bool>? currentDecision = null, JsonElement entryDecisionAfterSave = default)
    {
        if (session.Running != null || (action == "release" && DecisionBlocks("confirm_topology")))
            return "未执行";
        var doc = FloorDocument();
        var hasPacket = session.TopologyInput.String("schema_version") == "floor_topology_input.v1";
        if (action == "export" && hasPacket)
        {
            SavePacket(session.TopologyInput);
            return "已完成";
        }
        if (action == "release" && hasPacket)
        {
            if (!HasTopology)
            {
                await StartFloorTopology(session.TopologyInput, task: topologyTask, turn: turn);
                return "已完成";
            }
            if (topologyTask?.String("focus") is { Length: > 0 } focus)
            {
                await ReviseTopology(focus, topologyTask, turn);
                return "已完成";
            }
            OpenTopology();
            return "已完成";
        }
        if (action == "export") action = "receive";
        var request = new Dictionary<string, object?> { ["action"] = action, ["draft"] = session.FloorDraft };
        if (action is "suggest_entries" or "confirm_entries") request["history"] = session.ConversationHistory.ToArray();
        if (action is "confirm_standards" or "review_standard" && CurrentReference("standards") is { } standards)
            request["standards"] = standards;
        if (action == "select_cases" && CurrentReference("cases") is { } cases)
            request["cases"] = cases;
        if (edits != null)
            foreach (var field in JsonSerializer.SerializeToElement(edits).EnumerateObject())
                request[field.Name] = field.Value.Clone();
        var entryAction = action is "suggest_entries" or "confirm_entries";
        var ownTurn = !entryAction && turn == null;
        if (ownTurn) turn = NewLocalTurn();
        var owner = entryAction ? null : turn?.RequirementLog(action);
        JsonElement handoff = default;
        var outcome = await ExecuteAsync("requirements", request, false, result =>
        {
            if (currentDecision?.Invoke() == false || doc.RuntimeSerialNumber != RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
                throw new InvalidOperationException("已切换文档，原草稿仍保存在本机。");
            if (action == "suggest_entries")
            {
                FloorDocument();
                OfferFloorEntryTypes(result);
            }
            else if (action is "retrieve_standards" or "recommend_cases")
                StoreReferenceResult(result);
            else if (result.Value("draft").ValueKind == JsonValueKind.Object)
            {
                if (owner != null) briefAnalysis = owner;
                AcceptFloor(result.GetProperty("draft"), confirmedEntries: action == "confirm_entries");
                if (entryDecisionAfterSave.ValueKind == JsonValueKind.Object) SetPendingDecision(entryDecisionAfterSave);
                if (action is "edit_site" or "clear_redline" or "suggest_redline") RecordFloorSiteChange(request);
            }
            if (result.Value("handoff") is { ValueKind: JsonValueKind.Object } packet)
                handoff = packet.Clone();
        }, analysis: owner, analysisStep: action, turn: entryAction ? null : turn, showActivity: !entryAction);
        if (currentDecision == null && outcome == "未完成" && action == "edit_site" &&
            doc.RuntimeSerialNumber == RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
        {
            var candidate = new[] { "setback_m", "propose_redline_m", "redline_m", "footprint_m" }
                .FirstOrDefault(key => request.TryGetValue(key, out var value) && value is JsonElement { ValueKind: JsonValueKind.Array });
            if (candidate != null)
                AddSiteMap("本次选线未采用 · 详见需求分析记录", Ring(session.FloorDraft.Value("site").Value("redline").Value("ring_m")),
                    SelectedSetback(doc), pending: Ring((JsonElement)request[candidate]!), pendingLabel: "本次所选边界");
        }
        try
        {
            if (handoff.ValueKind == JsonValueKind.Object)
            {
                if (action == "receive") SavePacket(handoff);
                else
                {
                    session.TopologyInput = handoff.Clone();
                    await StartFloorTopology(handoff, task: topologyTask, turn: turn);
                }
            }
        }
        finally
        {
            if (ownTurn)
            {
                var status = turn!.LastDesignOutcome ?? outcome;
                turn.Finish(status);
            }
        }
        if (currentDecision == null && ownTurn && action == "edit_site" && outcome == "已完成" && !IsDisposed &&
            doc.RuntimeSerialNumber == RhinoDoc.ActiveDoc?.RuntimeSerialNumber &&
            request.Keys.Any(key => key is "propose_redline_m" or "redline_m" or "redline_choice" or "setback_m"))
        {
            if (session.FloorDraft.Value("site").Value("pending_redline_m").ValueKind == JsonValueKind.Array)
                await CoordinateAsync("请核对当前首层草稿中待采用的用地红线。", siteAnalysis: false);
            else if (floorEntryMarking != null && floorPreview.CanMark) ShowEntryProgress(floorEntryMarking);
            else await AfterSiteSelection(doc);
        }
        return outcome;
    }

    private void SavePacket(JsonElement packet)
    {
        using var dialog = new SaveFileDialog { Title="保存空间拓扑设计输入", FileName="首层需求交接.json" };
        dialog.Filters.Add(new FileFilter("JSON", ".json"));
        if (dialog.ShowDialog(composer) == DialogResult.Ok)
            File.WriteAllText(dialog.FileName, JsonSerializer.Serialize(packet, FloorJson), new UTF8Encoding(false));
    }

    private void InspectFloor() => InspectFloor(session.FloorDraft);

    private void InspectFloor(JsonElement draft)
    {
        static string Basis(JsonElement row)
        {
            var evidence = row.Value("composition_basis");
            var numeric = row.Value("composition_area_basis");
            var primary = evidence.String("label") is { } label ? $"{label}　{evidence.String("reason")}" : row.String("source") ?? "";
            return numeric.String("label") is { } area ? $"{primary}　数量 / 面积依据 {area}　{numeric.String("reason")}" : primary;
        }
        var lines = new List<string>();
        foreach (var d in draft.Items("departments"))
        {
            lines.Add($"{d.String("id")}　{d.String("name")}　净面积 {d.Number("net_m2")} m² / 建面 {d.Number("gross_m2")} m²");
            if (d.Value("composition_basis").ValueKind == JsonValueKind.Object) lines.Add($"  {Basis(d)}");
            foreach (var r in draft.Items("spaces").Where(r => r.String("department") == d.String("id")))
                lines.Add($"  {r.String("id")}　{r.String("name")}　{r.Number("count")} 处 × {r.Number("target_net_m2")} m²　{Basis(r)}");
        }
        foreach (var r in draft.Items("relations")) lines.Add($"{r.String("subject")}　{r.String("statement")}");
        foreach (var r in draft.Items("route_tasks"))
        {
            var basis = r.Value("composition_basis").ValueKind == JsonValueKind.Object ? $"　{Basis(r)}" : "";
            lines.Add($"{r.String("name")}　{r.String("instructions")}{basis}");
        }
        foreach (var r in draft.Items("design_notes").Where(r => r.Value("composition_basis").ValueKind == JsonValueKind.Object))
            lines.Add($"{r.String("text")}　{Basis(r)}");
        foreach (var r in draft.Items("pending")) lines.Add($"{r.String("owner")}待确认　{r.String("question")}");
        using var dialog = new Dialog { Title="首层空间配置与运行要求", ClientSize=new Size(740,580) };
        dialog.Content = new TextArea { Text=string.Join(Environment.NewLine, lines), ReadOnly=true, Wrap=true };
        dialog.ShowModal(composer);
    }

    private async Task ReviseFloorSpace()
    {
        using var dialog = new Dialog<bool> { Title="更正首层空间配置", ClientSize=new Size(420,320) };
        var rows = session.FloorDraft.Items("spaces").ToArray();
        if (rows.Length == 0) return;
        var space = new DropDown();
        foreach (var row in rows) space.Items.Add($"{row.String("id")}　{row.String("name")}");
        var count = new TextBox();
        var area = new TextBox();
        var reason = new TextBox { PlaceholderText="任务书更正或委托方确认依据" };
        space.SelectedIndexChanged += (_,_) =>
        {
            if (space.SelectedIndex < 0) return;
            var row = rows[space.SelectedIndex];
            count.Text = row.Number("count")?.ToString() ?? "";
            area.Text = row.Number("target_net_m2")?.ToString() ?? "";
        };
        space.SelectedIndex = 0;
        var apply = ButtonFor("保存并重算面积");
        apply.Click += (_,_) => dialog.Close(true);
        var form = ChatLayout.Column();
        foreach (Control field in new Control[] {space, Note("数量（处）"), count, Note("单处目标净面积（m²）"), area, reason, apply})
            form.Items.Add(field);
        dialog.Content = form;
        if (!dialog.ShowModal(composer)) return;
        if (!int.TryParse(count.Text, out int qty) || !double.TryParse(area.Text, out double sqm) || !double.IsFinite(sqm))
            throw new InvalidOperationException("请输入整数数量和数值面积。");
        await FloorAction("revise_space", new { space_id=rows[space.SelectedIndex].String("id"), count=qty,
            target_net_m2=sqm, reason=reason.Text });
    }


    private Task PickFloorRedline() => PickSiteRedline();
    private Task PickSiteRedline() => PickSiteFromEntry(false, false);
    private Task PickSetback() => PickSiteFromEntry(true, SelectedSiteRedline(RhinoDoc.ActiveDoc) != null);
}
