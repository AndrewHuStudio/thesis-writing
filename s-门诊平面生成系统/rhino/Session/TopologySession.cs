using System.Text.Json;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private Panel? topologyCard;
    private Action? archiveTopologyCard;
    private readonly Dictionary<(uint Document, string Checksum), TopologyGraphWindow> graphWindows = new();
    private JsonElement previousDesign, previousEvidence;
    private bool HasTopology => session.Topology.ValueKind == JsonValueKind.Object;

    private void ClearTopology()
    {
        archiveTopologyCard?.Invoke();
        archiveTopologyCard = null;
        topologyCard = null;
        session.Topology = session.TopologyInput = default;
        session.ConfirmedTopology = session.GeneratedTopology = null;
        previousDesign = previousEvidence = default;
    }

    private void InvalidateDesign()
    {
        var design = session.Topology.String("design_version") != null ? session.Topology : previousDesign;
        var evidence = HasTopology ? session.TopologyInput : previousEvidence;
        ClearTopology();
        previousDesign = design;
        previousEvidence = evidence;
    }

    private string TopologyOutcome() => session.Topology.String("status") switch
    {
        "awaiting_input" => "待补资料", "blocked" => "硬约束冲突", "initial_assumption" => "初始假设", _ => "待确认拓扑"
    };

    private async Task StartZoneTopology(string? feedback = null, string? intent = null, JsonElement? task = null, CoordinatorTurn? turn = null)
    {
        if (session.Running != null || DecisionBlocks(feedback == null ? "start_topology" : "revise_topology")) return;
        var selected = session.Boundary;
        var doc = RhinoDoc.ActiveDoc;
        selected?.VerifyDocument(doc);
        var land = SelectedSiteRedline(doc);
        var data = new Dictionary<string, object?>();
        if ((intent ?? session.TopologyInput.String("intent")) is { Length: > 0 } goal) data["intent"] = goal;
        session.SiteFrame?.VerifyDocument(doc);
        var setback = SelectedSetback(doc);
        if (selected != null || land != null || setback != null)
            data["site"] = new { boundary = selected?.Ring, fixed_world = FixedWorldRing(selected, doc), redline = land, setback, entrance_edge = session.EntranceEdge,
                entrance_point = selected?.FixedEntrance(session.EntranceEdge) };
        if (session.Program != null) data["brief"] = session.Program;
        else if (!string.IsNullOrWhiteSpace(session.BriefText)) data["brief"] = new { text = session.BriefText };
        var cases = session.CaseReport.Items("options").Concat(session.Research.Value("cases").Items("options"))
            .DistinctBy(row => row.String("url") ?? row.String("name")).ToArray();
        if (cases.Length > 0) data["cases"] = cases;
        var clauses = session.Research.Value("standards").Items("clauses").ToArray();
        if (clauses.Length > 0) data["standards"] = clauses;
        var snapshot = JsonSerializer.SerializeToElement(data);
        var prior = session.Topology.String("design_version") != null ? session.Topology : previousDesign;
        var priorInput = HasTopology ? session.TopologyInput : previousEvidence;
        var delta = new Dictionary<string, object?>(data);
        if (prior.ValueKind == JsonValueKind.Object && priorInput.ValueKind == JsonValueKind.Object)
            foreach (var field in priorInput.EnumerateObject())
            {
                if (!snapshot.TryGetProperty(field.Name, out var value)) delta[field.Name] = null;
                else if (value.GetRawText() == field.Value.GetRawText()) delta.Remove(field.Name);
            }
        await RunTopology(new { input = delta, feedback, topology_task = task, base_checksum = prior.String("checksum"),
            generation_target = session.Confirmed && session.PlacementFrame != null ? "single_zone" : null,
            previous = prior.ValueKind == JsonValueKind.Object
            ? (JsonElement?)prior : null }, snapshot, () => selected?.VerifyDocument(RhinoDoc.ActiveDoc), feedback != null, turn);
    }

    private Task StartFloorTopology(JsonElement packet, string? feedback = null, JsonElement? task = null, CoordinatorTurn? turn = null)
    {
        FloorDocument();
        var prior = HasTopology ? session.Topology : previousDesign;
        return RunTopology(new { packet, explore = true, base_checksum = prior.String("checksum"), feedback, topology_task = task,
            previous = prior.String("design_version") != null ? (JsonElement?)prior : null },
            packet, () => FloorDocument(), feedback != null, turn);
    }

    private Task StartDraftTopology(string? feedback = null, JsonElement? task = null, CoordinatorTurn? turn = null,
        bool reviewed = false)
    {
        if (!reviewed && feedback == null)
        {
            var blocked = session.PendingDecision.String("blocked_action");
            if (blocked is not ("mark_floor_entries" or "review_floor_entries" or "collect_entry_type" or "review_site_standards" or "resolve_standard_conditions") &&
                DecisionBlocks("start_topology")) return Task.CompletedTask;
            if (DiscussingSite)
            {
                chat.Explain("请先在聊天里补充或确认上面的场地和医院条件，我会把确认后的版本交给拓扑设计。");
                return Task.CompletedTask;
            }
            if (HasReviewedSite && blocked is null)
                return StartDraftTopology(feedback, task, turn, reviewed: true);
            if (floorPreview.CanMark && !NeedsFloorEntries && (blocked is null or "mark_floor_entries"))
                return ReviewSiteInChat();
            var trace = turn ?? NewLocalTurn();
            var owner = session;
            floorTopologyReview = new FloorTopologyReview(owner, owner.FloorSavePath, trace, async waiting =>
            {
                await StartDraftTopology(feedback, task, trace, reviewed: true);
                if (owner != session || topologyStandardsTurn == trace) return;
                if (waiting && task?.String("request") is { Length: > 0 } goal && HasTopology)
                    await CoordinateAsync(goal, designResult: new { action = "start_topology", status = TopologyOutcome(),
                        execution = trace.LastDesignExecution }, continuing: trace);
                else if (turn == null) trace.Finish(trace.LastDesignOutcome ?? "未完成");
            });
            return ResumeFloorTopologyReview();
        }
        if (DecisionBlocks(feedback == null ? "start_topology" : "revise_topology")) return Task.CompletedTask;
        FloorDocument();
        if (feedback != null && task?.Value("candidate_repair").ValueKind == JsonValueKind.Object)
            return RunTopology(new { previous = session.Topology, floor_draft = session.FloorDraft, topology_task = task },
                session.FloorDraft, () => FloorDocument(), true, turn);
        if (feedback != null)
            return RunTopology(new { previous = session.Topology, base_checksum = session.Topology.String("checksum"),
                feedback, topology_task = task }, session.FloorDraft, () => FloorDocument(), true, turn);
        var prior = HasTopology ? session.Topology : previousDesign;
        return RunTopology(new { floor_draft = session.FloorDraft, topology_task = task,
            research = session.Research.ValueKind == JsonValueKind.Object ? (JsonElement?)session.Research : null,
            previous = prior.String("design_version") != null ? (JsonElement?)prior : null },
            session.FloorDraft, () => FloorDocument(), false, turn);
    }

    private async Task RunTopology(object request, JsonElement input, Action verify, bool revising, CoordinatorTurn? turn = null)
    {
        var owner = session;
        var trace = turn ?? NewLocalTurn();
        var outcome = await ExecuteAsync("topology", request, useAdvice.Checked == true, result =>
        {
            if (owner != session || RhinoDoc.ActiveDoc?.RuntimeSerialNumber != owner.Document)
                throw new InvalidOperationException("图谱请求所属的 Rhino 文档已切换。");
            verify();
            var graph = result.Value("topology");
            if (graph.String("schema_version") != "space_topology.v1" || graph.String("checksum") is null)
                throw new InvalidOperationException("未收到可读取的空间图谱。");
            if (session.PlacementFrame != null && HasTopology) ClearPlan();
            session.Topology = graph.Clone();
            previousDesign = previousEvidence = default;
            session.TopologyInput = input.ValueKind == JsonValueKind.Object ? input.Clone() : default;
            session.ConfirmedTopology = session.GeneratedTopology = null;
            if (!TopologyRequirementsPending(graph)) ShowTopologyCard();
        }, turn: trace);
        if (outcome == "已完成" && owner == session && HasTopology && TopologyRequirementsPending(session.Topology))
        {
            topologyStandardsTurn = trace;
            OfferStandards("review_topology_standards", session.Topology.Value("requirements_review"), trace);
        }
        else if (turn == null) trace.Finish(trace.LastDesignOutcome ?? outcome);
        if (outcome != "已完成" && revising && HasTopology)
            chat.Explain("修改未应用，已保留上一版图谱。");
    }

    private async Task SaveTopologyRequirement(string id, string choice)
    {
        var owner = session;
        var graph = owner.Topology;
        var checksum = graph.String("checksum");
        var trace = topologyStandardsTurn ?? NewLocalTurn();
        await RunTopology(new { previous = graph, base_checksum = checksum,
            review_requirement = new { item_id = id, choice } }, owner.TopologyInput, () =>
        {
            if (owner != session || owner.Topology.String("checksum") != checksum)
                throw new InvalidOperationException("图谱已更新，请在当前版本核对。");
        }, false, trace);
        if (owner != session || owner.Topology.String("checksum") == checksum)
        {
            RenderDecisionCard(resend: true);
            return;
        }
        if (TopologyRequirementsPending(owner.Topology)) return;
        topologyStandardsTurn = null;
        SetPendingDecision(default);
        trace.Finish(TopologyOutcome());
    }

    private Task NewTopologyVersion()
    {
        if (!HasFloor) return StartZoneTopology();
        return session.TopologyInput.String("schema_version") == "floor_topology_input.v1"
            ? StartFloorTopology(session.TopologyInput) : StartDraftTopology();
    }

    private Task ReviseTopology(string text, JsonElement? task = null, CoordinatorTurn? turn = null)
    {
        if (!HasTopology || DecisionBlocks("revise_topology")) return Task.CompletedTask;
        var feedback = text.Trim();
        if (feedback.StartsWith("修改拓扑：") || feedback.StartsWith("修改拓扑:")) feedback = feedback[5..].Trim();
        if (feedback.Length == 0)
        {
            chat.Explain("请写出希望调整的空间或连接关系。");
            return Task.CompletedTask;
        }
        if (!HasFloor) return StartZoneTopology(feedback, task: task, turn: turn);
        return session.TopologyInput.String("schema_version") == "floor_requirements.v1"
            ? StartDraftTopology(feedback, task, turn) : StartFloorTopology(session.TopologyInput, feedback, task, turn);
    }

    private void ShowTopologyCard() => AddTopologyCard(session.Topology, true);

    private void AddTopologyCard(JsonElement graph, bool current, uint? historyOwner = null)
    {
        var document = historyOwner ?? session.Document;
        var viewingDocument = session.Document;
        var checksum = graph.String("checksum");
        bool IsCurrent() => current && document == RhinoDoc.ActiveDoc?.RuntimeSerialNumber &&
            session.Document == document && checksum == session.Topology.String("checksum");
        if (current && topologyCard?.Tag is JsonElement shown && shown.String("checksum") == checksum &&
            chat.CurrentRows().Contains(topologyCard)) return;
        var card = new ThreadCard { Tag = graph.Clone() };
        var preview = TopologyGraphWindow.ProjectGraph(graph);
        var eligible = (graph.String("scope") == "zone" || graph.Value("handoff").ValueKind == JsonValueKind.Object &&
            session.Confirmed && session.PlacementFrame != null) && !graph.Items("checks").Any(c => c.String("status") == "failed") &&
            !TopologyRequirementsPending(graph);
        void Render() => card.ShowState(new { kind = "topology", graph = preview, generate = current && eligible },
            message => SafelyAsync(async () =>
            {
                if (viewingDocument != RhinoDoc.ActiveDoc?.RuntimeSerialNumber || !chat.CurrentRows().Contains(card)) return;
                if (message.String("action") == "open") { OpenGraph(document, graph); return; }
                if (IsCurrent() && session.Running == null && message.String("action") == "generate" && eligible)
                    await GenerateFromTopology();
            }));
        if (current)
        {
            archiveTopologyCard?.Invoke();
            topologyCard = card;
            archiveTopologyCard = () => { current = false; if (!card.IsDisposed) Render(); };
        }
        Render();
        chat.Add(card);
        chat.Follow();
    }

    private static string RevisionPrefix(JsonElement graph) =>
        $"修改拓扑（第 {graph.Number("revision"):0} 版 · {graph.String("checksum")}）：";

    private void OpenTopology()
    {
        if (HasTopology) OpenGraph(session.Document, session.Topology);
    }

    private void OpenGraph(uint document, JsonElement graph)
    {
        var key = (document, graph.String("checksum") ?? throw new InvalidOperationException("图谱缺少校验码。"));
        if (graphWindows.TryGetValue(key, out var open))
        {
            if (open.WindowState == System.Windows.WindowState.Minimized) open.WindowState = System.Windows.WindowState.Normal;
            open.Activate();
            return;
        }
        var window = new TopologyGraphWindow(graph);
        graphWindows.Add(key, window);
        window.Closed += (_, _) => graphWindows.Remove(key);
        try { window.Show(); }
        catch { graphWindows.Remove(key); window.Close(); throw; }
    }

    private void CloseGraphWindows(uint? document = null)
    {
        foreach (var entry in graphWindows.ToArray())
            if (document == null || entry.Key.Document == document) entry.Value.Close();
    }

    private Task GenerateFromTopology() => GenerateReviewedPlan();

    private static bool TopologyRequirementsPending(JsonElement graph)
    {
        if (graph.String("floor_draft_revision") != null && graph.Value("schedule_released").ValueKind == JsonValueKind.False)
            return false;
        var review = graph.Value("requirements_review");
        var choices = review.Value("choices");
        return review.Items("items").Any(item => choices.String(item.String("id") ?? "") is not ("adopt" or "decline"));
    }

    private async Task<string> GenerateReviewedPlan(Action<JsonElement>? onFailedAttempts = null, CoordinatorTurn? turn = null)
    {
        if (session.Running != null || !HasTopology || HasFloor || DecisionBlocks("generate_plan")) return "未完成";
        if (TopologyRequirementsPending(session.Topology))
        {
            chat.Explain("请先核对本版拓扑要求，并复核有疑义的必需项。");
            return "未完成";
        }
        if (session.Topology.String("design_version") != null &&
            (session.Topology.Value("handoff").ValueKind != JsonValueKind.Object || !session.Confirmed))
        {
            chat.Explain(session.Topology.String("handoff_reason") ?? "请先核对并确认单区清单。");
            return "未完成";
        }
        var checksum = session.Topology.String("checksum");
        if (checksum == null) return "未完成";
        if (checksum == session.GeneratedTopology && session.Report.String("status") == "completed")
        {
            ShowStatus("这版图谱已有通过质检的方案，可直接查看。");
            return "已完成";
        }
        session.ConfirmedTopology = checksum;
        var outcome = await RunGenerationAsync(false, onFailedAttempts: onFailedAttempts, turn: turn);
        if (outcome == "已完成" && session.Topology.String("checksum") == checksum && session.Report.String("status") == "completed")
            session.GeneratedTopology = checksum;
        return outcome;
    }

    private void RestoreTopology(object snapshot)
    {
        if (LiveStateValues.Read(snapshot, "topologyInput") is JsonElement { ValueKind: JsonValueKind.Object } input)
            session.TopologyInput = input.Clone();
        if (LiveStateValues.Read(snapshot, "topology") is not JsonElement { ValueKind: JsonValueKind.Object } graph) return;
        session.Topology = graph.Clone();
        session.ConfirmedTopology = LiveStateValues.Read(snapshot, "confirmedTopology") as string;
        if (LiveStateValues.Read(snapshot, "generatedTopology") is string generated && generated == graph.String("checksum"))
            session.GeneratedTopology = generated;
        if (!TopologyRequirementsPending(graph)) ShowTopologyCard();
    }
}
