using System.Text.Json;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private object? retrySiteReceipt;

    private bool OwnsDispatch(JsonElement pending) =>
        pending.String("session_id") == session.SessionId &&
        pending.Number("document_id") == session.Document &&
        session.Document == RhinoDoc.ActiveDoc?.RuntimeSerialNumber;

    private static bool DispatchBlocks(JsonElement pending, string action) =>
        pending.Value("site_briefing").ValueKind == JsonValueKind.True &&
            action is "propose_floor" or "start_topology" or "revise_topology" or "confirm_topology" or "generate_plan" ||
        pending.String("operation") != null && action is "start_topology" or "revise_topology" or "confirm_topology" or "generate_plan" ||
        pending.Items("items").Any(item => item.String("blocked_action") == action);

    private async Task AnswerDispatch(JsonElement message, bool requireNewPick = false)
    {
        var pending = session.PendingDecision;
        if (!OwnsDispatch(pending) || pending.String("id") is not { } id || pending.String("request") is not { } goal)
            return;
        var owner = session;
        var version = pending.String("version");
        bool Current() => !IsDisposed && owner == session && OwnsDispatch(pending) &&
            session.PendingDecision.String("id") == id && session.PendingDecision.String("version") == version;
        var option = message.String("option");
        var custom = message.String("text");
        var operation = pending.String("operation");
        var itemId = message.String("item_id");
        var isSiteIntake = pending.Value("site_intake").ValueKind == JsonValueKind.True;
        var siteAnswers = isSiteIntake ? ReadSiteIntakeAnswers(pending, message) : null;
        var item = operation != null ? pending : pending.Items("items").FirstOrDefault(row => row.String("id") == itemId);
        var text = isSiteIntake
            ? siteAnswers == null ? null : string.Join("\n", siteAnswers.Select(row => $"{row.Question} {row.Label}"))
            : DispatchAnswerText(item, option, custom);
        if (text == null || operation != null && option == null)
        {
            RenderDecisionCard(resend: true);
            return;
        }

        submittingDecision = executingDecisionId = id;
        submittingDecisionVersion = version;
        decisionError = null;
        RenderDecisionCard();
        try
        {
            var scope = new { id, version, session_id = owner.SessionId, document_id = owner.Document };
            object receipt;
            if (operation != null)
            {
                if (retrySiteReceipt == null)
                {
                    var result = await ExecuteSiteDecision(operation, option!, Current, requireNewPick);
                    if (!Current()) return;
                    session.DecisionBasis = DecisionBasis();
                    retrySiteReceipt = new { scope.id, scope.version, scope.session_id, scope.document_id,
                        operation, status = result.Status, area_m2 = result.Area, reason = result.Reason, option_id = option };
                }
                receipt = retrySiteReceipt;
            }
            else
            {
                chat.Bottom();
                chat.Say(text, user: true);
                receipt = siteAnswers != null
                    ? new { scope.id, scope.version, scope.session_id, scope.document_id,
                        site_answers = siteAnswers.Select(row => new { item_id = row.Id, option_id = row.Option, text = row.Text }) }
                    : new { scope.id, scope.version, scope.session_id, scope.document_id,
                        item_id = itemId, option_id = option, text = custom };
            }
            var intakeHistory = siteAnswers?.Select(row => (row.Question, row.Label)).ToArray();
            if (pending.Value("site_access_choice").ValueKind == JsonValueKind.True)
                intakeHistory = [(DecisionCardCopy.Text(item.String("question")), text)];
            if (!await CoordinateAsync(goal, dispatchReceipt: receipt, initialActivity: "正在核对待决回执",
                    intakeHistory: intakeHistory) && Current())
                decisionError ??= operation != null && retrySiteReceipt != null ? "回执尚未送达，请重试提交。" : "答复尚未确认，可以重新提交。";
        }
        catch (Exception error) when (Current())
        {
            decisionError = error.Message;
        }
        finally
        {
            if (Current() && retrySiteReceipt == null)
                decisionToken = Guid.NewGuid().ToString("N");
            if (submittingDecision == id && submittingDecisionVersion == version)
            {
                submittingDecision = null;
                submittingDecisionVersion = null;
            }
            if (executingDecisionId == id) executingDecisionId = null;
            if (!IsDisposed) UpdateDecisionCard();
        }
    }

    private static string? DispatchAnswerText(JsonElement item, string? option, string? custom)
    {
        if (item.ValueKind != JsonValueKind.Object || option != null && custom != null) return null;
        var text = option == null ? custom?.Trim() :
            DecisionCardCopy.Label(item.Items("options").FirstOrDefault(row => row.String("id") == option));
        return !string.IsNullOrWhiteSpace(text) && text.Length <= 2000 ? text : null;
    }

    private sealed record SiteIntakeAnswer(string Id, string? Option, string? Text, string Question, string Label);

    private static List<SiteIntakeAnswer>? ReadSiteIntakeAnswers(JsonElement pending, JsonElement message)
    {
        var items = pending.Items("items").ToArray();
        var responses = message.Items("site_answers").ToArray();
        if (items.Length == 0 || items.Length != responses.Length) return null;
        var answers = new List<SiteIntakeAnswer>(items.Length);
        foreach (var (item, response) in items.Zip(responses))
        {
            var id = item.String("id");
            var option = response.String("option");
            var custom = response.String("text");
            var label = DispatchAnswerText(item, option, custom);
            if (id == null || response.String("item_id") != id || label == null) return null;
            answers.Add(new SiteIntakeAnswer(id, option, custom?.Trim(), DecisionCardCopy.Text(item.String("question")), label));
        }
        return answers;
    }

    private async Task PickSiteFromEntry(bool setback, bool requireNewPick)
    {
        PrepareInput();
        if (session.Running != null || submittingDecision != null || waitingForBoundary != null) return;
        UpdateDecisionCard();
        var action = setback ? "pick_setback" : "pick_site_redline";
        var owner = session;
        var pending = session.PendingDecision;
        if (pending.String("operation") is { } existing && existing != action)
        {
            ShowStatus("请先处理输入框上方的场地事项。");
            return;
        }
        if (pending.ValueKind == JsonValueKind.Object && pending.String("operation") == null)
        {
            await PickSiteLine(setback, requireNewPick);
            return;
        }
        if (pending.ValueKind != JsonValueKind.Object)
            await CoordinateAsync(setback ? "选择建筑退线" : "选择用地红线", sitePick: action);
        if (owner == session && session.PendingDecision.String("operation") == action)
            await AnswerDispatch(JsonSerializer.SerializeToElement(new { option = "pick" }), requireNewPick);
    }
}
