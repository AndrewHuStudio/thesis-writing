using System.Text.Json;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private sealed record FloorTopologyReview(DesignSession Owner, string? Path, CoordinatorTurn Turn,
        Func<bool, Task> Continue)
    {
        internal bool Waiting { get; set; }
        internal bool LookupAttempted { get; set; }
    }

    private FloorTopologyReview? floorTopologyReview;
    private CoordinatorTurn? topologyStandardsTurn;
    private FloorTopologyReview? CurrentFloorTopologyReview =>
        floorTopologyReview is { } review && review.Owner == session && review.Path == session.FloorSavePath &&
        session.Document == RhinoDoc.ActiveDoc?.RuntimeSerialNumber ? review : null;
    private CoordinatorTurn? PendingFloorReviewTurn => CurrentFloorTopologyReview?.Turn;

    private JsonElement FloorStandards => CurrentReference("standards") ?? session.FloorDraft.Value("standards");

    private void OfferStandards(string action, JsonElement report, CoordinatorTurn? turn = null)
    {
        var choices = report.Value("choices");
        var items = report.Items(action == "review_site_standards" ? "site_review_items" : "items").ToArray();
        var open = items.Where(item => choices.String(item.String("id") ?? "") == null).ToArray();
        var review = open.Length > 0 ? open : items.Where(item => choices.String(item.String("id") ?? "") == "disputed").ToArray();
        if (review.Length == 0) return;
        var decision = JsonSerializer.SerializeToElement(new
        {
            id = Guid.NewGuid().ToString("N"), blocked_action = action,
            question = action == "review_site_standards" ? "本场地有以下要求待确认" : "这些空间要求会影响拓扑",
            reason = open.Length == 0 ? "必需要求的适用性待复核。" : "",
            graph = action == "review_topology_standards" ? session.Topology.String("checksum") : null,
            requirements = review.Take(5).Select(item => new
            {
                id = item.String("id"),
                title = item.String("title"),
                required = item.Value("required").ValueKind == JsonValueKind.True,
                detail = string.Join(" · ", new[] { item.String("applies_to") ?? item.String("scope"),
                    string.Join("、", item.Items("spaces").Select(space => space.String("name")).Distinct().Take(3)),
                    item.String("detail") }.Where(text => !string.IsNullOrWhiteSpace(text)))
            })
        });
        SetPendingDecision(decision);
        if (turn != null) { turn.DecisionId = decision.String("id"); turn.Finish("等待用户"); }
    }

    private void OfferDiscoveredSiteStandards()
    {
        if (!HasFloor || !floorPreview.CanMark || session.PendingDecision.ValueKind == JsonValueKind.Object ||
            session.FloorDraft.Value("approvals").String("standards") != null) return;
        OfferStandards("review_site_standards", FloorStandards);
    }

    private async Task ResumeFloorTopologyReview()
    {
        if (CurrentFloorTopologyReview is not { } review || session.Running != null) return;
        if (session.PendingDecision.String("blocked_action") is "mark_floor_entries" or "review_floor_entries" or
            "collect_entry_type" or "review_site_standards")
        {
            review.Waiting = true;
            review.Turn.DecisionId = session.PendingDecision.String("id");
            review.Turn.Finish("等待用户");
            session.DecisionDeferred = false;
            RenderDecisionCard();
            return;
        }
        if (NeedsFloorEntries)
        {
            review.Waiting = true;
            await ApplyFloorAction("suggest_entries", null, null, review.Turn);
            review.Turn.DecisionId = session.PendingDecision.String("id");
            review.Turn.Finish("等待用户");
            return;
        }
        var report = FloorStandards;
        if (session.FloorDraft.Value("approvals").String("standards") == null)
        {
            if (!review.LookupAttempted && report.String("status") is null or "not_requested")
            {
                review.LookupAttempted = true;
                await ApplyFloorAction("retrieve_standards", null, null, review.Turn);
                if (CurrentFloorTopologyReview != review) return;
                report = FloorStandards;
            }
            var choices = report.Value("choices");
            if (report.Items("site_review_items").Any(item =>
                choices.String(item.String("id") ?? "") is null or "disputed"))
            {
                review.Waiting = true;
                OfferStandards("review_site_standards", report, review.Turn);
                return;
            }
            if (!CanConfirmStandards(report) ||
                await ApplyFloorAction("confirm_standards", null, null, review.Turn) != "已完成")
            {
                review.Waiting = true;
                var decision = JsonSerializer.SerializeToElement(new
                {
                    id = Guid.NewGuid().ToString("N"), blocked_action = "resolve_standard_conditions",
                    question = "当前适用条件待补，如何继续？",
                    reason = report.Items("gaps").FirstOrDefault().ValueKind == JsonValueKind.String
                        ? report.Items("gaps").First().GetString() : "本轮暂缺可确认的规范依据。",
                    options = new[] {
                        new { id = "supply", label = "补充项目条件", effect = "继续核对适用规范" },
                        new { id = "explore", label = "只探索概念拓扑", effect = "保留待核对条件，正式交接前继续核对" } }
                });
                SetPendingDecision(decision);
                review.Turn.DecisionId = decision.String("id");
                review.Turn.Finish("等待用户");
                return;
            }
        }
        await ContinueFloorTopology(review);
    }

    private async Task ContinueFloorTopology(FloorTopologyReview review)
    {
        if (CurrentFloorTopologyReview != review) return;
        floorTopologyReview = null;
        SetPendingDecision(default);
        await review.Continue(review.Waiting);
    }

    private async Task AnswerStandardReview(JsonElement message)
    {
        var pending = session.PendingDecision;
        var action = pending.String("blocked_action");
        var choice = message.String("option");
        if (action == "resolve_standard_conditions")
        {
            if (choice == "explore" && CurrentFloorTopologyReview is { } review) await ContinueFloorTopology(review);
            else if (choice == "supply" || message.String("text") is { Length: > 0 })
            {
                SetPendingDecision(default);
                if (message.String("text") is { Length: > 0 } text) await SubmitAsync("补充规范适用条件：" + text);
                else { LoadPrompt("补充规范适用条件："); composer.Focus(); }
            }
            return;
        }
        if (choice is not ("adopt" or "decline") || message.String("entry") is not { } id ||
            !pending.Items("requirements").Any(item => item.String("id") == id))
        {
            RenderDecisionCard(resend: true);
            return;
        }
        if (action == "review_topology_standards")
        {
            if (pending.String("graph") != session.Topology.String("checksum")) return;
            await SaveTopologyRequirement(id, choice);
            return;
        }
        if (await ApplyFloorAction("review_standard", new { item_id = id, choice }, null, PendingFloorReviewTurn) != "已完成")
        {
            decisionError = "规范选择尚未保存，可以重试。";
            RenderDecisionCard(resend: true);
            return;
        }
        SetPendingDecision(default);
        if (CurrentFloorTopologyReview != null) await ResumeFloorTopologyReview();
        else
        {
            OfferDiscoveredSiteStandards();
            if (session.PendingDecision.ValueKind != JsonValueKind.Object && CanConfirmStandards(FloorStandards))
                await ApplyFloorAction("confirm_standards", null, null);
        }
    }
}
