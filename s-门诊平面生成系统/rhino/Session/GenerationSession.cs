using System.Text.Json;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private CoordinatorTurn NewLocalTurn()
    {
        var turn = new CoordinatorTurn(chat.HoldReadingPosition, chat.ScrollBy) { LocalDispatch = true, ResizeCrew = chat.ResizeTranscriptRow };
        chat.Add(turn);
        return turn;
    }

    private RequirementAnalysisCard NewAnalysis()
    {
        var owner = new RequirementAnalysisCard();
        chat.Add(owner);
        return owner;
    }

    private async Task<string> RunGenerationAsync(bool refresh, bool useDraft = false,
        Action<JsonElement>? onFailedAttempts = null, CoordinatorTurn? turn = null, JsonElement? conceptAuthorization = null)
    {
        var concept = conceptAuthorization.HasValue;
        var document = RhinoDoc.ActiveDoc;
        if (concept && session.Running == null && session.PlacementFrame == null && document != null &&
            document.RuntimeSerialNumber == session.Document && SelectedSetback(document) is { } setback)
            session.SiteFrame = BoundarySelection.FromSiteRing(document, setback);
        if (session.Running != null || session.PlacementFrame is not { } selectedBoundary ||
            (!concept && (session.Program is null || (!session.Confirmed && !(useDraft && DraftHasDimensions())))))
            return "未完成";
        if (DecisionBlocks(concept ? "generate_concept" : "generate_plan")) return "等待建筑师决定";
        try
        {
            selectedBoundary.VerifyDocument(RhinoDoc.ActiveDoc);
            session.SiteFrame?.VerifyDocument(RhinoDoc.ActiveDoc);
            var allowApi = useAdvice.Checked == true;
            RemoveBoundaryCard();
            trackLocalPreview = !allowApi;
            object request = concept
                ? new { concept_authorization = conceptAuthorization, floor = session.FloorDraft, topology = session.Topology }
                : new { boundary = session.Boundary?.Ring,
                building_footprint = FixedWorldRing(session.Boundary, RhinoDoc.ActiveDoc),
                site_redline = SelectedSiteRedline(RhinoDoc.ActiveDoc), building_setback = SelectedSetback(RhinoDoc.ActiveDoc), entrance_edge = session.EntranceEdge,
                entrance_point = selectedBoundary.FixedEntrance(session.EntranceEdge),
                design_boundary = selectedBoundary.BriefGeometry, program = session.Program, compare_schemes = true,
                topology = session.ConfirmedTopology != null && HasTopology ? (JsonElement?)session.Topology : null,
                confirmed_topology = session.ConfirmedTopology };
            return await ExecuteAsync("run", request, allowApi, message =>
            {
                selectedBoundary.VerifyDocument(RhinoDoc.ActiveDoc);
                var reuse = refresh ? currentResultCard : null;
                var priorId = session.SelectedScheme.String("id");
                var report = message.Value("report");
                if (report.String("status") == "no_layout_found" && report.Value("attempts") is { ValueKind: JsonValueKind.Array } attempts)
                    onFailedAttempts?.Invoke(attempts.Clone());
                if (report.String("status") != "completed" && session.Report.String("status") == "completed")
                {
                    ShowStatus("本次布局未通过质检，已保留上一份通过质检的预览。失败原因见本轮生成记录。");
                    return;
                }
                ClearPlan();
                trackLocalPreview = refresh || !allowApi;
                session.Report = report.Clone();
                if (session.Report.String("status") != "completed")
                {
                    ShowResultCard(false, reuse);
                    ShowStatus("未找到通过质检的平面，未改动 Rhino 文档。");
                    return;
                }
                restoringLive = refresh;
                restoreSchemeId = refresh ? priorId : null;
                try { ShowResultCard(true, reuse); }
                finally { restoringLive = false; restoreSchemeId = null; }
                ShowStatus("");
                RhinoDoc.ActiveDoc?.Views.Redraw();
            }, refreshing: refresh, turn: turn);
        }
        catch (Exception error)
        {
            if (!IsDisposed) ShowStatus(error.Message);
            return "未完成";
        }
    }

    private async Task<string> ExecuteAsync(string operation, object input, bool allowApi, Action<JsonElement> finish,
        bool refreshing = false,
        RequirementAnalysisCard? analysis = null, string? analysisStep = null, CoordinatorTurn? turn = null,
        bool showActivity = true)
    {
        if (session.Running is not null)
            return "未完成";
        using var review = BeginReview(showActivity ? operation : analysisStep ?? operation);
        using var cancellation = new CancellationTokenSource();
        session.Running = cancellation;
        session.Revision++;
        var expected = CurrentDesignInput();
        var document = RhinoDoc.ActiveDoc?.RuntimeSerialNumber;
        UpdateButtons();
        ShowStatus(refreshing ? "后端已更新，正在刷新当前预览。" : "");
        var agent = operation switch { "requirements" => "requirements", "topology" => "topology", "run" => "plan_workflow", _ => null };
        var ownsTurn = showActivity && agent != null && turn == null;
        if (ownsTurn) turn = NewLocalTurn();
        string? dispatch = null;
        var outcome = "未完成";
        var received = false;
        JsonElement execution = default;
        try
        {
            if (analysis != null)
                analysis.Start(analysisStep ?? operation);
            if (agent != null && turn != null)
            {
                var task = operation switch
                {
                    "requirements" => RequirementAnalysisCard.NameOf(analysisStep ?? operation),
                    "topology" => "设计空间拓扑", _ => "生成平面并检查方案"
                };
                dispatch = turn.BeginDesign(agent, task);
            }
            var result = await backend.InvokeAsync(operation, input, allowApi, item =>
            {
                cancellation.Token.ThrowIfCancellationRequested();
                if (!expected.Equals(CurrentDesignInput())) throw new StaleExecutionException("设计输入已更新，请使用当前版本。");
                VerifyRequestDocument(document);
                turn?.ObserveCrewTools(item);
                if (item.String("kind") == "stage")
                {
                    if (item.Value("execution") is { ValueKind: JsonValueKind.Object } scope)
                        execution = scope;
                    if (dispatch != null && item.String("status") is { } phase && phase is "received" or "running")
                        turn!.AdvanceDesign(agent!, dispatch, phase, item.Value("execution").String("input_version"));
                    if (operation is "run" or "topology" && turn != null)
                        turn.ObserveWorkflow(item);
                    analysis?.UpdateStage(item);
                }
            }, cancellation.Token, reviewDirectory: reviewDirectory.Value, execution: dispatch == null ? null :
                new ExecutionScope(session.SessionId, turn!.TurnId, dispatch, turn.TurnId));
            cancellation.Token.ThrowIfCancellationRequested();
            ShowStatus("");
            VerifyRequestDocument(document);
            if (!expected.Equals(CurrentDesignInput())) throw new StaleExecutionException("设计输入已更新，已忽略旧版结果。");
            execution = result.Value("execution");
            finish(result);
            received = true;
            analysis?.Finish(result);
            outcome = operation switch
            {
                "run" when result.String("status") != "completed" => "未完成",
                "topology" => TopologyOutcome(), _ => "已完成"
            };
            return outcome == "未完成" ? outcome : "已完成";
        }
        catch (OperationCanceledException)
        {
            trackLocalPreview = false;
            var stale = document != RhinoDoc.ActiveDoc?.RuntimeSerialNumber || !expected.Equals(CurrentDesignInput());
            session.Revision++;
            outcome = stale ? "已过期" : "已取消";
            if (IsDisposed) return outcome;
            if (stale)
            {
                analysis?.Finish(default, outcome, "本轮设计输入已被替换。");
                return outcome;
            }
            ShowStatus("已停止本次运行。");
            analysis?.Finish(default, "已停止", "已停止这次操作。");
            if (showActivity && turn == null && operation != "run" && analysis == null)
                chat.Say("已停止这次运行，没有写入 Rhino。");
            return "已取消";
        }
        catch (Exception error)
        {
            if (error is StaleExecutionException) outcome = "已过期";
            session.Revision++;
            if (IsDisposed) return outcome;
            ShowStatus($"执行失败：{error.Message}");
            analysis?.Finish(default, "运行失败", error.Message);
            if (!showActivity && document == RhinoDoc.ActiveDoc?.RuntimeSerialNumber &&
                session.PendingDecision.String("blocked_action") == "mark_floor_entries")
                decisionError = error.Message;
            else if (showActivity && operation != "run" && analysis == null)
                chat.Say($"这一步没有完成：{error.Message}");
            return "未完成";
        }
        finally
        {
            try
            {
                if (!IsDisposed)
                {
                    if (dispatch != null)
                    {
                        if (received) turn!.EndDesign(agent!, dispatch, outcome, execution);
                        else turn!.InterruptDesign(agent!, dispatch, outcome, execution);
                        if (ownsTurn) turn.Finish(outcome);
                    }
                }
            }
            finally
            {
                if (ReferenceEquals(session.Running, cancellation)) session.Running = null;
                if (!IsDisposed) UpdateButtons();
            }
        }
    }

    private static void VerifyRequestDocument(uint? document)
    {
        if (document != RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
            throw new StaleExecutionException("已切换 Rhino 文档，请在目标文档中重新发起请求。");
    }

}
