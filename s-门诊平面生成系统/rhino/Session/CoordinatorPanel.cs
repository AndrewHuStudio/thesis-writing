using System.Text;
using System.Text.Json;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private async Task<bool> CoordinateAsync(string? text, object? upload = null, string? uploadName = null,
        bool selectionOnly = false, object? decisionAnswer = null, object? designResult = null, CoordinatorTurn? continuing = null)
    {
        if (session.Running != null) return false;
        PrepareInput();
        using var review = BeginReview(text ?? (selectionOnly ? "选定建筑外轮廓" : uploadName));
        UpdateDecisionCard();
        using var cancellation = new CancellationTokenSource();
        session.Running = cancellation;
        var revision = suggestionRevision;
        var turn = continuing ?? new CoordinatorTurn(chat.HoldReadingPosition, chat.ScrollBy) { FollowCaseCards = chat.Follow, ResizeCrew = chat.ResizeTranscriptRow };
        if (continuing == null) chat.Add(turn);
        var document = RhinoDoc.ActiveDoc;
        var selected = session.Boundary?.Document == document?.RuntimeSerialNumber ? session.Boundary : null;
        var answer = new StringBuilder();
        MarkdownReply? reply = null;
        var acceptedUpload = false;
        string? localAction = null;
        JsonElement? topologyTask = null;
        var followDesign = false;
        var acceptedDecision = false;
        var decisionAction = session.PendingDecision.String("blocked_action");
        var decisionApplied = decisionAction is not ("propose" or "revise" or "propose_floor" or "revise_floor");
        JsonElement authorization = default;
        var originalRequest = decisionAnswer != null ? session.PendingDecision.String("request") : null;
        var partialResearch = new System.Text.Json.Nodes.JsonObject { ["partial"] = true };
        JsonElement casesInReply = default;
        UpdateButtons();
        ShowStatus("");
        try
        {
            if (session.Boundary != null && selected == null)
                throw new InvalidOperationException("请回到当前边界所属的 Rhino 文档。");
            selected?.VerifyDocument(document);
            if (HasFloor) FloorDocument();
            session.SiteFrame?.VerifyDocument(document);
            var site = SelectedSiteRedline(document);
            var footprint = WorldFootprint(selected, document);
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
            var source = session.CoordinatorRequest(text, upload, selectionOnly, selected, site, footprint, decisionAnswer, designResult, SelectedSetback(document));
            var expected = CurrentDesignInput();
            void VerifyInput()
            {
                VerifyRequestDocument(document?.RuntimeSerialNumber);
                if (!expected.Equals(CurrentDesignInput()))
                    throw new StaleExecutionException("本轮使用的设计输入已被替换。");
            }
            var result = await backend.InvokeAsync("coordinate", source, true, item =>
            {
                if (cancellation.IsCancellationRequested || IsDisposed) return;
                if (selected != null && selected == session.Boundary) selected.VerifyDocument(RhinoDoc.ActiveDoc);
                VerifyInput();
                if (item.String("kind") == "text_delta" && item.String("text") is { } chunk)
                {
                    if (turn.Answering)
                    {
                        answer.Append(chunk);
                        (reply ??= chat.AddMarkdownReply()).Update(answer.ToString(), false);
                    }
                    else
                    {
                        turn.Append(chunk);
                        chat.Follow();
                    }
                    return;
                }
                if (!turn.AcceptsEvent(item)) return;
                var action = item.String("action");
                if (item.Value("analysis_checkpoint") is { ValueKind: JsonValueKind.Object } analysis)
                    session.BriefFindings = analysis.Clone();
                if (item.Value("task_state") is { ValueKind: JsonValueKind.Object } updatedTask)
                    session.TaskState = updatedTask.Clone();
                if (item.String("stage") == "task" && item.String("status") == "completed")
                {
                    foreach (var key in new[] { "cases", "standards" })
                        if (item.Value(key) is { ValueKind: JsonValueKind.Object } receipt)
                        {
                            partialResearch[key] = System.Text.Json.Nodes.JsonNode.Parse(receipt.GetRawText());
                            if (item.Value("research_context") is { ValueKind: JsonValueKind.Object } context)
                                partialResearch["context"] = System.Text.Json.Nodes.JsonNode.Parse(context.GetRawText());
                            session.Research = JsonSerializer.SerializeToElement(partialResearch);
                            if (key == "cases") casesInReply = receipt.Value("options").Clone();
                        }
                }
                if (item.String("event") == "returned")
                {
                    var payload = item.Value("result");
                    if (payload.Value("task_state") is { ValueKind: JsonValueKind.Object } taskState)
                        session.TaskState = taskState.Clone();
                    StoreReferenceResult(payload);
                    if (upload != null && action != "extract" && payload.String("status") is not ("failed" or "partial"))
                        acceptedUpload = true;
                    var caseReport = action switch
                    {
                        "design_research" => payload.Value("research").Value("cases"),
                        "recommend_cases" when payload.Value("draft").ValueKind == JsonValueKind.Object => payload.Value("draft").Value("cases"),
                        "recommend_cases" => payload.Value("cases"),
                        _ => default
                    };
                    if (caseReport.Value("options") is { ValueKind: JsonValueKind.Array } cases)
                    {
                        casesInReply = cases.Clone();
                        if (action == "recommend_cases" && cases.GetArrayLength() > 0)
                            session.CaseReport = caseReport.Clone();
                    }
                    if (turn.Child is { } agent)
                        acceptedUpload |= ApplyRequirementsReceipt(action, payload, uploadName, document, agent);
                    if (decisionAction == action &&
                        (payload.String("status") == "unchanged" || payload.Value("draft").ValueKind == JsonValueKind.Object && turn.Child != null))
                        decisionApplied = true;
                    if (decisionApplied && item.String("decision_acknowledged") != null)
                        acceptedDecision |= ApplyDecisionResult(item);
                    var needsAnswer = payload.String("status") == "needs_input";
                    turn.EndCall(needsAnswer ? "等待用户" : "已完成", needsAnswer ? payload.String("message") : item.String("summary"),
                        payload, item.Value("handoff"));
                    expected = CurrentDesignInput();
                }
                else if (item.String("event") == "failed")
                    turn.EndCall("运行失败", item.String("reason"), handoff: item.Value("handoff"));
                else turn.Observe(item);
                chat.Follow();
            }, cancellation.Token, reviewDirectory: reviewDirectory.Value,
                execution: new ExecutionScope(session.SessionId, turn.TurnId, Guid.NewGuid().ToString("N"), turn.TurnId));
            cancellation.Token.ThrowIfCancellationRequested();
            VerifyInput();
            if (HasFloor && session.FloorSavePath is { } currentPath) FloorDraftFile.Verify(currentPath, session.FloorDraft);
            var final = result.String("message") ?? throw new InvalidOperationException("主助手未返回答复。");
            if (!selectionOnly) session.AwaitingResearchScope = result.Value("awaiting_research_scope").ValueKind == JsonValueKind.True;
            acceptedDecision |= ApplyDecisionResult(result, decisionApplied);
            if (result.Value("task_state") is { ValueKind: JsonValueKind.Object } currentTask)
                session.TaskState = currentTask.Clone();
            StoreReferenceResult(result);
            localAction = result.String("action");
            authorization = result.Value("execution_authorization");
            if (upload != null && HasFloor && result.String("status") is "completed" or "awaiting_decision" or "waiting")
                acceptedUpload = true;
            if (result.Value("topology_task") is { ValueKind: JsonValueKind.Object } task)
                topologyTask = task.Clone();
            var status = result.String("status");
            followDesign = status is not ("partial" or "failed") &&
                localAction is "generate_plan" or "start_topology" or "revise_topology" or "confirm_topology";
            if (!followDesign)
            {
                reply ??= chat.AddMarkdownReply();
                reply.SetCases(casesInReply);
                reply.Update(final, true);
                QueueSuggestions(reply, result.Value("suggestions"), revision);
                session.RecordExchange(text, final, selectionOnly);
                turn.Finish(status switch
                {
                    "partial" => "部分完成", "failed" => "未完成",
                    "awaiting_decision" => "等待建筑师决定", "waiting" => "等待用户",
                    _ => "已完成"
                });
            }
            chat.Follow();
            return decisionAnswer != null ? acceptedDecision : upload == null || acceptedUpload;
        }
        catch (OperationCanceledException)
        {
            if (!IsDisposed) { turn.EndCall("已停止", "用户已停止本轮"); turn.Finish("已停止"); }
        }
        catch (Exception error)
        {
            if (!IsDisposed)
            {
                var endState = error is StaleExecutionException ? "已过期" : "运行失败";
                turn.EndCall(endState, error.Message);
                reply?.SetCases(casesInReply);
                turn.Finish(turn.LastReceipt != null ? "部分完成" : endState);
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
                if (localAction == "pick_setback") await SafelyAsync(PickSetback);
                if (localAction == "pick_site_redline") await SafelyAsync(PickSiteRedline);
                if (followDesign)
                {
                    var prior = session.Topology.String("checksum");
                    var outcome = "未完成";
                    JsonElement? failedAttempts = null;
                    try
                    {
                        VerifyRequestDocument(document?.RuntimeSerialNumber);
                        if (localAction is "generate_plan" or "confirm_topology" &&
                            !session.AuthorizedVersion(authorization, localAction))
                            throw new InvalidOperationException("当前版本尚未取得本次执行的正式确认。");
                        if (localAction == "generate_plan" && HasTopology && !HasFloor)
                            outcome = await GenerateReviewedPlan(attempts => failedAttempts = attempts, turn);
                        else if (localAction == "confirm_topology" && HasFloor)
                        {
                            await ApplyFloorAction("release", null, topologyTask, turn);
                            if (session.TopologyInput.String("schema_version") == "floor_topology_input.v1" && HasTopology
                                && (string.IsNullOrEmpty(topologyTask?.String("focus")) || session.Topology.String("checksum") != prior))
                                outcome = TopologyOutcome();
                        }
                        else
                        {
                            if (localAction == "revise_topology" && text != null)
                                await ReviseTopology(topologyTask?.String("focus") is { Length: > 0 } scope ? scope :
                                    originalRequest == null ? text : $"{originalRequest}\n建筑师选择：{text}", topologyTask, turn);
                            else if (localAction == "start_topology" && HasFloor && !HasTopology) await StartDraftTopology(task: topologyTask, turn: turn);
                            else if (!HasFloor && !HasTopology) await StartZoneTopology(intent: originalRequest ?? text, task: topologyTask, turn: turn);
                            if (HasTopology && session.Topology.String("checksum") != prior) outcome = TopologyOutcome();
                        }
                    }
                    catch (Exception error) { ShowStatus(error.Message); }
                    if (turn.LastDesignOutcome == "已取消") outcome = "已取消";
                    if (!IsDisposed && outcome != "已取消" && document?.RuntimeSerialNumber == RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
                    {
                        var goal = originalRequest ?? text;
                        var receipt = new { action = localAction, status = outcome, detail = status.Text, attempts = failedAttempts,
                            architect_choice = originalRequest == null ? null : text };
                        await CoordinateAsync(goal, designResult: receipt, continuing: turn);
                    }
                    else if (!IsDisposed) turn.Finish(outcome);
                }
            }
        }
        return acceptedUpload;
    }

    private (string, int, JsonElement, JsonElement, object?, BoundarySelection?, int?, string?) CurrentDesignInput() =>
        (session.SessionId, session.Revision, session.FloorDraft, session.Topology, session.Program, session.Boundary,
            session.EntranceEdge, session.ConfirmedTopology);

    private double[][]? SelectedSiteRedline(RhinoDoc? document)
    {
        if (HasFloor)
        {
            var site = session.FloorDraft.Value("site");
            if (site.Value("pending_redline_m").ValueKind == JsonValueKind.Array) return null;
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
