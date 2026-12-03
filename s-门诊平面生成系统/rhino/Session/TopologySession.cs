using System.Text.Json;
using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private Panel? topologyCard;
    private JsonElement previousDesign, previousEvidence;
    private bool HasTopology => session.Topology.ValueKind == JsonValueKind.Object;

    private void ClearTopology()
    {
        if (topologyCard != null) topologyCard.Visible = false;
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
        if (session.Running != null || DecisionBlocks("confirm_topology")) return;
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
        await RunTopology(new { input = delta, feedback, topology_task = task,
            previous = prior.ValueKind == JsonValueKind.Object
            ? (JsonElement?)prior : null }, snapshot, () => selected?.VerifyDocument(RhinoDoc.ActiveDoc), feedback != null, turn);
    }

    private Task StartFloorTopology(JsonElement packet, string? feedback = null, JsonElement? task = null, CoordinatorTurn? turn = null)
    {
        FloorDocument();
        var prior = HasTopology ? session.Topology : previousDesign;
        return RunTopology(new { packet, explore = true, feedback, topology_task = task,
            previous = prior.String("design_version") != null ? (JsonElement?)prior : null },
            packet, () => FloorDocument(), feedback != null, turn);
    }

    private Task StartDraftTopology(string? feedback = null, JsonElement? task = null, CoordinatorTurn? turn = null)
    {
        if (DecisionBlocks(feedback == null ? "start_topology" : "revise_topology")) return Task.CompletedTask;
        FloorDocument();
        if (feedback != null)
            return RunTopology(new { previous = session.Topology, feedback, topology_task = task }, session.FloorDraft, () => FloorDocument(), true, turn);
        var prior = HasTopology ? session.Topology : previousDesign;
        return RunTopology(new { floor_draft = session.FloorDraft, topology_task = task,
            previous = prior.String("design_version") != null ? (JsonElement?)prior : null },
            session.FloorDraft, () => FloorDocument(), false, turn);
    }

    private async Task RunTopology(object request, JsonElement input, Action verify, bool revising, CoordinatorTurn? turn = null)
    {
        var outcome = await ExecuteAsync("topology", request, useAdvice.Checked == true, result =>
        {
            verify();
            var graph = result.Value("topology");
            if (graph.String("schema_version") != "space_topology.v1" || graph.String("checksum") is null)
                throw new InvalidOperationException("未收到可读取的空间图谱。");
            if (topologyCard != null) topologyCard.Visible = false;
            if (revising && session.PlacementFrame != null) ClearPlan();
            session.Topology = graph.Clone();
            previousDesign = previousEvidence = default;
            session.TopologyInput = input.ValueKind == JsonValueKind.Object ? input.Clone() : default;
            session.ConfirmedTopology = null;
            ShowTopologyCard();
        }, turn: turn);
        if (outcome != "已完成" && revising && HasTopology)
            chat.Explain("修改未应用，已保留上一版图谱。");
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

    private void ShowTopologyCard()
    {
        var graph = session.Topology;
        var column = ChatLayout.Column(7);
        column.Items.Add(Note($"空间拓扑图谱 · 第 {graph.Number("revision"):0} 版"));
        var details = ChatLayout.Column(5);
        foreach (var question in graph.Items("questions")) column.Items.Add(Note(question.GetString() ?? ""));
        var model = graph.Value("model").Value("access_gcn");
        if (model.Value("types_by_id") is { ValueKind: JsonValueKind.Object } mapped)
        {
            var suggestions = graph.Items("candidates").Count(e => e.Value("nominated").ValueKind == JsonValueKind.True);
            var adopted = graph.Items("edges").Count(e => e.Value("model_evidence").ValueKind == JsonValueKind.Object);
            details.Items.Add(Note($"GCN 覆盖 {mapped.EnumerateObject().Count()} 个空间，跳过 {model.Items("unmapped_ids").Count()} 个 · 提名 {suggestions} 对，所选方案采纳 {adopted} 对"));
        }
        else if (graph.String("model_status") is { } modelStatus && modelStatus is not ("not_run" or "not_requested"))
            details.Items.Add(Note($"本次按规则推理 · {modelStatus}"));
        if (graph.String("strategy_note") is { } note) details.Items.Add(Note(note));
        foreach (var field in new[] { "assumptions", "zoning" })
            foreach (var line in graph.Items(field)) details.Items.Add(Note(line.GetString() ?? ""));
        if (!graph.Items("nodes").Any())
            foreach (var template in graph.Items("templates"))
            {
                var types = string.Join("、", template.Items("types").Select(t => t.GetString()));
                var name = template.String("title") ?? template.String("id");
                details.Items.Add(Note($"案例模板 · {name} · {types}"));
                foreach (var pattern in template.Items("patterns"))
                    details.Items.Add(Note(string.Join(" · ", pattern.EnumerateArray().Select(p => p.GetString()))));
                if (template.String("note") is { Length: > 0 } summary) details.Items.Add(Note(summary));
            }
        foreach (var candidate in graph.Items("alternatives"))
        {
            var id = candidate.String("id")!;
            var name = id switch { "central" => "中心交通", "separated" => "分流组织", "axial" => "主轴串联", _ => "功能组团" };
            var score = candidate.Number("score");
            var button = ButtonFor(score == null ? $"{name} · 存在硬约束冲突" : $"{name} · {score:0.000}"
                + (graph.String("selected") == id ? " · 已选" : ""));
            button.Enabled = score != null && graph.String("selected") != id;
            button.Click += async (_, _) => await SafelyAsync(() => SelectDesign(graph, id));
            column.Items.Add(button);
        }
        var failed = graph.Items("checks").Count(check => check.String("status") == "failed");
        var pending = graph.Items("checks").Count(check => check.String("status") == "pending");
        details.Items.Add(Note($"{graph.Items("nodes").Count()} 个空间节点 · {graph.Items("edges").Count()} 条关系"
            + (failed > 0 ? $" · {failed} 项冲突" : "") + (pending > 0 ? $" · {pending} 项待核对" : "")));
        if (failed > 0) column.Items.Add(Note($"有 {failed} 项空间关系冲突需要处理。"));
        column.Items.Add(new AnalysisDisclosure(details, "查看推理依据与检查结果", false));
        var open = ButtonFor("查看空间图谱", primary: true);
        open.Click += (_, _) => Safely(OpenTopology);
        var revise = ButtonFor("提出修改");
        revise.Click += (_, _) => { LoadPrompt("修改拓扑："); composer.Focus(); };
        var actions = ChatLayout.Column(4);
        actions.Items.Add(open);
        actions.Items.Add(revise);
        if ((graph.String("scope") == "zone" || graph.Value("handoff").ValueKind == JsonValueKind.Object
                 && session.Confirmed && session.PlacementFrame != null) && failed == 0)
        {
            var generate = ButtonFor("确认拓扑并生成平面");
            generate.Click += async (_, _) =>
            {
                if (session.Topology.String("checksum") == graph.String("checksum"))
                    await SafelyAsync(GenerateFromTopology);
            };
            actions.Items.Add(generate);
        }
        column.Items.Add(actions);
        topologyCard = new Panel { Content = column, Padding = new Eto.Drawing.Padding(10) };
        chat.Add(topologyCard);
        chat.Follow();
    }

    private Task SelectDesign(JsonElement graph, string id)
    {
        if (session.Running != null || DecisionBlocks("revise_topology") || graph.String("checksum") != session.Topology.String("checksum"))
            return Task.CompletedTask;
        void VerifySource()
        {
            if (HasFloor) FloorDocument();
            else session.PlacementFrame?.VerifyDocument(RhinoDoc.ActiveDoc);
        }
        VerifySource();
        return RunTopology(new { previous = graph, select = id }, session.TopologyInput, VerifySource, true);
    }

    private void OpenTopology()
    {
        if (!HasTopology) return;
        if (HasFloor) FloorDocument();
        else session.PlacementFrame?.VerifyDocument(RhinoDoc.ActiveDoc);
        using var dialog = new TopologyGraphDialog(session.Topology);
        dialog.ShowModal(composer);
    }

    private Task GenerateFromTopology() => GenerateReviewedPlan();

    private async Task<string> GenerateReviewedPlan(Action<JsonElement>? onFailedAttempts = null, CoordinatorTurn? turn = null)
    {
        if (session.Running != null || !HasTopology || HasFloor || DecisionBlocks("generate_plan")) return "未完成";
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
        if (LiveStateValues.Read(snapshot, "topology") is not JsonElement { ValueKind: JsonValueKind.Object } graph) return;
        session.Topology = graph.Clone();
        if (LiveStateValues.Read(snapshot, "topologyInput") is JsonElement { ValueKind: JsonValueKind.Object } input)
            session.TopologyInput = input.Clone();
        session.ConfirmedTopology = LiveStateValues.Read(snapshot, "confirmedTopology") as string;
        if (LiveStateValues.Read(snapshot, "generatedTopology") is string generated && generated == graph.String("checksum"))
            session.GeneratedTopology = generated;
        ShowTopologyCard();
    }
}
