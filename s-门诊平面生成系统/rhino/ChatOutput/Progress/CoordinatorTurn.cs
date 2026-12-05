using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;
using Wpf = System.Windows.Controls;
using Media = System.Windows.Media;

namespace OutpatientRhino;

internal sealed partial class CoordinatorTurn : Panel
{
    private const string Thinking = "正在思考";
    private readonly StackLayout steps = ChatLayout.Column(4);
    private readonly StackLayout outputs = ChatLayout.Column(0);
    private readonly AnalysisDisclosure section;
    private readonly CrewPulseView crew;
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private readonly UITimer timer = new() { Interval = .25 };
    private long displayedSeconds = -1;
    private string activity = Thinking;
    private readonly List<JsonObject> entries = [];
    private readonly List<RequirementAnalysisCard> children = [];
    private RequirementAnalysisCard? child;
    private string? childCall;
    private AnalysisToolRow? tool;
    private Wpf.TextBlock? liveNote;
    private JsonObject? liveNoteEntry;
    private string? failedStep;
    private string state = Thinking;
    private long elapsed;
    private bool answering;
    internal string? DecisionId { get; set; }
    internal string TurnId { get; private set; } = Guid.NewGuid().ToString("N");
    internal string? SpeakingAction { get; private set; }
    internal bool Answering => answering;
    internal RequirementAnalysisCard? Child => child;
    internal Action<Action> ResizeCrew { set => crew.ResizeRow = value; }
    internal string? LastReceipt { get; private set; }

    internal CoordinatorTurn(Action? holdReading = null, Action<double>? scroll = null)
    {
        crew = new CrewPulseView(scroll ?? (_ => { })) { ReadingDetails = holdReading };
        steps.Padding = new Padding(0, 2, 2, 4);
        var work = ChatLayout.Column(2);
        work.Items.Add(crew);
        work.Items.Add(steps);
        section = new AnalysisDisclosure(work, "", false, summaryOnly: true);
        section.Clicked += (_, _) => { if (section.Expanded) holdReading?.Invoke(); };
        var column = ChatLayout.Column(0);
        column.Items.Add(section);
        column.Items.Add(outputs);
        Content = column;
        UpdateThinkingTime();
        section.SetRunning(true);
        timer.Elapsed += (_, _) => UpdateThinkingTime();
        timer.Start();
    }

    internal void Retire()
    {
        timer.Stop();
        clock.Stop();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing && !IsDisposed)
        {
            Retire();
            timer.Dispose();
        }
        base.Dispose(disposing);
    }

    private void UpdateThinkingTime()
    {
        if (!clock.IsRunning) return;
        var seconds = clock.ElapsedMilliseconds / 1000;
        if (seconds == displayedSeconds) return;
        displayedSeconds = seconds;
        section.SetDetail($"{activity} {FormatDuration(seconds)}");
    }

    private static string FormatDuration(long seconds) =>
        seconds < 60 ? $"{seconds}s" : $"{seconds / 60}m {seconds % 60}s";

    private bool RecordHandoff(JsonElement transfer, string? status = null, string? summary = null)
    {
        if (transfer.String("from") is not { } from || transfer.String("to") is not { } to ||
            HandoffId(transfer) is not { Length: > 0 } id || from == to || HasHandoff(transfer)) return false;
        var record = new JsonObject { ["kind"] = "handoff", ["from"] = from, ["to"] = to,
            ["id"] = id, ["state"] = status, ["summary"] = summary };
        foreach (var field in new[] { "parent_task_id", "parent_invocation_id", "input_version", "output_version" })
            if (transfer.String(field) is { } value) record[field] = value;
        var first = !crew.Visible;
        if (!crew.Observe(record)) return false;
        if (first) section.Expanded = true;
        entries.Add(record);
        return true;
    }

    private static string? HandoffId(JsonElement transfer) => transfer.String("invocation_id") ?? transfer.String("id");

    internal bool HasHandoff(JsonElement transfer) => HandoffId(transfer) is { Length: > 0 } id &&
        entries.Any(entry => entry["kind"]?.ToString() == "handoff" && entry["id"]?.ToString() == id &&
            entry["from"]?.ToString() == transfer.String("from") && entry["to"]?.ToString() == transfer.String("to"));

    internal bool AcceptsEvent(JsonElement item)
    {
        var handoff = item.Value("handoff");
        if (HasHandoff(handoff)) return false;
        if (item.String("task_ref") is { } task)
            return crew.Matches("requirements", task, version: item.String("task_input_version"));
        if (item.String("event") is "returned" or "failed" && handoff.ValueKind == JsonValueKind.Object)
            return handoff.String("from") is { } agent && HandoffId(handoff) is { } id &&
                crew.Matches(agent, id, handoff.String("to"), handoff.String("input_version"));
        if (item.String("event") is "returned" or "failed" && childCall != null) return false;
        return true;
    }

    internal void AdvanceDesign(string agent, string id, string phase, string? version)
    {
        if (!crew.Advance(agent, id, phase, version)) return;
        entries.Add(new JsonObject { ["kind"] = "phase", ["agent"] = agent, ["id"] = id,
            ["phase"] = phase, ["version"] = version });
    }

    private static string AgentName(string? id) => CrewPulseState.Name(id ?? "requirements");

    private static Label ProcessText(string text) => new() { Text = text, Wrap = WrapMode.Word,
        TextColor = System.Windows.SystemParameters.HighContrast ? SystemColors.ControlText : Color.FromArgb(104, 104, 104) };

    // Match the final reply's body typography.
    private static Wpf.TextBlock CommentaryText(string text) => new()
    {
        Text = text,
        TextWrapping = System.Windows.TextWrapping.Wrap,
        FontFamily = new Media.FontFamily("Segoe UI, Microsoft YaHei UI"),
        FontSize = 14,
        LineHeight = 23.1,
        LineStackingStrategy = System.Windows.LineStackingStrategy.BlockLineHeight,
        Padding = new System.Windows.Thickness(0, 2.5, 0, 2.5),
        Foreground = System.Windows.SystemParameters.HighContrast ? System.Windows.SystemColors.ControlTextBrush
            : new Media.SolidColorBrush(Media.Color.FromRgb(35, 35, 35))
    };

    private void Busy(string detail)
    {
        activity = detail;
        displayedSeconds = -1;
        UpdateThinkingTime();
        section.SetRunning(true);
    }

    internal void Append(string text)
    {
        if (liveNote == null)
        {
            if (string.IsNullOrWhiteSpace(text)) return;
            liveNote = CommentaryText("");
            liveNoteEntry = new JsonObject { ["kind"] = "commentary" };
            entries.Add(liveNoteEntry);
            steps.Items.Add(new NativeControlHost(liveNote));
        }
        liveNote.Text += text;
        liveNoteEntry!["text"] = liveNote.Text;
    }

    internal void AgentNote(string? role, string text)
    {
        if (role == null || string.IsNullOrWhiteSpace(text)) return;
        CloseNote();
        var entry = new JsonObject { ["kind"] = "agent_note", ["agent"] = role, ["text"] = text };
        entries.Add(entry);
        AddAgentNote(entry);
    }

    private void AddAgentNote(JsonObject entry)
    {
        var note = new Wpf.StackPanel
        {
            Children =
            {
                AgentMark.Heading(entry["agent"]?.ToString() ?? "requirements"),
                CommentaryText(entry["text"]?.ToString() ?? "")
            }
        };
        steps.Items.Add(new NativeControlHost(note));
    }

    private void CloseNote()
    {
        liveNote = null;
        liveNoteEntry = null;
    }

    internal void BeginCoordination(string detail)
    {
        if (!entries.Any(entry => entry["kind"]?.ToString() == "coordinating"))
        {
            entries.Add(new JsonObject { ["kind"] = "coordinating" });
            crew.Coordinating();
            section.Expanded = true;
        }
        Busy(detail);
    }

    internal void Observe(JsonElement item)
    {
        if (item.String("stage") == "task")
        {
            if ((item.String("task_ref") ?? childCall) is { } id && item.String("status") is { } phase)
                AdvanceDesign("requirements", id, phase, item.String("task_input_version"));
            child?.UpdateStage(item);
            if (item.String("status") == "running" && item.Items("tools").LastOrDefault() is { ValueKind: JsonValueKind.String } step)
                Busy(step.GetString() == "interpret_cases" ? "正在评估案例适用性" : RequirementAnalysisCard.NameOf(step.GetString()!));
            if (item.Value("cases").ValueKind == JsonValueKind.Object) LastReceipt = "已保留案例检索结果";
            if (item.Value("standards") is { ValueKind: JsonValueKind.Object } standardReport)
                LastReceipt = FloorReviewView.StandardSummary(standardReport);
            if (item.Items("verified_findings").Any()) LastReceipt = "已保留核对过原文的解读";
            return;
        }
        switch (item.String("event"))
        {
            case "thinking":
                BeginCoordination(activity == "正在分析场地条件" ? activity : Thinking);
                break;
            case "retry":
                CloseNote();
                Busy("正在重试");
                break;
            case "speaking":
                var decision = SpeakingAction = item.String("action");
                answering = decision is "final" or "ask" or "request_decision" or "pick_setback" or "pick_boundary" or
                    "pick_site_redline" or "attach_brief";
                if (answering) CloseNote();
                if (answering && entries.Count == 0)
                {
                    var note = decision switch
                    {
                        "ask" => "已回复并提问",
                        "request_decision" => "准备提交待决问题",
                        "generate_plan" => "准备交接空间清单与建筑轮廓",
                        _ => "直接回答"
                    };
                    entries.Add(new JsonObject { ["kind"] = "note", ["text"] = note });
                    steps.Items.Add(ProcessText(note));
                }
                Busy(answering ? "正在回答" : "正在分析");
                break;
            case "call":
                if (item.String("action") is not { } action) return;
                CloseNote();
                section.SetRunning(false);
                if (item.Value("delegated").ValueKind == JsonValueKind.True)
                {
                    if (HasHandoff(item.Value("handoff"))) return;
                    if (!RecordHandoff(item.Value("handoff"), summary: item.String("name"))) return;
                    var entry = new JsonObject { ["kind"] = "child", ["agent"] = item.Value("handoff").String("to"),
                        ["task"] = item.String("name") };
                    entries.Add(entry);
                    child = AddChild(entry);
                    childCall = HandoffId(item.Value("handoff"));
                    child.Start(action);
                    activity = item.String("name") ?? child.CurrentStep ?? "工作中";
                }
                else
                {
                    var call = new JsonObject { ["kind"] = "tool", ["tool"] = item.String("name") ?? RequirementAnalysisCard.NameOf(action),
                        ["state"] = "进行中", ["lines"] = new JsonArray() };
                    entries.Add(call);
                    tool = AddTool(call);
                    activity = tool.Name;
                }
                break;
        }
    }

    internal RequirementAnalysisCard RequirementLog(string action)
    {
        var entry = new JsonObject { ["kind"] = "child", ["agent"] = "requirements", ["task"] = RequirementAnalysisCard.NameOf(action) };
        entries.Add(entry);
        return AddChild(entry);
    }

    private RequirementAnalysisCard AddChild(JsonObject entry)
    {
        var owner = new RequirementAnalysisCard(separateResult: true,
            executor: AgentName(entry["agent"]?.ToString()), context: entry["context"]?.ToString(),
            taskName: entry["task"]?.ToString());
        children.Add(owner);
        steps.Items.Add(owner);
        outputs.Items.Add(owner.ResultSlot);
        return owner;
    }

    private AnalysisToolRow AddTool(JsonObject call)
    {
        var row = new AnalysisToolRow(call, call["tool"]!.ToString(), AgentName("mediplan"), call["context"]?.ToString());
        steps.Items.Add(row.Header);
        return row;
    }

    internal void EndCall(string status, string? summary, JsonElement result = default, JsonElement handoff = default)
    {
        if (HasHandoff(handoff)) return;
        if (HandoffId(handoff) is { } id && handoff.String("from") is { } sender &&
            !crew.Matches(sender, id, handoff.String("to"), handoff.String("input_version"))) return;
        if (child != null && handoff.String("id") == null && status != "已完成")
            RecordInterruption(status);
        CloseNote();
        if (status == "已完成" && !string.IsNullOrWhiteSpace(summary)) LastReceipt = summary;
        if (status == "运行失败")
        {
            failedStep = child?.CurrentStep ?? tool?.Name;
            if (failedStep == null)
            {
                failedStep = activity switch
                {
                    "正在回答" => "生成答复", "正在分析" => "准备执行动作",
                    "正在重试" => "重试调度请求", _ => LastReceipt == null ? "选择执行动作" : "处理工具返回结果"
                };
                var failure = new JsonObject { ["kind"] = "tool", ["tool"] = failedStep,
                    ["state"] = status, ["synthetic"] = true, ["lines"] = new JsonArray() };
                entries.Add(failure);
                tool = AddTool(failure);
            }
        }
        child?.Finish(result, status, status == "已完成" ? null : summary, taskReceipt: summary);
        child = null;
        childCall = null;
        RecordHandoff(handoff, status == "已完成" ? "已返回" : status, summary);
        if (tool != null)
        {
            if (status != "已完成" && summary != null) tool.Note(summary);
            tool.SetState(status, summary);
            tool = null;
        }
    }

    internal void Finish(string status)
    {
        Retire();
        elapsed = clock.ElapsedMilliseconds;
        state = status == "已完成" && LastDesignOutcome is "已取消" or "已过期" or "未完成" ? LastDesignOutcome : status;
        if (state is "未完成" or "运行失败" && HasCompletedStep) state = "部分完成";
        crew.Settle(state);
        section.Expanded = false;
        SetFinished();
    }

    private void SetFinished()
    {
        section.SetRunning(false);
        bool failed = state is "未完成" or "部分完成";
        var caption = failed && failedStep != null ? $"{failedStep}失败 · {state}"
            : $"{CrewPulseState.Caption(state)} {FormatDuration(elapsed / 1000)}";
        var names = new List<string>();
        var childIndex = 0;
        foreach (var entry in entries)
        {
            if (entry["kind"]?.ToString() == "child") names.AddRange(children[childIndex++].ToolNames);
            if (entry["kind"]?.ToString() == "tool" && entry["synthetic"] == null && entry["tool"]?.ToString() is { } name)
                names.Add(name);
        }
        if (!failed && names.Count > 0)
            caption = names.Count == 1 ? $"{names[0]} · {caption}" : $"调用 {names.Count} 次工具 · {caption}";
        section.SetDetail(caption, failed);
    }

    internal void ReconcileDecision(string? activeId)
    {
        if (DecisionId == null || activeId == DecisionId) return;
        DecisionId = null;
        if (state is not ("选线未采用" or "已取消选线")) state = "已完成";
        crew.Settle(state);
        SetFinished();
    }

    internal Dictionary<string, object?> Capture(RequirementAnalysisCard? active) => new()
    {
        ["turn_id"] = TurnId, ["decision_id"] = DecisionId, ["entries"] = entries.Select(entry => entry.DeepClone().AsObject()).ToArray(),
        ["children"] = children.Select(card => card.Capture(card == active)).ToArray(),
        ["state"] = state, ["elapsed"] = state == Thinking ? clock.ElapsedMilliseconds : elapsed,
        ["crewExpanded"] = crew.Expanded, ["failedStep"] = failedStep, ["expanded"] = section.Expanded
    };

    internal RequirementAnalysisCard? Restore(object previous, object? active)
    {
        Retire();
        TurnId = LiveStateValues.Read(previous, "turn_id") as string ?? TurnId;
        crew.Expanded = LiveStateValues.Read(previous, "crewExpanded") is true;
        RequirementAnalysisCard? restoredActive = null;
        var priorChildren = (LiveStateValues.Read(previous, "children") as System.Collections.IEnumerable)?
            .Cast<object>().ToArray() ?? [];
        var savedEntries = (LiveStateValues.Read(previous, "entries") as IEnumerable<JsonObject> ?? []).ToArray();
        var entryTasks = savedEntries.Where(row => row["kind"]?.ToString() == "handoff" &&
            row["to"]?.ToString() == "requirements" && row["summary"]?.ToString() is "提出首层入口类型" or "确认平面入口")
            .Select(row => row["id"]?.ToString()).OfType<string>().ToHashSet();
        var hadWork = savedEntries.Any(record => record["kind"]?.ToString() is "child" or "tool");
        var childIndex = 0;
        string? legacyContext = null;
        foreach (var saved in savedEntries)
        {
            object? priorChild = null;
            if (saved["kind"]?.ToString() == "child")
            {
                if (childIndex >= priorChildren.Length) continue;
                priorChild = priorChildren[childIndex++];
                var records = (LiveStateValues.Read(priorChild, "records") as IEnumerable<JsonObject> ?? []).ToArray();
                if (records.Length > 0 && records.All(row => row["action"]?.ToString() is "suggest_entries" or "confirm_entries"))
                    continue;
            }
            var related = saved["kind"]?.ToString() switch
            {
                "handoff" or "phase" => saved["id"]?.ToString(),
                "crew_tool" => saved["owner_id"]?.ToString(),
                "interrupted" => saved["invocation_id"]?.ToString(),
                _ => null
            };
            if (related != null && entryTasks.Contains(related)) continue;
            var entry = saved.DeepClone().AsObject();
            entries.Add(entry);
            switch (entry["kind"]?.ToString())
            {
                case "commentary":
                    steps.Items.Add(new NativeControlHost(CommentaryText(entry["text"]?.ToString() ?? "")));
                    break;
                case "agent_note":
                    AddAgentNote(entry);
                    break;
                case "interrupted":
                    crew.EndActiveWork(entry["state"]!.ToString(), entry["agent"]?.ToString(), entry["invocation_id"]?.ToString());
                    break;
                case "coordinating":
                    crew.Coordinating();
                    break;
                case "handoff":
                    crew.Observe(entry, animate: false);
                    break;
                case "phase":
                    crew.Advance(entry["agent"]!.ToString(), entry["id"]!.ToString(),
                        entry["phase"]!.ToString(), entry["version"]?.ToString());
                    break;
                case "crew_tool":
                    crew.ObserveTool(entry);
                    break;
                case "child":
                    entry["context"] ??= legacyContext;
                    legacyContext = null;
                    var owner = AddChild(entry);
                    owner.Restore(priorChild!);
                    if (ReferenceEquals(priorChild, active) || LiveStateValues.Read(priorChild!, "active") is true) restoredActive = owner;
                    break;
                case "note":
                    if (hadWork) legacyContext = entry["text"]?.ToString();
                    else steps.Items.Add(ProcessText(entry["text"]?.ToString() ?? ""));
                    break;
                case "tool":
                    entry["context"] ??= legacyContext;
                    legacyContext = null;
                    if (entry["state"]?.ToString() == "进行中") entry["state"] = "已中断";
                    AddTool(entry);
                    break;
            }
        }
        state = LiveStateValues.Read(previous, "state") as string ?? "已中断";
        if (state == Thinking) state = "已中断";
        DecisionId = LiveStateValues.Read(previous, "decision_id") as string;
        if (state is "待你确认" or "等待用户" or "等待答复" or "等待建筑师决定")
            state = DecisionId == null ? "已完成" : "等待用户";
        crew.Settle(state);
        elapsed = LiveStateValues.Read(previous, "elapsed") as long? ?? 0;
        failedStep = LiveStateValues.Read(previous, "failedStep") as string;
        SetFinished();
        section.Expanded = LiveStateValues.Read(previous, "expanded") is true || LiveStateValues.Read(previous, "section")?.GetType().GetProperty("Expanded")?
            .GetValue(LiveStateValues.Read(previous, "section")) is true;
        return restoredActive;
    }
}
