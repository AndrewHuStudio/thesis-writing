using System.Text.Json;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private bool DiscussingSite => HasFloor && session.SiteReviewFloorVersion == session.FloorVersion &&
        session.SiteReview.String("phase") is "collect" or "review";

    private bool HasReviewedSite => HasFloor &&
        session.FloorDraft.Value("project").Value("site_review").ValueKind == JsonValueKind.Object;

    private async Task ReviewSiteInChat(string? text = null)
    {
        if (HasActiveRequest || !HasFloor) return;
        if (!floorPreview.CanMark)
        {
            chat.Explain("请先在 Rhino 核对用地红线和建筑退线，再分析场地。");
            return;
        }
        var doc = FloorDocument();
        var owner = session;
        var draft = owner.FloorDraft;
        var review = text != null && DiscussingSite ? (JsonElement?)owner.SiteReview : null;
        floorTopologyReview = null;
        if (owner.PendingDecision.String("blocked_action") is "mark_floor_entries" or "review_floor_entries" or
            "review_site_standards" or "resolve_standard_conditions")
            SetPendingDecision(default);
        var reply = chat.AddMarkdownReply();
        reply.Update(review == null ? "正在分析场地和入口…" : "正在核对你补充的条件…", false);
        chat.Follow();
        var result = "";
        var outcome = await ExecuteAsync("requirements", new { action = "site_dialogue", draft, dialogue = review, text },
            false, completed =>
            {
                if (IsDisposed || owner != session || doc.RuntimeSerialNumber != RhinoDoc.ActiveDoc?.RuntimeSerialNumber ||
                    !SameFloorValue(draft, owner.FloorDraft))
                    throw new StaleExecutionException("场地或草稿已更新，请重新分析场地。");
                if (completed.String("status") != "site_dialogue" || completed.String("message") is not { Length: > 0 } message ||
                    completed.Value("dialogue") is not { ValueKind: JsonValueKind.Object } state)
                    throw new InvalidOperationException("未收到完整的场地分析回执。");

                if (completed.Value("draft") is { ValueKind: JsonValueKind.Object } updated)
                    AcceptFloor(updated, showCard: false);
                owner.SiteReview = state.Clone();
                owner.SiteReviewFloorVersion = owner.FloorVersion;
                RefreshFloorPrompt(owner.FloorDraft);
                owner.RecordExchange(text ?? "确认入口并分析场地", message, selectionOnly: false);
                result = message;
            }, analysisStep: "site_dialogue", showActivity: false);
        if (IsDisposed || owner != session || doc.RuntimeSerialNumber != RhinoDoc.ActiveDoc?.RuntimeSerialNumber) return;
        reply.Update(outcome == "已完成" ? result :
            "场地分析未完成。可以回复「分析场地」重试。", true);
        chat.Follow();
    }
}
