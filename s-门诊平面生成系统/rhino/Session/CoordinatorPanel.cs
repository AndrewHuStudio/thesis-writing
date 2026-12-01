using System.Text;
using System.Text.Json;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private async Task<bool> CoordinateAsync(string? text, object? upload = null, string? uploadName = null,
        bool selectionOnly = false)
    {
        if (session.Running != null) return false;
        using var cancellation = new CancellationTokenSource();
        session.Running = cancellation;
        var revision = suggestionRevision;
        var turn = new CoordinatorTurn();
        chat.Add(turn);
        var document = RhinoDoc.ActiveDoc;
        var selected = session.Boundary?.Document == document?.RuntimeSerialNumber ? session.Boundary : null;
        var answer = new StringBuilder();
        MarkdownReply? reply = null;
        var acceptedUpload = false;
        string? localAction = null;
        var partialResearch = new System.Text.Json.Nodes.JsonObject { ["partial"] = true };
        UpdateButtons();
        ShowStatus("");
        try
        {
            selected?.VerifyDocument(document);
            if (HasFloor) FloorDocument();
            var site = SelectedSiteRedline(document);
            var footprint = upload == null ? null : WorldFootprint(selected, document);
            if (upload != null && selected == null && HasFloor)
            {
                var siteState = session.FloorDraft.Value("site");
                var prior = siteState.Value("footprint");
                if (siteState.Value("pending_footprint_m") is { ValueKind: JsonValueKind.Array } pending)
                    footprint = pending.EnumerateArray().Select(BoundarySelection.Coordinates).ToArray();
                else if (prior.String("adopted_from") == "architect")
                    footprint = prior.Items("ring_m").Select(BoundarySelection.Coordinates).ToArray();
            }
            if (upload != null && selected != null && selected.Source != Guid.Empty && footprint == null)
                chat.Explain("当前建筑轮廓不在项目 XY 平面；首层任务书将使用自身坐标，请核对。");
            var source = session.CoordinatorRequest(text, upload, selectionOnly, selected, site, footprint);
            var result = await backend.InvokeAsync("coordinate", source, true, item =>
            {
                if (cancellation.IsCancellationRequested || IsDisposed) return;
                if (selected != null && selected == session.Boundary) selected.VerifyDocument(RhinoDoc.ActiveDoc);
                VerifyRequestDocument(document?.RuntimeSerialNumber);
                if (item.String("kind") == "text_delta" && item.String("text") is { } chunk)
                {
                    if (turn.Answering)
                    {
                        answer.Append(chunk);
                        (reply ??= chat.AddMarkdownReply()).Update(answer.ToString(), false);
                    }
                    else turn.Append(chunk);
                    return;
                }
                var action = item.String("action");
                if (item.String("stage") == "task" && item.String("status") == "completed")
                {
                    foreach (var key in new[] { "cases", "standards" })
                        if (item.Value(key) is { ValueKind: JsonValueKind.Object } receipt)
                        {
                            partialResearch[key] = System.Text.Json.Nodes.JsonNode.Parse(receipt.GetRawText());
                            session.Research = JsonSerializer.SerializeToElement(partialResearch);
                        }
                }
                if (item.String("event") == "returned")
                {
                    var payload = item.Value("result");
                    if (turn.Child is { } agent)
                        acceptedUpload |= ApplyRequirementsReceipt(action, payload, uploadName, document, agent);
                    turn.EndCall("已完成", item.String("summary"), payload, item.Value("handoff"));
                }
                else if (item.String("event") == "failed")
                    turn.EndCall("运行失败", item.String("reason"), handoff: item.Value("handoff"));
                else turn.Observe(item);
                chat.Follow();
            }, cancellation.Token);
            cancellation.Token.ThrowIfCancellationRequested();
            VerifyRequestDocument(document?.RuntimeSerialNumber);
            var final = result.String("message") ?? throw new InvalidOperationException("主助手未返回答复。");
            (reply ??= chat.AddMarkdownReply()).Update(final, true);
            // A delivered question ends this run. Any pending design decision belongs to the reply or its review card.
            turn.Finish(result.String("status") switch { "partial" => "部分完成", "failed" => "未完成", _ => "已完成" }, chat.FollowsLatest);
            chat.Follow();
            session.RecordExchange(text, final, selectionOnly);
            if (!selectionOnly) session.AwaitingResearchScope = result.Value("awaiting_research_scope").ValueKind == JsonValueKind.True;
            QueueSuggestions(reply, result.Value("suggestions"), revision);
            localAction = result.String("action");
            return upload == null || acceptedUpload;
        }
        catch (OperationCanceledException)
        {
            if (!IsDisposed) { turn.EndCall("已取消", "用户已停止本轮"); turn.Finish("已取消", chat.FollowsLatest); }
        }
        catch (Exception error)
        {
            if (!IsDisposed)
            {
                turn.EndCall("运行失败", error.Message);
                turn.Finish(turn.LastReceipt == null ? "未完成" : "部分完成", chat.FollowsLatest);
                chat.Explain(turn.LastReceipt is { } receipt ? $"{receipt}。后续答复中断。{error.Message}"
                    : $"本轮未完成。{error.Message}");
            }
        }
        finally
        {
            session.Running = null;
            if (!IsDisposed)
            {
                reply?.Finish();
                UpdateButtons();
                if (localAction == "pick_boundary") Safely(RequestBoundary);
                if (localAction == "attach_brief") Safely(ChooseBriefFile);
                if (localAction == "generate_plan" && !HasFloor && session.Confirmed && session.Boundary == selected)
                    await GeneratePlansAsync(false);
                if (localAction == "pick_site_redline") await SafelyAsync(PickSiteRedline);
                if (localAction == "confirm_topology" && HasFloor)
                    await SafelyAsync(() => FloorAction("release"));
            }
        }
        return acceptedUpload;
    }

    private double[][]? SelectedSiteRedline(RhinoDoc? document)
    {
        if (HasFloor)
        {
            var site = session.FloorDraft.Value("site");
            if (site.Value("pending_redline_m") is { ValueKind: JsonValueKind.Array } pending)
                return pending.EnumerateArray().Select(BoundarySelection.Coordinates).ToArray();
            var redline = site.Value("redline");
            if (redline.String("adopted_from") == "architect")
                return redline.Items("ring_m").Select(BoundarySelection.Coordinates).ToArray();
            return null;
        }
        return document?.RuntimeSerialNumber == session.SiteDocument ? session.SiteRedline : null;
    }

    private static double[][]? WorldFootprint(BoundarySelection? selected, RhinoDoc? document)
    {
        if (selected == null || selected.Source == Guid.Empty || document == null) return null;
        var points = selected.Ring.Select(selected.ToModel).ToArray();
        return points.Any(point => Math.Abs(point.Z) > document.ModelAbsoluteTolerance) ? null :
            points.Select(point => new[] { point.X * selected.MetresPerUnit, point.Y * selected.MetresPerUnit }).ToArray();
    }
}
