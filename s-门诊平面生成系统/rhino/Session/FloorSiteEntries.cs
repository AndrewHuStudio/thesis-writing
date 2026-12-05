using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private static bool IsEntrySelectionCommand(string command) =>
        command is "调整入口设置" or "选择入口类型" or "重新选择入口类型" ||
        Regex.IsMatch(command, "^(?:(?:我想|请|开始|现在|重新|帮我|在图上))*(?:选择|设置|标记|点选|录入)(?:关键的?)?(?:出入口|入口)(?:信息|位置|点位)?$");

    private IEnumerable<JsonElement> CurrentSiteEntries => HasFloor
        ? session.FloorDraft.Value("site").Items("entries")
        : session.SiteEntrySelection.ValueKind == JsonValueKind.Array
            ? session.SiteEntrySelection.EnumerateArray().ToArray() : [];

    private RhinoDoc EntryDocument()
    {
        if (HasFloor) return FloorDocument();
        if (RhinoDoc.ActiveDoc is { } doc && doc.RuntimeSerialNumber == session.SiteDocument &&
            doc.RuntimeSerialNumber == session.Document && session.SiteRedline != null && session.BuildingSetback != null)
        {
            session.SiteFrame?.VerifyDocument(doc);
            return doc;
        }
        throw new InvalidOperationException("请先在当前 Rhino 文档选定用地红线和建筑退线，再标记入口。");
    }

    private static JsonElement? EntryReturn(JsonElement card)
    {
        var briefing = card.Value("entry_return");
        if (briefing.ValueKind == JsonValueKind.Object) return briefing;
        if (card.Value("site_briefing").ValueKind != JsonValueKind.True) return null;
        var next = JsonNode.Parse(card.GetRawText())!.AsObject();
        next.Remove("site_access_choice");
        next.Remove("items");
        next["site_entries_offered"] = true;
        return JsonSerializer.SerializeToElement(next);
    }

    private void PresentSiteEntryPreview(RhinoDoc doc)
    {
        floorPreview.Set(doc, JsonSerializer.SerializeToElement(new
        {
            redline = new { ring_m = session.SiteRedline },
            setback = new { ring_m = session.BuildingSetback },
            entries = CurrentSiteEntries
        }), drawBoundaries: false);
    }

    private object SiteEntryRequest(string action, object[]? entries = null, Dictionary<string, double[]>? points = null) => new
    {
        action, site_entry_marking = true, site_redline = session.SiteRedline, building_setback = session.BuildingSetback,
        site_entry_selection = CurrentSiteEntries.ToArray(), history = session.ConversationHistory.ToArray(),
        entries, entry_points = points, clear_saved_entries = entries is { Length: 0 }
    };

    private async Task RequestSiteEntryTypes()
    {
        var doc = EntryDocument();
        UpdateDecisionCard();
        var card = session.PendingDecision;
        if (card.String("blocked_action") == "mark_floor_entries")
        {
            session.DecisionDeferred = false;
            revealDecision++;
            RenderDecisionCard();
            return;
        }
        if (card.Value("site_briefing").ValueKind != JsonValueKind.True && !CanRequestFloorEntryTypes)
        {
            ShowStatus("请先处理当前待决问题，再选择入口。");
            return;
        }
        var owner = session;
        var basis = DecisionBasis();
        await ExecuteAsync("requirements", SiteEntryRequest("suggest_entries"), false, result =>
        {
            if (owner != session || basis != DecisionBasis() || !SameFloorValue(card, session.PendingDecision))
                throw new StaleExecutionException("本次入口设置所用的场地已变更。");
            PresentSiteEntryPreview(doc);
            OfferFloorEntryTypes(result);
        }, showActivity: false);
    }

    private Task SaveSiteEntries(object[] entries, Dictionary<string, double[]> points, Func<bool> current, JsonElement decision) =>
        ExecuteAsync("requirements", SiteEntryRequest("confirm_entries", entries, points), false, result =>
        {
            var doc = EntryDocument();
            if (!current()) throw new StaleExecutionException("本次入口设置所用的场地已变更。");
            if (result.String("status") != "site_entries_marked" ||
                result.Value("site_entry_selection") is not { ValueKind: JsonValueKind.Array } marked)
                throw new InvalidOperationException("未收到有效的入口点位。");
            session.SiteEntrySelection = marked.Clone();
            floorEntryMarking = null;
            PresentSiteEntryPreview(doc);
            SetPendingDecision(decision);
        }, showActivity: false);

    private async Task CloseSiteEntries(bool finish)
    {
        var briefing = EntryReturn(session.PendingDecision);
        SetPendingDecision(briefing.GetValueOrDefault());
        if (!finish) return;
        if (!CurrentSiteEntries.Any())
        {
            chat.Explain("已结束入口点选。可以继续讨论场地，或随时发送「设置入口」。");
            return;
        }
        if (briefing.HasValue)
            await CoordinateAsync("已在图上标记入口，请结合这些点位继续分析场地。");
        else
            chat.Explain("入口点位已记在当前场地，拟定首层需求时会一并带入。");
    }

    private void ResetSiteEntrySelection(RhinoDoc doc, double[][]? redline, double[][]? setback)
    {
        if (JsonElement.DeepEquals(JsonSerializer.SerializeToElement(new[] { redline, setback }),
            JsonSerializer.SerializeToElement(new[] { session.SiteRedline, session.BuildingSetback }))) return;
        if (session.PendingDecision.String("blocked_action") == "mark_floor_entries")
            SetPendingDecision(EntryReturn(session.PendingDecision).GetValueOrDefault());
        session.SiteEntrySelection = default;
        floorEntryMarking = null;
        floorPreview.Set(doc, default, drawBoundaries: false);
    }
}
