using System.Text.Json;
using System.Text.Json.Nodes;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private JsonObject GenerationInputs(bool example)
    {
        var selected = session.Boundary!;
        return new JsonObject
        {
            ["boundary"] = $"{selected.Area:0.##} m² · {selected.Ring.Length - 1} 条边",
            ["entrance"] = session.EntranceEdge is int edge ? $"第 {edge + 1} 边 · {selected.EdgeLength(edge):0.##} m" : "按轮廓自动推定",
            ["rooms"] = $"{(session.Program?["rooms"] as JsonArray)?.Count ?? 0} 间房 · {(session.Confirmed ? "已确认" :
                session.Program?["draft_source"]?.ToString() == "model_inference" ? "按模型建议预览" : "按当前草稿预览")}",
            ["case_name"] = session.Program?["case_name"]?.ToString(),
            ["case_note"] = session.Program?["case_name"] != null && session.Program["assumptions"] is JsonArray { Count: > 0 } notes
                ? notes[0]?.ToString() : null,
            ["example"] = example || (selected.Source == Guid.Empty && selected.BriefGeometry == null)
        };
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
        bool coordinated = false, Action<JsonElement>? onFailedAttempts = null)
    {
        if (session.Running != null || session.Boundary is null || session.Program is null || (!session.Confirmed && !(useDraft && DraftHasDimensions())))
            return "未完成";
        if (DecisionBlocks("generate_plan")) return "等待建筑师决定";
        try
        {
            session.Boundary.VerifyDocument(RhinoDoc.ActiveDoc);
            var allowApi = useAdvice.Checked == true;
            var inputs = refresh && currentResultRun?.Inputs is { } existing ? existing : GenerationInputs(example);
            if (!refresh)
            {
                if (!coordinated)
                {
                    var rooms = (session.Program["rooms"] as JsonArray)?.Count ?? 0;
                    chat.Explain($"清单里有 {rooms} 间房。我会沿用这份清单，先请平面拓扑智能体分析房间之间的连通关系，再生成平面并检查布局。");
                }
            }
            RemoveBoundaryCard();
            var owner = refresh ? currentResultRun : BeginProgress("正在准备平面生成");
            if (!refresh) owner!.SetInputs(inputs, null);
            trackLocalPreview = !allowApi;
            var selectedBoundary = session.Boundary;
            var request = new { boundary = selectedBoundary.Ring, entrance_edge = session.EntranceEdge,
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
            }, refreshing: refresh, progress: owner);
        }
        catch (Exception error)
        {
            if (!IsDisposed) ShowStatus(error.Message);
            return "未完成";
        }
    }

    private async Task<string> ExecuteAsync(string operation, object input, bool allowApi, Action<JsonElement> finish,
        Action<string>? appendText = null, bool refreshing = false, AgentProgressCard? progress = null,
        RequirementAnalysisCard? analysis = null, string? analysisStep = null)
    {
        if (session.Running is not null)
            return "未完成";
        using var cancellation = new CancellationTokenSource();
        session.Running = cancellation;
        var version = ++session.Revision;
        var document = RhinoDoc.ActiveDoc?.RuntimeSerialNumber;
        UpdateButtons();
        var ordinaryQuestion = operation == "conversation";
        ShowStatus(refreshing ? "后端已更新，正在刷新当前预览。" : "");
        // Keep the displayed stages and preview together if a backend refresh fails.
        List<JsonElement>? refreshedStages = refreshing ? [] : null;
        var refreshTime = refreshing ? System.Diagnostics.Stopwatch.StartNew() : null;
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
                    "topology" => "平面拓扑智能体正在设计空间图谱",
                    _ => "正在准备平面生成"
                };
                progress = BeginProgress(initial);
            }
            var result = await backend.InvokeAsync(operation, input, allowApi, item =>
            {
                if (version != session.Revision || cancellation.IsCancellationRequested)
                    return;
                if (item.String("kind") == "text_delta" && item.String("text") is { } chunk)
                {
                    EndThinking();
                    progress?.ReceivingReply();
                    appendText?.Invoke(chunk);
                }
                else if (item.String("kind") == "stage")
                {
                    if (refreshedStages != null) refreshedStages.Add(item.Clone());
                    else if (analysis != null) analysis.UpdateStage(item);
                    else progress?.UpdateStage(item, operation is "run" or "propose");
                }
            }, cancellation.Token);
            cancellation.Token.ThrowIfCancellationRequested();
            EndThinking();
            ShowStatus("");
            VerifyRequestDocument(document);
            finish(result);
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
            return operation == "run" && result.String("status") != "completed" ? "未完成" : "已完成";
        }
        catch (OperationCanceledException)
        {
            trackLocalPreview = false;
            session.Revision++;
            ShowStatus("运行已取消，未写入 Rhino 文档。");
            if (!refreshing) progress?.Finish("已取消", "abort", "已停止这次运行，没有写入 Rhino。");
            analysis?.Finish(default, "已取消", "已停止这次操作。");
            if (operation != "run" && analysis == null) chat.Say("已停止这次运行，没有写入 Rhino。");
            return "已取消";
        }
        catch (Exception error)
        {
            session.Revision++;
            ShowStatus(analysis == null ? $"运行失败：{error.Message}" : "");
            if (!refreshing) progress?.Finish("运行失败", "error", error.Message);
            analysis?.Finish(default, "运行失败", error.Message);
            if (operation != "run" && analysis == null) chat.Say($"这一步没有完成：{error.Message}");
            return "未完成";
        }
        finally
        {
            EndThinking();
            session.Running = null;
            UpdateButtons();
        }
    }

    private static void VerifyRequestDocument(uint? document)
    {
        if (document != RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
            throw new InvalidOperationException("已切换 Rhino 文档，请在目标文档中重新发起请求。");
    }

}
