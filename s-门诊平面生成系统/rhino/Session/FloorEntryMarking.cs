using System.Text.Json;
using System.Text.Json.Nodes;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private sealed record FloorEntryChoice(string Id, string Name, string? Audience = null);
    private sealed record EntryMarking(uint Document, string? Path, FloorEntryChoice[] Choices, double Tolerance)
    {
        internal Dictionary<string, double[]> Points { get; } = new();
    }

    private EntryMarking? floorEntryMarking;
    private bool pickingFloorEntries;
    private bool FloorRequirementsDecisionPending =>
        session.PendingDecision.String("blocked_action") is "propose_floor" or "revise_floor" ||
        session.PendingDecision.Items("items").Any(item => item.String("blocked_action") is "propose_floor" or "revise_floor");

    private bool CanRequestFloorEntryTypes => !FloorRequirementsDecisionPending &&
        (session.PendingDecision.ValueKind != JsonValueKind.Object ||
         session.PendingDecision.String("blocked_action") is "site_next_step" or "mark_floor_entries" or "review_floor_entries" or "collect_entry_type");
    private bool NeedsFloorEntries => HasFloor && floorPreview.CanMark &&
        (floorEntryMarking != null || session.FloorDraft.Value("approvals").String("site") == null ||
        session.FloorDraft.Value("site").String("entry_policy") != "none" &&
        !session.FloorDraft.Value("site").Items("entries").Any(entry => entry.String("status") == "confirmed"));

    private Task RequestFloorEntryTypes()
    {
        if (!HasFloor) return RequestSiteEntryTypes();
        if (!floorPreview.CanMark)
        {
            ShowStatus("请先选定或核对建筑退线，再标记平面入口。");
            return Task.CompletedTask;
        }
        UpdateDecisionCard();
        if (session.PendingDecision.String("blocked_action") == "mark_floor_entries")
        {
            if (session.PendingDecision.Value("inline_entry_name").ValueKind != JsonValueKind.True)
                return ReloadFloorEntryTypes();
            session.DecisionDeferred = false;
            revealDecision++;
            RenderDecisionCard();
            return Task.CompletedTask;
        }
        if (!CanRequestFloorEntryTypes)
        {
            ShowStatus("请先处理当前待决问题，再选择平面入口类型。");
            return Task.CompletedTask;
        }
        return FloorAction("suggest_entries");
    }

    private Task ReloadFloorEntryTypes()
    {
        var owner = session;
        var card = owner.PendingDecision;
        if (IsDisposed || HasActiveRequest || !HasFloor || !floorPreview.CanMark ||
            card.String("blocked_action") is not ("mark_floor_entries" or "review_floor_entries"))
            return Task.CompletedTask;
        return ApplyFloorAction("suggest_entries", null, null,
            currentDecision: () => owner == session && SameFloorValue(card, session.PendingDecision));
    }

    private void OfferFloorEntryTypes(JsonElement result)
    {
        if (result.String("status") != "entry_suggestions" || result.Number("entry_tolerance_m") is not { } tolerance ||
            !double.IsFinite(tolerance) || tolerance <= 0)
            throw new InvalidOperationException("未收到有效的入口建议，请更新 MediPlan 后端后重试。");
        var card = session.PendingDecision;
        var deferred = session.DecisionDeferred;
        var typedName = session.DecisionDraft;
        var existing = result.Items("entry_suggestions").Select(row => new
        {
            id = row.String("id"), name = row.String("name"), audience = row.String("audience"),
            marked = row.Value("reusable").ValueKind == JsonValueKind.True
        }).ToArray();
        var additions = card.Items("entry_options").Where(row => row.String("id") is { Length: 38 } &&
            existing.All(option => option.name != row.String("name")))
            .Select(row => new { id = row.String("id"), name = row.String("name"), audience = row.String("audience"), marked = false });
        SetPendingDecision(JsonSerializer.SerializeToElement(new
        {
            id = card.String("blocked_action") == "mark_floor_entries" ? card.String("id") : Guid.NewGuid().ToString("N"),
            blocked_action = "mark_floor_entries",
            question = "首层需要哪些入口？",
            entry_options = existing.Concat(additions).OrderByDescending(row => row.marked),
            entry_tolerance_m = tolerance,
            autosave_entries = true,
            inline_entry_name = true,
            entry_return = EntryReturn(card)
        }));
        if (card.String("blocked_action") == "mark_floor_entries" && (deferred || typedName.Length > 0))
        {
            session.DecisionDraft = typedName;
            session.DecisionDeferred = deferred;
            RenderDecisionCard(resend: true);
        }
    }

    private async Task AnswerEntryChoices(JsonElement message)
    {
        var card = session.PendingDecision;
        var action = message.String("option");
        if (action == "none")
        {
            DeferFloorEntries();
            return;
        }
        if (action == "new_entry")
        {
            await AddFloorEntry(message.String("text"));
            return;
        }
        var next = JsonNode.Parse(card.GetRawText())!.AsObject();
        if (action is not ("adopt" or "decline") || message.String("entry") is not { } id) return;
        var rows = next["entry_options"]!.AsArray();
        var row = rows.FirstOrDefault(row => row?["id"]?.ToString() == id);
        if (row == null) throw new InvalidOperationException("入口不在当前建议中。");

        var owner = session;
        var draft = owner.FloorDraft;
        var ids = CurrentSiteEntries.Where(row => row.String("status") == "confirmed")
            .Select(row => row.String("id")).OfType<string>().ToHashSet();
        var wasSaved = ids.Contains(id);
        var setting = action == "adopt";
        if (!setting && !wasSaved) return;
        if (setting) ids.Add(id);
        else ids.Remove(id);

        var doc = EntryDocument();
        var prior = floorEntryMarking;
        row["marked"] = setting;
        row["reusable"] = setting;
        row.AsObject().Remove("choice");
        if (setting != wasSaved)
        {
            rows.Remove(row);
            rows.Insert(ids.Count - (setting ? 1 : 0), row);
        }
        var decision = JsonSerializer.SerializeToElement(next);
        var marking = BuildFloorEntryMarking(decision, ids);
        floorEntryMarking = marking;
        bool Current() => !IsDisposed && owner == session && doc.RuntimeSerialNumber == RhinoDoc.ActiveDoc?.RuntimeSerialNumber &&
            SameFloorValue(draft, session.FloorDraft) && SameFloorValue(card, session.PendingDecision);
        try
        {
            if (setting && !MarkFloorEntries(id, PickEntryOnSetback, showProgress: false)) return;
            var entries = marking.Choices.Select(choice => new { id = choice.Id, name = choice.Name, audience = choice.Audience }).ToArray();
            if (HasFloor)
                await ApplyFloorAction("confirm_entries", new { entries, entry_points = marking.Points, clear_saved_entries = ids.Count == 0 },
                    null, currentDecision: Current, entryDecisionAfterSave: decision);
            else
                await SaveSiteEntries(entries, marking.Points, Current, decision);
        }
        finally
        {
            if (Current() && ReferenceEquals(floorEntryMarking, marking))
            {
                floorEntryMarking = prior;
                if (prior == null) floorPreview.SetPendingEntries([], doc);
                else RefreshFloorEntryPreview(doc);
            }
        }
    }

    private void DeferFloorEntries()
    {
        session.DecisionDeferred = true;
        RenderDecisionCard(resend: true);
    }

    private async Task AddFloorEntry(string? value)
    {
        var name = value?.Trim() ?? "";
        if (name.Length is < 1 or > 80)
            throw new InvalidOperationException("请填写 1–80 字的入口名称。");
        var card = JsonNode.Parse(session.PendingDecision.GetRawText())!.AsObject();
        var rows = card["entry_options"]!.AsArray();
        if (rows.Count >= 24 || rows.Any(row => row?["name"]?.ToString() == name))
            throw new InvalidOperationException("入口名称重复或已达到上限。");
        var id = $"entry-{Guid.NewGuid():N}";
        rows.Add(JsonSerializer.SerializeToNode(new { id, name }));
        SetPendingDecision(JsonSerializer.SerializeToElement(card));
        await AnswerEntryChoices(JsonSerializer.SerializeToElement(new { option = "adopt", entry = id }));
    }

    private EntryMarking BuildFloorEntryMarking(JsonElement decision, HashSet<string> ids)
    {
        var doc = EntryDocument();
        var choices = decision.Items("entry_options").Where(row => row.String("id") is { } id && ids.Contains(id))
            .Select(row => floorEntryMarking?.Choices.FirstOrDefault(choice => choice.Id == row.String("id")) ??
                new FloorEntryChoice(row.String("id")!, row.String("name")!, row.String("audience"))).ToList();
        if (choices.Count != ids.Count) throw new InvalidOperationException("入口建议已变更，请重新选择。");
        if (choices.Count > 24 || choices.Select(row => row.Name).Distinct().Count() != choices.Count)
            throw new InvalidOperationException("请选择 1–24 个名称不同的平面入口。");
        if (!floorPreview.CanMark) throw new InvalidOperationException("请先选定或核对建筑退线。");
        return new EntryMarking(doc.RuntimeSerialNumber, session.FloorSavePath, choices.ToArray(),
            decision.Number("entry_tolerance_m")!.Value);
    }

    private double[]? MarkedFloorEntry(EntryMarking marking, string id)
    {
        if (marking.Points.TryGetValue(id, out var point) && floorPreview.OnSetback(point, marking.Tolerance))
            return point;
        var saved = CurrentSiteEntries.FirstOrDefault(row => row.String("id") == id && row.String("status") == "confirmed");
        if (saved.Value("point_m").ValueKind != JsonValueKind.Array) return null;
        var savedPoint = BoundarySelection.Coordinates(saved.Value("point_m"));
        return floorPreview.OnSetback(savedPoint, marking.Tolerance) ? savedPoint : null;
    }

    private double[]? PickEntryOnSetback(string name, int index, int total) =>
        floorPreview.PickEntry(name, index, total, GetWithBoundaryFrame);

    private void PickFloorEntries(string? reselect = null) => MarkFloorEntries(reselect, PickEntryOnSetback);

    private bool MarkFloorEntries(string? reselect, Func<string, int, int, double[]?> pick, bool showProgress = true)
    {
        if (pickingFloorEntries || session.Running != null || floorEntryMarking is not { } marking) return false;
        var draft = session.FloorDraft;
        var doc = EntryDocument();
        var basis = DecisionBasis();
        if (!floorPreview.CanMark) throw new InvalidOperationException("请先选定或核对建筑退线。");
        pickingFloorEntries = true;
        var picked = false;
        if (showProgress) ShowEntryProgress(marking);
        else RenderDecisionCard();
        if (floorCard != null) floorCard.Enabled = false;
        try
        {
            for (var i = 0; i < marking.Choices.Length; i++)
            {
                var choice = marking.Choices[i];
                if (reselect == null ? MarkedFloorEntry(marking, choice.Id) != null : choice.Id != reselect) continue;
                var point = pick(choice.Name, i + 1, marking.Choices.Length);
                if (!ReferenceEquals(floorEntryMarking, marking) || !SameFloorValue(draft, session.FloorDraft) ||
                    basis != DecisionBasis())
                    throw new InvalidOperationException("本次点选所用的草稿已变更，请核对当前建筑退线。");
                EntryDocument();
                if (point == null)
                {
                    ShowStatus("入口标记已暂停。");
                    break;
                }
                if (marking.Choices.Any(other => other.Id != choice.Id &&
                    MarkedFloorEntry(marking, other.Id) is { } p &&
                    (p[0] - point[0]) * (p[0] - point[0]) + (p[1] - point[1]) * (p[1] - point[1]) <=
                    marking.Tolerance * marking.Tolerance))
                {
                    ShowStatus("不同平面入口的位置重合，请重新点选。");
                    break;
                }
                marking.Points[choice.Id] = point;
                picked = true;
                RefreshFloorEntryPreview(doc);
                if (showProgress) ShowEntryProgress(marking);
                ShowStatus("");
            }
        }
        catch (Exception error) { ShowStatus(error.Message); }
        finally
        {
            pickingFloorEntries = false;
            if (!IsDisposed && doc.RuntimeSerialNumber == RhinoDoc.ActiveDoc?.RuntimeSerialNumber &&
                ReferenceEquals(floorEntryMarking, marking) && SameFloorValue(draft, session.FloorDraft))
            {
                if (showProgress) ShowEntryProgress(marking);
                else RenderDecisionCard();
                if (floorCard != null) floorCard.Enabled = session.Running == null;
            }
        }
        return picked;
    }

    private void RefreshFloorEntryPreview(RhinoDoc doc)
    {
        if (floorEntryMarking is not { } m) return;
        if (doc.RuntimeSerialNumber != m.Document || session.FloorSavePath != m.Path)
        {
            floorEntryMarking = null;
            return;
        }
        var site = session.FloorDraft.Value("site");
        var blocked = new[] { "pending_redline_m", "pending_setback_m", "pending_footprint_m" }
            .Any(key => site.Value(key).ValueKind == JsonValueKind.Array);
        if (!blocked)
            foreach (var (id, point) in m.Points.ToArray())
                if (!floorPreview.OnSetback(point, m.Tolerance)) m.Points.Remove(id);
        floorPreview.SetPendingEntries(m.Choices.Where(c => m.Points.ContainsKey(c.Id))
            .Select(c => (c.Id, c.Name, m.Points[c.Id])), doc);
    }

    private void RestoreEntryMarking(object snapshot)
    {
        if (!HasFloor || !floorPreview.CanMark || RhinoDoc.ActiveDoc is not { } doc ||
            LiveStateValues.Read(snapshot, "entryMarking") is not JsonElement value ||
            value.String("version") != session.FloorVersion || value.String("path") != session.FloorSavePath ||
            value.Number("tolerance") is not { } tolerance || !double.IsFinite(tolerance) || tolerance <= 0) return;
        var choices = value.Items("choices").Select(row => new FloorEntryChoice(row.String("Id")!, row.String("Name")!,
            row.String("Audience"))).ToArray();
        var marking = new EntryMarking(doc.RuntimeSerialNumber, session.FloorSavePath, choices, tolerance);
        foreach (var choice in choices)
            if (value.Value("points").Value(choice.Id) is { ValueKind: JsonValueKind.Array } point)
                marking.Points[choice.Id] = BoundarySelection.Coordinates(point);
        floorEntryMarking = marking;
        RefreshFloorEntryPreview(doc);
    }

    private Task SubmitFloorEntries(bool showProgress = true)
    {
        if (pickingFloorEntries || session.Running != null || floorEntryMarking is not { } m)
            return Task.CompletedTask;
        var doc = FloorDocument();
        RefreshFloorEntryPreview(doc);
        if (!ReferenceEquals(m, floorEntryMarking) || !floorPreview.CanMark ||
            m.Choices.Any(choice => MarkedFloorEntry(m, choice.Id) == null))
        {
            ShowStatus("请核对当前建筑退线并标完所选入口。");
            if (showProgress && ReferenceEquals(m, floorEntryMarking) && floorPreview.CanMark) ShowEntryProgress(m);
            return Task.CompletedTask;
        }
        return SaveEntryPlan(m.Choices, m.Points);
    }

    private async Task SaveEntryPlan(FloorEntryChoice[] selected, Dictionary<string, double[]> points)
    {
        var outcome = await ApplyFloorAction("confirm_entries", new
        {
            entries = selected.Select(row => new { id = row.Id, name = row.Name, audience = row.Audience }),
            entry_points = points, no_entries = selected.Length == 0, history = session.ConversationHistory.ToArray()
        }, null, PendingFloorReviewTurn);
        if (outcome != "已完成") return;
        if (session.PendingDecision.String("blocked_action") == "mark_floor_entries") SetPendingDecision(default);
        await ResumeFloorTopologyReview();
    }

    private void ShowEntryProgress(EntryMarking marking)
    {
        var entries = marking.Choices.Select(c => new { id = c.Id, name = c.Name,
            marked = MarkedFloorEntry(marking, c.Id) != null }).ToArray();
        SetPendingDecision(JsonSerializer.SerializeToElement(new
        {
            id = Guid.NewGuid().ToString("N"), blocked_action = "review_floor_entries",
            question = $"已标记 {entries.Count(row => row.marked)}/{entries.Length}",
            reason = "沿建筑退线标记入口，箭头尖端表示落点。", entry_progress = entries
        }));
    }

    private async Task ReviewFloorEntries(JsonElement message)
    {
        if (floorEntryMarking is not { } marking) return;
        switch (message.String("option"))
        {
            case "continue": PickFloorEntries(); break;
            case "confirm": await SubmitFloorEntries(); break;
            case "mark" when message.String("entry") is { } id && marking.Choices.Any(c => c.Id == id):
                PickFloorEntries(id);
                if (marking.Choices.All(choice => MarkedFloorEntry(marking, choice.Id) != null))
                    await SubmitFloorEntries();
                break;
        }
    }
}
