using System.Text.Json;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private async Task<bool> CoordinateAsync(string? text, object? upload = null, string? uploadName = null,
        bool selectionOnly = false, object? decisionAnswer = null, object? designResult = null, CoordinatorTurn? continuing = null,
        string? initialActivity = null, bool siteAnalysis = false, object? dispatchReceipt = null, string? sitePick = null,
        (string Question, string Answer)[]? intakeHistory = null)
    {
        if (session.Running != null) return false;
        PrepareInput();
        if (!HasFloor && session.PendingDecision.String("blocked_action") == "mark_floor_entries")
            SetPendingDecision(EntryReturn(session.PendingDecision).GetValueOrDefault());
        if (siteAnalysis && session.PendingDecision.String("blocked_action") is "mark_floor_entries" or "review_floor_entries")
            SetPendingDecision(default);
        using var review = BeginReview(text ?? (selectionOnly ? "选定建筑外轮廓" : uploadName));
        UpdateDecisionCard();
        using var cancellation = new CancellationTokenSource();
        session.Running = cancellation;
        var revision = suggestionRevision;
        var turn = continuing ?? new CoordinatorTurn(chat.HoldReadingPosition, chat.ScrollBy) { ResizeCrew = chat.ResizeTranscriptRow };
        if (continuing == null)
        {
            chat.Add(turn);
            turn.BeginCoordination(initialActivity ?? "正在思考");
        }
        var document = RhinoDoc.ActiveDoc;
        var selected = session.Boundary?.Document == document?.RuntimeSerialNumber ? session.Boundary : null;
        MarkdownReply? reply = null;
        var acceptedUpload = false;
        var completedTurn = false;
        var openSiteEntries = false;
        var appliedDraft = false;
        var owner = session;
        string? localAction = null;
        JsonElement? topologyTask = null;
        var followDesign = false;
        var acceptedDecision = false;
        var decisionAction = session.PendingDecision.String("blocked_action");
        var designDecision = decisionAnswer != null && decisionAction is "start_topology" or "revise_topology" or "generate_plan" or "generate_concept" or "confirm_topology";
        var decisionApplied = decisionAnswer != null && !designDecision && decisionAction is not ("propose" or "revise" or "propose_floor" or "revise_floor");
        var decisionId = session.PendingDecision.String("id");
        JsonElement authorization = default;
        var originalRequest = decisionAnswer != null ? session.PendingDecision.String("request") : null;
        var priorCases = session.CaseReport.ValueKind == JsonValueKind.Object ? session.CaseReport : session.Research.Value("cases");
        var partialResearch = session.Research.ValueKind == JsonValueKind.Object
            ? System.Text.Json.Nodes.JsonNode.Parse(session.Research.GetRawText())!.AsObject() : new System.Text.Json.Nodes.JsonObject();
        partialResearch["partial"] = true;
        var floorReceived = false;
        JsonElement replyCases = default;
        string? replyCaseNotice = null;
        void CaptureCases(JsonElement report)
        {
            if (report.ValueKind != JsonValueKind.Object || report.String("status") == "pending") return;
            var options = report.Value("options");
            if (options.ValueKind != JsonValueKind.Array) return;
            if (siteAnalysis)
                options = JsonSerializer.SerializeToElement(options.EnumerateArray().Where(row =>
                    row.Value("applicability").String("grade") is "直接参考" or "局部借鉴"));
            var gap = options.GetArrayLength() > 0 ? null : siteAnalysis
                ? (report.Items("options").Any() ? "现有案例仍待适用性评估" : CaseSearchResults.Caption(report)) +
                    "。" + report.Items("gaps").Select(g => g.ToString()).FirstOrDefault() : null;
            replyCases = options;
            replyCaseNotice = gap;
        }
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
            var source = session.CoordinatorRequest(text, upload, selectionOnly, selected, site, footprint, decisionAnswer, designResult,
                SelectedSetback(document), siteAnalysis, dispatchReceipt, sitePick);
            var expected = CurrentDesignInput();
            void VerifyInput()
            {
                VerifyRequestDocument(document?.RuntimeSerialNumber);
                if (owner != session || owner.Running != cancellation)
                    throw new StaleExecutionException("本轮调用已结束。");
                if (!expected.Equals(CurrentDesignInput()))
                    throw new StaleExecutionException("本轮使用的设计输入已被替换。");
            }
            var result = await backend.InvokeAsync("coordinate", source, true, item =>
            {
                if (cancellation.IsCancellationRequested || IsDisposed || owner != session || owner.Running != cancellation) return;
                if (selected != null && selected == session.Boundary) selected.VerifyDocument(RhinoDoc.ActiveDoc);
                VerifyInput();
                if (item.String("kind") == "text_delta" && item.String("text") is { } chunk)
                {
                    if (turn.Answering)
                    {
                        reply ??= chat.AddMarkdownReply();
                        reply.SetCaseEvidence(replyCases, replyCaseNotice, present: false);
                        reply.Append(chunk);
                    }
                    else
                    {
                        turn.Append(chunk);
                        chat.Follow();
                    }
                    return;
                }
                if (!turn.AcceptsEvent(item)) return;
                turn.ObserveCrewTools(item);
                if (item.String("analysis_note") is { Length: > 0 } note)
                    turn.AgentNote(item.String("stage") == "task" ? "requirements" : item.String("stage"), note);
                if (item.String("kind") == "crew_tool")
                {
                    chat.Follow();
                    return;
                }
                var action = item.String("action");
                if (item.Value("analysis_checkpoint") is { ValueKind: JsonValueKind.Object } analysis)
                    session.BriefFindings = analysis.Clone();
                if (item.String("event") != "returned" && item.Value("task_state") is { ValueKind: JsonValueKind.Object } updatedTask)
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
                            if (key == "cases" && item.Value("reused").ValueKind != JsonValueKind.True) CaptureCases(receipt);
                        }
                }
                if (item.String("event") == "returned")
                {
                    var payload = item.Value("result");
                    StoreReferenceResult(payload);
                    appliedDraft |= payload.Value("draft").ValueKind == JsonValueKind.Object;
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
                        if (priorCases.Value("options") is not { ValueKind: JsonValueKind.Array } earlier ||
                            !JsonElement.DeepEquals(earlier, cases))
                            CaptureCases(caseReport);
                        if (action == "recommend_cases" && cases.GetArrayLength() > 0)
                            session.CaseReport = caseReport.Clone();
                    }
                    if (turn.Child is { } agent)
                    {
                        acceptedUpload |= ApplyRequirementsReceipt(action, payload, uploadName, document, agent);
                        floorReceived |= HasFloor && payload.String("status") is "floor_update" or "floor_draft";
                    }
                    if (item.Value("task_state") is { ValueKind: JsonValueKind.Object } receiptState)
                        session.TaskState = receiptState.Clone();
                    if (decisionAction == action &&
                        (payload.String("status") == "unchanged" || payload.Value("draft").ValueKind == JsonValueKind.Object && turn.Child != null))
                        decisionApplied = true;
                    if (decisionApplied && item.String("decision_acknowledged") != null)
                        acceptedDecision |= ApplyDecisionResult(item);
                    var partial = payload.Value("research").Value("partial").ValueKind == JsonValueKind.True;
                    var needsInput = payload.Value("clarification_required").ValueKind == JsonValueKind.True;
                    turn.EndCall(needsInput ? "等待用户" : partial ? "部分完成" : "已完成",
                        needsInput ? payload.String("message") : item.String("summary") ?? payload.String("message"),
                        payload, item.Value("handoff"));
                    expected = CurrentDesignInput();
                }
                else if (item.String("event") == "failed")
                {
                    if (siteAnalysis && action is "design_research" or "recommend_cases")
                        replyCaseNotice = "案例调研未完成。" + item.String("reason");
                    turn.EndCall("运行失败", item.String("reason"), handoff: item.Value("handoff"));
                }
                else turn.Observe(item);
                chat.Follow();
            }, cancellation.Token, reviewDirectory: reviewDirectory.Value,
                execution: new ExecutionScope(session.SessionId, turn.TurnId, Guid.NewGuid().ToString("N"), turn.TurnId));
            cancellation.Token.ThrowIfCancellationRequested();
            VerifyInput();
            if (HasFloor && session.FloorSavePath is { } currentPath) FloorDraftFile.Verify(currentPath, session.FloorDraft);
            var final = result.String("message") ?? throw new InvalidOperationException("主助手未返回答复。");
            if (!selectionOnly) session.AwaitingResearchScope = result.Value("awaiting_research_scope").ValueKind == JsonValueKind.True;
            acceptedDecision |= ApplyDecisionResult(result, decisionApplied || dispatchReceipt != null ||
                session.PendingDecision.Value("site_briefing").ValueKind == JsonValueKind.True &&
                result.String("decision_acknowledged") == session.PendingDecision.String("id") ||
                result.Value("decision").Value("site_briefing").ValueKind == JsonValueKind.True);
            if (result.Value("boundary_receipt") is { ValueKind: JsonValueKind.Object } boundaryReceipt &&
                boundaryReceipt.Number("area_m2") is { } area)
            {
                var label = boundaryReceipt.String("operation") == "pick_setback" ? "建筑退线" : "用地红线";
                ShowStatus($"已采用{label}，面积 {area:0.##} m²。");
            }
            if (result.Value("task_state") is { ValueKind: JsonValueKind.Object } currentTask)
                session.TaskState = currentTask.Clone();
            StoreReferenceResult(result);
            localAction = result.String("action");
            // Older coordinators use generate_plan to request the first reviewable graph.
            if (localAction == "generate_plan" && !HasFloor && !HasTopology) localAction = "start_topology";
            authorization = result.Value("execution_authorization");
            if (upload != null)
            {
                attachmentChoicePending = result.String("attachment_status") == "awaiting_choice";
                if (attachmentChoicePending) acceptedUpload = false;
                else if (HasFloor && result.String("status") == "completed") acceptedUpload = true;
            }
            if (result.Value("topology_task") is { ValueKind: JsonValueKind.Object } task)
                topologyTask = task.Clone();
            var status = result.String("status");
            if (result.String("site_design_request") is { } siteRequest)
                session.SiteDesignRequest = siteRequest;
            else if (!selectionOnly && localAction is not ("pick_setback" or "pick_site_redline"))
                session.SiteDesignRequest = null;
            if (status is "partial" or "failed") RetainFeedback();
            else if (text == owner.FailedFeedback) owner.FailedFeedback = null;
            followDesign = status is not ("partial" or "failed") &&
                localAction is "generate_plan" or "generate_concept" or "start_topology" or "revise_topology" or "confirm_topology";
            if (!followDesign)
            {
                reply ??= chat.AddMarkdownReply();

                reply.SetCaseEvidence(replyCases, replyCaseNotice, present: false);
                if (floorReceived)
                    reply.SetAuthor("mediplan");
                reply.Update(final, true);
                if (floorReceived || siteAnalysis && HasFloor)
                {
                    var presented = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
                    reply.AfterPresented(() => presented.TrySetResult());
                    var offer = NeedsFloorEntries && status is "completed" or "partial" &&
                        session.PendingDecision.String("blocked_action") is null or "site_next_step" or "mark_floor_entries" or "review_floor_entries";
                    var suggestions = offer ? backend.InvokeAsync("requirements", new { action = "suggest_entries", draft = session.FloorDraft,
                        history = session.ConversationHistory.ToArray().Concat(
                            (intakeHistory?.Select(row => row.Answer) ?? new[] { text ?? "" })
                            .Select(answer => new Dictionary<string, string> { ["user"] = answer })) },
                        false, _ => { }, cancellation.Token, reviewDirectory: reviewDirectory.Value) : null;
                    await Task.WhenAll(presented.Task.WaitAsync(cancellation.Token), suggestions ?? Task.CompletedTask);
                    cancellation.Token.ThrowIfCancellationRequested();
                    VerifyInput();
                    FloorDocument();
                    ShowFloorCard();
                    if (suggestions != null) OfferFloorEntryTypes(await suggestions);
                    else OfferDiscoveredSiteStandards();
                }
                if (!HasFloor && result.Value("open_site_entries").ValueKind == JsonValueKind.True)
                {
                    var presented = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
                    reply.AfterPresented(() => presented.TrySetResult());
                    await presented.Task.WaitAsync(cancellation.Token);
                    VerifyInput();
                    openSiteEntries = true;
                }
                QueueSuggestions(reply, result.Value("suggestions"), revision);
                RecordResponse(final);
                var cardId = result.Value("decision").String("id") ?? (decisionAnswer != null ? decisionId : null);
                turn.DecisionId = status == "awaiting_decision" && cardId == session.PendingDecision.String("id") &&
                    session.DecisionBasis == DecisionBasis() ? cardId : null;
                turn.Finish(status switch
                {
                    "partial" => "部分完成", "failed" => "未完成",
                    "awaiting_decision" when result.String("boundary_operation_status") == "rejected" => "选线未采用",
                    "awaiting_decision" when result.String("boundary_operation_status") == "cancelled" => "已取消选线",
                    "awaiting_decision" => "等待用户",
                    _ => "已完成"
                });
            }
            chat.Follow();
            completedTurn = true;
        }
        catch (OperationCanceledException)
        {
            if (!IsDisposed)
            {
                var stale = document?.RuntimeSerialNumber != RhinoDoc.ActiveDoc?.RuntimeSerialNumber;
                var state = stale ? "已过期" : "已停止";
                if (!stale && owner == session && acceptedDecision)
                    RecordResponse("已记录选择，后续任务已停止。");
                turn.EndCall(state, stale ? "本轮所属文档已切换" : "本轮已停止");
                turn.Finish(state);
            }
        }
        catch (Exception error)
        {
            if (!IsDisposed)
            {
                if (owner != session || owner.Running != cancellation) return false;
                if (error is not StaleExecutionException) RetainFeedback();
                var endState = error is StaleExecutionException ? "已过期" : "运行失败";
                turn.EndCall(endState, error.Message);
                turn.Finish(turn.LastReceipt != null ? "部分完成" : endState);
                var failure = acceptedDecision ? $"选择已记录，后续任务未完成。{error.Message}"
                    : turn.LastReceipt is { } receipt ? $"{receipt}。后续答复中断。{error.Message}" : $"本轮未完成。{error.Message}";
                if (acceptedDecision) RecordResponse(failure);
                chat.Explain(failure);
            }
        }
        finally
        {
            if (owner.Running == cancellation) owner.Running = null;
            if (!IsDisposed && owner == session)
            {
                reply?.Finish();
                if (floorReceived && HasFloor && owner.Document == RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
                    ShowFloorCard();
                if (followDesign && designDecision && decisionAction == localAction)
                    executingDecisionId = decisionId;
                UpdateButtons();
                if (openSiteEntries && completedTurn)
                    await SafelyAsync(RequestFloorEntryTypes);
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
                        if (localAction is "generate_plan" or "generate_concept" or "confirm_topology" &&
                            !session.AuthorizedVersion(authorization, localAction))
                            throw new InvalidOperationException("当前版本尚未取得本次执行的正式确认。");
                        if (localAction == "generate_concept" && HasTopology && HasFloor)
                            outcome = await RunGenerationAsync(false, onFailedAttempts: attempts => failedAttempts = attempts,
                                turn: turn, conceptAuthorization: authorization);
                        else if (localAction == "generate_plan" && HasTopology && !HasFloor)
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
                            else if (localAction == "start_topology" && HasFloor && !HasTopology) await StartDraftTopology(task: topologyTask, turn: turn, reviewed: true);
                            else if (!HasFloor && !HasTopology) await StartZoneTopology(intent: originalRequest ?? text, task: topologyTask, turn: turn);
                            if (HasTopology && (localAction == "start_topology" || session.Topology.String("checksum") != prior))
                                outcome = TopologyOutcome();
                        }
                    }
                    catch (Exception error) { ShowStatus(error.Message); }
                    if (turn.LastDesignOutcome is "已取消" or "已过期") outcome = turn.LastDesignOutcome;
                    var awaitingReview = PendingFloorReviewTurn == turn || topologyStandardsTurn == turn;
                    if (!awaitingReview && executingDecisionId != null && executingDecisionId == session.PendingDecision.String("id"))
                    {
                        if (outcome is "已完成" or "待确认拓扑" or "待补资料" or "初始假设" or "硬约束冲突")
                            acceptedDecision |= ApplyDecisionResult(JsonSerializer.SerializeToElement(new { decision_acknowledged = executingDecisionId }));
                        else if (document?.RuntimeSerialNumber == RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
                            session.DecisionBasis = DecisionBasis();
                    }
                    executingDecisionId = null;
                    if (!awaitingReview && !IsDisposed && outcome is not ("已取消" or "已过期") &&
                        document?.RuntimeSerialNumber == RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
                    {
                        var goal = originalRequest ?? text;
                        var previewReady = outcome == "已完成" && localAction is ("generate_plan" or "generate_concept") &&
                            preview.Enabled && preview.Plan != null && !session.ReportExpired;
                        var receipt = new { action = localAction, status = outcome, version = session.Topology.String("checksum"),
                            rhino_preview = previewReady ? "当前 Rhino 视口已显示通过质检的方案，可在成果卡采用并写入。" : null,
                            detail = status.Text, attempts = failedAttempts,
                            architect_choice = originalRequest == null ? null : text, execution = turn.LastDesignExecution };
                        await CoordinateAsync(goal, designResult: receipt, continuing: turn);
                    }
                    else if (!awaitingReview && !IsDisposed) turn.Finish(outcome);
                }
            }
        }
        return decisionAnswer != null || dispatchReceipt != null ? acceptedDecision : upload != null ? acceptedUpload : completedTurn;

        void RecordResponse(string reply)
        {
            if (intakeHistory == null)
            {
                owner.RecordExchange(text, reply, selectionOnly);
                return;
            }
            if (!acceptedDecision) return;
            foreach (var (question, answer) in intakeHistory.SkipLast(1))
                owner.RecordExchange(answer, question, false);
            owner.RecordExchange(intakeHistory[^1].Answer, reply, false);
        }

        void RetainFeedback()
        {
            if (IsDisposed || owner != session || document?.RuntimeSerialNumber != RhinoDoc.ActiveDoc?.RuntimeSerialNumber ||
                decisionAnswer != null || dispatchReceipt != null || upload != null || string.IsNullOrWhiteSpace(text)) return;
            owner.FailedFeedback = appliedDraft ? "请查阅刚刚保存的草稿，只核对原请求中仍待处理的事项。原请求：" +
                text[..Math.Min(1900, text.Length)] : text;
            if (string.IsNullOrWhiteSpace(composer.Text)) composer.Text = owner.FailedFeedback;
            ShowStatus("已保留本轮反馈，可再次发送，或输入「重试上次未完成的请求」。");
        }
    }

    private (string, int, JsonElement, JsonElement, object?, BoundarySelection?, int?, string?) CurrentDesignInput() =>
        (session.SessionId, session.Revision, session.FloorDraft, session.Topology, session.Program, session.Boundary,
            session.EntranceEdge, session.ConfirmedTopology);

    private double[][]? SelectedSiteRedline(RhinoDoc? document)
    {
        if (HasFloor)
        {
            var site = session.FloorDraft.Value("site");
            return Ring(site.Value("redline").Value("ring_m"));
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
