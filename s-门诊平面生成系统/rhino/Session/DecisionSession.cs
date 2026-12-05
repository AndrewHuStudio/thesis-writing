using System.Security.Cryptography;
using System.Text.Json;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private readonly Panel decisionCardHost = new() { Padding = new Eto.Drawing.Padding(11, 0) };
    private int decisionHeightLimit = 350;
    private string? submittingDecision;
    private string? submittingDecisionVersion;
    private string? decisionError;
    private string? executingDecisionId;
    private int revealDecision;
    private string decisionToken = Guid.NewGuid().ToString("N");

    private string DecisionBasis(uint? savedDocument = null)
    {
        var document = RhinoDoc.ActiveDoc;
        var selected = session.Boundary?.Document == document?.RuntimeSerialNumber ? session.Boundary : null;
        var basis = new
        {
            document = savedDocument ?? document?.RuntimeSerialNumber,
            source = selected?.Source,
            geometry = selected?.SourceCrc,
            ring = selected?.Ring,
            entrance = session.EntranceEdge,
            site = SelectedSiteRedline(document),
            brief = session.BriefText,
            program = session.Program,
            floor = HasFloor ? (JsonElement?)session.FloorDraft : null,
            confirmed = session.Confirmed
        };
        var digest = Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(basis)));
        if (SelectedSetback(document) is { } setback)
            digest += "/" + Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(setback)));
        return session.PendingDecision.String("blocked_action") is "start_topology" or "revise_topology" or "generate_plan" or "review_topology_standards"
            && HasTopology ? digest + "/" + session.Topology.String("checksum") : digest;
    }

    private void RestoreDecisionCard(object snapshot, uint? savedDocument = null)
    {
        decisionError = null;
        decisionToken = Guid.NewGuid().ToString("N");
        if (LiveStateValues.Read(snapshot, "pendingDecision") is JsonElement { ValueKind: JsonValueKind.Object } saved)
        {
            var entryReturn = saved.Value("entry_return");
            if (saved.String("blocked_action") == "collect_entry_type" && entryReturn.ValueKind == JsonValueKind.Object)
                saved = entryReturn;
            session.PendingDecision = saved.Clone();
            session.DecisionBasis = LiveStateValues.Read(snapshot, "decisionBasis") as string;
            if (savedDocument != null && session.DecisionBasis == DecisionBasis(savedDocument))
                session.DecisionBasis = DecisionBasis();
            session.DecisionDeferred = LiveStateValues.Read(snapshot, "decisionDeferred") is true;
            session.DecisionDraft = LiveStateValues.Read(snapshot, "decisionDraft") as string ?? "";
            if (LiveStateValues.Read(snapshot, "floorDecisionAnswer") is JsonElement { ValueKind: JsonValueKind.Object } answer &&
                answer.String("id") == saved.String("id"))
                session.FloorDecisionAnswer = answer.Clone();
            if (LiveStateValues.Read(snapshot, "decisionReply") is true)
            {
                session.DecisionDraft = composer.Text ?? "";
                composer.Text = "";
            }
        }
        UpdateDecisionCard();
        if (session.PendingDecision.String("blocked_action") == "review_floor_entries" && floorEntryMarking == null)
            SetPendingDecision(default);
        if (session.PendingDecision.ValueKind != JsonValueKind.Object && HasTopology && TopologyRequirementsPending(session.Topology))
            OfferStandards("review_topology_standards", session.Topology.Value("requirements_review"));
        ReconcileDecisionTurns();
        if (floorCard is FloorStreamMessage { Active: true } row) BindFloorPrompt(row);
        if (session.PendingDecision.String("blocked_action") is "mark_floor_entries" or "review_floor_entries" &&
            session.PendingDecision.Value("inline_entry_name").ValueKind != JsonValueKind.True)
        {
            var owner = session;
            Eto.Forms.Application.Instance.AsyncInvoke(() =>
            {
                if (owner == session) _ = SafelyAsync(ReloadFloorEntryTypes);
            });
        }
    }

    private void ReconcileDecisionTurns()
    {
        foreach (var turn in chat.CurrentRows().OfType<CoordinatorTurn>())
            turn.ReconcileDecision(session.PendingDecision.String("id"));
    }

    private void RenderDecisionCard(bool resend = false)
    {
        var pending = session.PendingDecision;
        if (pending.Value("site_briefing").ValueKind == JsonValueKind.True &&
            pending.Value("site_access_choice").ValueKind != JsonValueKind.True) pending = default;
        if (decisionCardHost.Content is not DecisionCardView card)
        {
            if (pending.ValueKind != JsonValueKind.Object) return;
            card = new DecisionCardView(message => SafelyAsync(() => ReceiveDecisionMessage(message)), RestartDecisionCard,
                docked: true);
            decisionCardHost.Content = card;
            card.SetDockedHeightLimit(decisionHeightLimit);
        }
        var submitting = submittingDecision != null && submittingDecision == pending.String("id") &&
            submittingDecisionVersion == pending.String("version");
        card.Present(pending, session.DecisionDeferred, session.DecisionDraft, session.Running != null || pickingFloorEntries,
            submitting, decisionError, revealDecision, resend, decisionToken,
            FloorDecisionAnswerLabel(pending));
    }

    private string? FloorDecisionAnswerLabel(JsonElement pending)
    {
        var answer = session.FloorDecisionAnswer;
        if (answer.ValueKind != JsonValueKind.Object || answer.String("id") != pending.String("id")) return null;
        return answer.String("text") ?? pending.Items("options")
            .Where(option => option.String("id") == answer.String("option_id"))
            .Select(DecisionCardCopy.Label).FirstOrDefault();
    }

    private void RestartDecisionCard()
    {
        var prior = decisionCardHost.Content;
        decisionCardHost.Content = null;
        prior?.Dispose();
        RenderDecisionCard();
    }

    private void UpdateDecisionCard()
    {
        if (session.Running == null && session.PendingDecision.ValueKind == JsonValueKind.Object &&
            (session.PendingDecision.String("version") != null && !OwnsDispatch(session.PendingDecision) ||
             session.PendingDecision.String("id") != executingDecisionId && session.DecisionBasis != DecisionBasis()))
            SetPendingDecision(default);
        else RenderDecisionCard();
    }

    private void SetPendingDecision(JsonElement decision)
    {
        var priorOperation = session.PendingDecision.String("operation");
        var wasEditingEntries = session.PendingDecision.String("blocked_action") == "mark_floor_entries";
        var priorFloorBlock = FloorRequirementsDecisionPending;
        var priorEntryAvailable = CanRequestFloorEntryTypes;
        session.PendingDecision = decision.ValueKind == JsonValueKind.Object ? decision.Clone() : default;
        session.FloorDecisionAnswer = default;
        session.DecisionBasis = decision.ValueKind == JsonValueKind.Object ? DecisionBasis() : null;
        session.DecisionDeferred = false;
        session.DecisionDraft = "";
        decisionToken = Guid.NewGuid().ToString("N");
        retrySiteReceipt = null;
        ReconcileDecisionTurns();
        decisionError = null;
        RenderDecisionCard();
        if ((priorOperation != session.PendingDecision.String("operation") || priorFloorBlock != FloorRequirementsDecisionPending ||
             wasEditingEntries != (session.PendingDecision.String("blocked_action") == "mark_floor_entries") ||
             priorEntryAvailable != CanRequestFloorEntryTypes) &&
            floorCard is FloorStreamMessage { Active: true } row)
            BindFloorPrompt(row);
    }

    private async Task ReceiveDecisionMessage(JsonElement message)
    {
        var type = message.String("type");
        if (session.Running != null || pickingFloorEntries || submittingDecision != null || message.String("id") is not { } id ||
            id != session.PendingDecision.String("id") || message.String("version") != decisionToken)
        {
            if (type == "answer") RenderDecisionCard(resend: true);
            return;
        }
        if (type == "draft")
        {
            if (message.String("text") is { Length: <= 2000 } draft) session.DecisionDraft = draft;
            return;
        }
        if (session.DecisionBasis != DecisionBasis())
        {
            SetPendingDecision(default);
            return;
        }
        switch (type)
        {
            case "fold" when message.Value("folded").ValueKind is JsonValueKind.True or JsonValueKind.False:
                session.DecisionDeferred = message.Value("folded").GetBoolean();
                RenderDecisionCard();
                break;
            case "answer" when session.PendingDecision.String("blocked_action") == "mark_floor_entries" &&
                message.String("option") is "finish_entries" or "close_entries":
                var finish = message.String("option") == "finish_entries";
                if (HasFloor)
                {
                    SetPendingDecision(default);
                    if (finish) await ReviewSiteInChat();
                }
                else await CloseSiteEntries(finish);
                break;
            case "answer":
                if (HasFloor && session.FloorSavePath is { } path)
                {
                    try { FloorDraftFile.Verify(path, session.FloorDraft); }
                    catch (Exception error) when (error is IOException or JsonException)
                    {
                        SetPendingDecision(default);
                        chat.Explain("草稿文件已变更，请重新打开后再作决定。");
                        return;
                    }
                }
                if (FloorDecisionAnswerLabel(session.PendingDecision) != null)
                {
                    if (message.String("option") == "resume_floor_decision")
                        await AnswerDecisionAsync(id, session.FloorDecisionAnswer.String("option_id"),
                            session.FloorDecisionAnswer.String("text"), retry: true);
                    else RenderDecisionCard(resend: true);
                }
                else if (session.PendingDecision.String("version") != null)
                    await AnswerDispatch(message);
                else if (session.PendingDecision.String("blocked_action") is "mark_floor_entries" or "review_floor_entries")
                {
                    try
                    {
                        if (session.PendingDecision.String("blocked_action") == "mark_floor_entries") await AnswerEntryChoices(message);
                        else await ReviewFloorEntries(message);
                        if (id == session.PendingDecision.String("id")) RenderDecisionCard(resend: true);
                    }
                    catch (Exception error)
                    {
                        decisionError = error.Message;
                        RenderDecisionCard(resend: true);
                    }
                }
                else if (session.PendingDecision.String("blocked_action") is "review_site_standards" or "review_topology_standards" or "resolve_standard_conditions")
                    await AnswerStandardReview(message);
                else await AnswerDecisionAsync(id, message.String("option"), message.String("text"));
                break;
        }
    }

    private bool DecisionBlocks(string action)
    {
        UpdateDecisionCard();
        var blocked = session.PendingDecision.String("blocked_action");
        if (executingDecisionId != null && executingDecisionId == session.PendingDecision.String("id") && blocked == action)
            return false;
        if (!DispatchBlocks(session.PendingDecision, action) && blocked != action && !(blocked is "propose_floor" or "revise_floor" or "confirm_topology" or "start_topology" or "revise_topology" or
                "mark_floor_entries" or "review_floor_entries" or "collect_entry_type" or "review_site_standards" or "review_topology_standards" or "resolve_standard_conditions"
                && action is "confirm_topology" or "start_topology" or "revise_topology" or "generate_plan")) return false;
        session.DecisionDeferred = false;
        revealDecision++;
        RenderDecisionCard();
        ShowStatus(session.PendingDecision.Value("site_briefing").ValueKind == JsonValueKind.True &&
            session.PendingDecision.Value("site_access_choice").ValueKind != JsonValueKind.True
            ? "请先在聊天中核对场地条件。" : "请先回答上方的待决问题。");
        return true;
    }

    private async Task AnswerDecisionAsync(string id, string? option, string? custom, bool retry = false)
    {
        var pending = session.PendingDecision;
        var selected = pending.Items("options").FirstOrDefault(row => row.String("id") == option);
        var text = custom?.Trim() ?? (selected.ValueKind == JsonValueKind.Object ? DecisionCardCopy.Label(selected) : null);
        if (option != null && custom != null || string.IsNullOrWhiteSpace(text) || text.Length > 2000)
        {
            RenderDecisionCard(resend: true);
            return;
        }
        if (custom != null) session.DecisionDraft = custom;
        var answer = JsonSerializer.SerializeToElement(new { id, option_id = option, text = custom });
        if (pending.String("blocked_action") is "propose_floor" or "revise_floor")
        {
            session.FloorDecisionAnswer = answer;
            session.DecisionDeferred = false;
        }
        submittingDecision = id;
        decisionError = null;
        RenderDecisionCard();
        try
        {
            chat.Bottom();
            if (!retry) chat.Say(text, user: true);
            if (pending.String("blocked_action") == "site_next_step")
            {
                if (option == "upload")
                {
                    if (TryChooseBriefFile())
                    {
                        session.RecordExchange(text, "任务书已加入输入框。", false);
                        SetPendingDecision(default);
                    }
                }
                else
                {
                    SetPendingDecision(default);
                    if (option == "analyze")
                    {
                        session.RecordExchange(text, "已选择按场地拟定需求。", false);
                        await ContinueSiteAnalysis();
                    }
                    else await CoordinateAsync(text);
                }
                return;
            }
            var accepted = await CoordinateAsync(text, decisionAnswer: answer);
            if (!accepted && session.PendingDecision.String("id") == id)
                decisionError = FloorDecisionAnswerLabel(session.PendingDecision) != null
                    ? "本次修改尚未保存，已保留你的选择。"
                    : "答复尚未确认，可以重新提交。";
        }
        finally
        {
            submittingDecision = null;
            if (!IsDisposed) RenderDecisionCard();
        }
    }

    private bool ApplyDecisionResult(JsonElement result, bool applied = true)
    {
        var accepted = applied && result.String("decision_acknowledged") is { } id && id == session.PendingDecision.String("id");
        var next = result.Value("decision");
        var nextId = next.String("id");
        var focus = accepted && decisionCardHost.Content is DecisionCardView { HasKeyboardFocus: true };
        var clarification = result.String("status") == "awaiting_decision" &&
            result.String("decision_received") is { } received && received == session.PendingDecision.String("id") &&
            next.Value("clarification").ValueKind == JsonValueKind.True;
        if (accepted || applied || clarification || session.PendingDecision.ValueKind != JsonValueKind.Object ||
            session.PendingDecision.String("blocked_action") == "site_next_step")
        {
            if (nextId != null && (nextId != session.PendingDecision.String("id") ||
                next.String("version") != session.PendingDecision.String("version")))
                SetPendingDecision(next);
            else if (accepted && nextId == null)
                SetPendingDecision(default);
        }
        if (focus && nextId == null) composer.Focus();
        if (nextId != null && nextId == session.PendingDecision.String("id") &&
            result.String("decision_error") is { } error)
        {
            decisionError = error;
            RenderDecisionCard();
        }
        return accepted;
    }
}
