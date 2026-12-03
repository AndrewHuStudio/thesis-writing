using System.Security.Cryptography;
using System.Text.Json;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private readonly Panel decisionCardHost = new() { Visible = false };
    private bool submittingDecision;
    private string? decisionError;
    private int revealDecision;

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
        return session.PendingDecision.String("blocked_action") is "start_topology" or "revise_topology" or "generate_plan"
            && HasTopology ? digest + "/" + session.Topology.String("checksum") : digest;
    }

    private void RestoreDecisionCard(object snapshot, uint? savedDocument = null)
    {
        decisionError = null;
        if (LiveStateValues.Read(snapshot, "pendingDecision") is JsonElement { ValueKind: JsonValueKind.Object } saved)
        {
            session.PendingDecision = saved.Clone();
            session.DecisionBasis = LiveStateValues.Read(snapshot, "decisionBasis") as string;
            if (savedDocument != null && session.DecisionBasis == DecisionBasis(savedDocument))
                session.DecisionBasis = DecisionBasis();
            session.DecisionDeferred = LiveStateValues.Read(snapshot, "decisionDeferred") is true;
            session.DecisionDraft = LiveStateValues.Read(snapshot, "decisionDraft") as string ?? "";
            if (LiveStateValues.Read(snapshot, "decisionReply") is true)
            {
                session.DecisionDraft = composer.Text ?? "";
                composer.Text = "";
            }
        }
        UpdateDecisionCard();
    }

    private void RenderDecisionCard()
    {
        var pending = session.PendingDecision;
        if (decisionCardHost.Content is not DecisionCardView card)
        {
            if (pending.ValueKind != JsonValueKind.Object) return;
            card = new DecisionCardView(message => SafelyAsync(() => ReceiveDecisionMessage(message)), RestartDecisionCard);
            decisionCardHost.Content = card;
            decisionCardHost.Visible = true;
        }
        card.Present(pending, session.DecisionDeferred, session.DecisionDraft, session.Running != null || submittingDecision,
            submittingDecision ? "正在提交答复…" : decisionError, revealDecision);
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
            session.DecisionBasis != DecisionBasis())
            SetPendingDecision(default);
        else RenderDecisionCard();
    }

    private void SetPendingDecision(JsonElement decision)
    {
        session.PendingDecision = decision.ValueKind == JsonValueKind.Object ? decision.Clone() : default;
        session.DecisionBasis = decision.ValueKind == JsonValueKind.Object ? DecisionBasis() : null;
        session.DecisionDeferred = false;
        session.DecisionDraft = "";
        decisionError = null;
        RenderDecisionCard();
    }

    private async Task ReceiveDecisionMessage(JsonElement message)
    {
        if (session.Running != null || submittingDecision || message.String("id") is not { } id ||
            id != session.PendingDecision.String("id")) return;
        var type = message.String("type");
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
                await AnswerDecisionAsync(id, message.String("option"), message.String("text"));
                break;
        }
    }

    private bool DecisionBlocks(string action)
    {
        UpdateDecisionCard();
        var blocked = session.PendingDecision.String("blocked_action");
        if (blocked != action && !(blocked is "propose_floor" or "revise_floor" or "confirm_topology" or "start_topology" or "revise_topology"
                && action is "confirm_topology" or "start_topology" or "revise_topology" or "generate_plan")) return false;
        session.DecisionDeferred = false;
        revealDecision++;
        RenderDecisionCard();
        ShowStatus("请先回答上方的待决问题。");
        return true;
    }

    private async Task AnswerDecisionAsync(string id, string? option, string? custom)
    {
        var pending = session.PendingDecision;
        if (option != null && custom != null) return;
        var text = custom?.Trim() ?? pending.Items("options").FirstOrDefault(row => row.String("id") == option).String("label");
        if (string.IsNullOrWhiteSpace(text) || text.Length > 2000) return;
        submittingDecision = true;
        decisionError = null;
        RenderDecisionCard();
        try
        {
            chat.Bottom();
            chat.Say(text, user: true);
            var accepted = await CoordinateAsync(text, decisionAnswer: new { id, option_id = option, text = custom });
            if (!accepted && session.PendingDecision.String("id") == id)
                decisionError = "答复尚未确认，可以重新提交。";
        }
        finally
        {
            submittingDecision = false;
            if (!IsDisposed) RenderDecisionCard();
        }
    }

    private bool ApplyDecisionResult(JsonElement result, bool applied = true)
    {
        var accepted = applied && result.String("decision_acknowledged") is { } id && id == session.PendingDecision.String("id");
        if (accepted)
        {
            var focus = decisionCardHost.Content is DecisionCardView { HasKeyboardFocus: true };
            chat.Explain($"已记录决定 · {session.PendingDecision.String("question")}");
            SetPendingDecision(default);
            if (focus) composer.Focus();
        }
        if ((applied || session.PendingDecision.ValueKind != JsonValueKind.Object) && result.Value("decision") is { ValueKind: JsonValueKind.Object } next)
            SetPendingDecision(next);
        return accepted;
    }
}
