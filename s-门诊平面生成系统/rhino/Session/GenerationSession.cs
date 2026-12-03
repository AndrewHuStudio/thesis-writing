using System.Text.Json;
using System.Text.Json.Nodes;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private JsonObject GenerationInputs(bool example)
    {
        var selected = session.PlacementFrame!;
        return new JsonObject
        {
            ["boundary"] = $"{(session.Boundary != null ? "固定轮廓" : session.BuildingSetback != null ? "建筑退线" : "用地红线 · 建筑退线未核实")} · {selected.Area:0.##} m² · {selected.Ring.Length - 1} 条边",
            ["entrance"] = session.EntranceEdge is int edge ? $"第 {edge + 1} 边 · {selected.EdgeLength(edge):0.##} m" : "按轮廓自动推定",
            ["rooms"] = $"{(session.Program?["rooms"] as JsonArray)?.Count ?? 0} 间房 · {(session.Confirmed ? "已确认" :
                session.Program?["draft_source"]?.ToString() == "model_inference" ? "按模型建议预览" : "按当前草稿预览")}",
            ["case_name"] = session.Program?["case_name"]?.ToString(),
            ["case_note"] = session.Program?["case_name"] != null && session.Program["assumptions"] is JsonArray { Count: > 0 } notes
                ? notes[0]?.ToString() : null,
            ["example"] = example || (selected == session.Boundary && selected.Source == Guid.Empty && selected.BriefGeometry == null)
        };
    }

    private CoordinatorTurn NewLocalTurn()
    {
        var turn = new CoordinatorTurn(chat.HoldReadingPosition, chat.ScrollBy) { LocalDispatch = true, ResizeCrew = chat.ResizeTranscriptRow };
        chat.Add(turn);
        return turn;
    }

    private RequirementAnalysisCard NewAnalysis()
    {
        latestProgress?.Archive();
        latestProgress = null;
        var owner = new RequirementAnalysisCard();
        chat.Add(owner);
        return owner;
    }

    private AgentProgressCard BeginProgress(string initial)
    {
        latestProgress?.Archive();
        var progress = new AgentProgressCard(initial, chat.ScrollBy, chat.Follow);
        latestProgress = progress;
        chat.Add(progress);
        return progress;
    }

    private void EnableRunInputs(AgentProgressCard owner, JsonObject inputs) =>
        owner.SetInputs(inputs, () =>
        {
            if (session.Running == null && currentResultRun == owner && session.Boundary?.Document == RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
            {
                ShowBoundaryCard();
                chat.Bottom();
            }
        });

    private Task GeneratePlansAsync(bool refresh, bool example = false, bool useDraft = false) =>
        RunGenerationAsync(refresh, example, useDraft);

    private async Task<string> RunGenerationAsync(bool refresh, bool example = false, bool useDraft = false,
        Action<JsonElement>? onFailedAttempts = null, CoordinatorTurn? turn = null)
    {
        if (session.Running != null || session.PlacementFrame is not { } selectedBoundary || session.Program is null || (!session.Confirmed && !(useDraft && DraftHasDimensions())))
            return "未完成";
        if (DecisionBlocks("generate_plan")) return "等待建筑师决定";
        try
        {
            selectedBoundary.VerifyDocument(RhinoDoc.ActiveDoc);
            session.SiteFrame?.VerifyDocument(RhinoDoc.ActiveDoc);
            var allowApi = useAdvice.Checked == true;
            var inputs = refresh && currentResultRun?.Inputs is { } existing ? existing : GenerationInputs(example);
            RemoveBoundaryCard();
            var owner = refresh ? currentResultRun : BeginProgress("正在准备平面生成");
            if (!refresh) owner!.SetInputs(inputs, null);
            trackLocalPreview = !allowApi;
            var request = new { boundary = session.Boundary?.Ring,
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
                currentResultRun = owner;
                if (owner != null) EnableRunInputs(owner, inputs);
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
            }, refreshing: refresh, progress: owner, turn: turn);
        }
        catch (Exception error)
        {
            if (!IsDisposed) ShowStatus(error.Message);
            return "未完成";
        }
    }

    private async Task<string> ExecuteAsync(string operation, object input, bool allowApi, Action<JsonElement> finish,
        Action<string>? appendText = null, bool refreshing = false, AgentProgressCard? progress = null,
        RequirementAnalysisCard? analysis = null, string? analysisStep = null, CoordinatorTurn? turn = null)
    {
        if (session.Running is not null)
            return "未完成";
        using var review = BeginReview(operation);
        using var cancellation = new CancellationTokenSource();
        session.Running = cancellation;
        session.Revision++;
        var expected = CurrentDesignInput();
        var document = RhinoDoc.ActiveDoc?.RuntimeSerialNumber;
        UpdateButtons();
        var ordinaryQuestion = operation == "conversation";
        ShowStatus(refreshing ? "后端已更新，正在刷新当前预览。" : "");
        // Keep the displayed stages and preview together if a backend refresh fails.
        List<JsonElement>? refreshedStages = refreshing ? [] : null;
        var refreshTime = refreshing ? System.Diagnostics.Stopwatch.StartNew() : null;
        var agent = operation switch { "requirements" => "requirements", "topology" => "topology", "run" => "plan_workflow", _ => null };
        var ownsTurn = !refreshing && agent != null && turn == null;
        if (ownsTurn) turn = NewLocalTurn();
        string? dispatch = null;
        var outcome = "未完成";
        var received = false;
        JsonElement execution = default;
        Action? dismissThinking = null;
        void EndThinking()
        {
            dismissThinking?.Invoke();
            dismissThinking = null;
        }
        try
        {
            if (analysis != null)
                analysis.Start(analysisStep ?? operation);
            else if (ordinaryQuestion)
                dismissThinking = chat.ShowThinking();
            else if (!refreshing && progress == null)
            {
                var initial = operation switch
                {
                    "chat" => "正在分析空间清单",
                    "propose" => "正在准备调用",
                    "topology" => "正在准备拓扑设计请求",
                    _ => "正在准备平面生成"
                };
                progress = BeginProgress(initial);
            }
            if (agent != null && turn != null)
            {
                progress?.ShowToolGroup();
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
                if (item.String("kind") == "text_delta" && item.String("text") is { } chunk)
                {
                    EndThinking();
                    progress?.ReceivingReply();
                    appendText?.Invoke(chunk);
                }
                else if (item.String("kind") == "stage")
                {
                    if (dispatch != null && item.String("status") is { } phase && phase is "received" or "running")
                        turn!.AdvanceDesign(agent!, dispatch, phase, item.Value("execution").String("input_version"));
                    if (operation == "run" && turn != null)
                        turn.ObserveWorkflow(item);
                    if (item.String("stage") == "execution")
                    {
                        analysis?.UpdateStage(item);
                        return;
                    }
                    if (refreshedStages != null) refreshedStages.Add(item.Clone());
                    else if (analysis != null) analysis.UpdateStage(item);
                    else progress?.UpdateStage(item, operation is "run" or "propose");
                }
            }, cancellation.Token, reviewDirectory: reviewDirectory.Value, execution: dispatch == null ? null :
                new ExecutionScope(session.SessionId, turn!.TurnId, dispatch, turn.TurnId));
            cancellation.Token.ThrowIfCancellationRequested();
            EndThinking();
            ShowStatus("");
            VerifyRequestDocument(document);
            if (!expected.Equals(CurrentDesignInput())) throw new StaleExecutionException("设计输入已更新，已忽略旧版结果。");
            execution = result.Value("execution");
            finish(result);
            received = true;
            analysis?.Finish(result);
            if (refreshedStages != null) progress?.ReplaceStages(refreshedStages, session.Confirmed, refreshTime!.Elapsed);
            progress?.Finish(operation switch
            {
                "run" when result.String("status") == "completed" => "方案审查已完成",
                "run" => "平面生成未通过质检",
                "propose" => "已拟定空间清单",
                "chat" => "空间清单处理完成",
                "topology" => "空间图谱已生成",
                _ => "设计任务完成"
            });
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
            session.Revision++;
            outcome = "已取消";
            ShowStatus("已停止本次运行。");
            if (!refreshing) progress?.Finish("已停止", "abort", "已停止这次运行，没有写入 Rhino。");
            analysis?.Finish(default, "已停止", "已停止这次操作。");
            if (turn == null && operation != "run" && analysis == null) chat.Say("已停止这次运行，没有写入 Rhino。");
            return "已取消";
        }
        catch (Exception error)
        {
            if (error is StaleExecutionException) outcome = "已过期";
            session.Revision++;
            ShowStatus($"执行失败：{error.Message}");
            if (!refreshing) progress?.Finish("运行失败", "error", error.Message);
            analysis?.Finish(default, "运行失败", error.Message);
            if (operation != "run" && analysis == null) chat.Say($"这一步没有完成：{error.Message}");
            return "未完成";
        }
        finally
        {
            EndThinking();
            if (!IsDisposed && dispatch != null)
            {
                if (received) turn!.EndDesign(agent!, dispatch, outcome, execution);
                else turn!.InterruptDesign(agent!, outcome);
                if (ownsTurn) turn.Finish(outcome);
            }
            session.Running = null;
            UpdateButtons();
        }
    }

    private static void VerifyRequestDocument(uint? document)
    {
        if (document != RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
            throw new StaleExecutionException("已切换 Rhino 文档，请在目标文档中重新发起请求。");
    }

}
