using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;

namespace OutpatientRhino;

internal sealed class CoordinatorTurn : Panel
{
    private readonly StackLayout steps = ChatLayout.Column(0);
    private readonly StackLayout outputs = ChatLayout.Column(0);
    private readonly AnalysisDisclosure section;
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private readonly UITimer timer = new() { Interval = .25 };
    private string activity = "正在思考";
    private long lastSecond = -1;
    private readonly List<JsonObject> entries = [];
    // The coordinator allows each action at most once per turn.
    private readonly HashSet<string> dispatched = [];
    private readonly List<RequirementAnalysisCard> children = [];
    private RequirementAnalysisCard? child;
    private AnalysisToolRow? tool;
    private readonly StringBuilder preamble = new();
    private Label? liveNote;
    private bool userChoseExpansion;
    private string? failedStep;
    private string state = "正在思考";
    private long elapsed;
    private bool answering;
    internal bool Answering => answering;
    internal RequirementAnalysisCard? Child => child;
    internal string? LastReceipt { get; private set; }

    internal CoordinatorTurn()
    {
        steps.Padding = new Padding(0, 2, 2, 4);
        section = new AnalysisDisclosure(steps, "工作过程", true, summaryOnly: true);
        section.Clicked += (_, _) => userChoseExpansion = true;
        var column = ChatLayout.Column(0);
        column.Items.Add(section);
        column.Items.Add(outputs);
        Content = column;
        Busy(state);
        timer.Elapsed += (_, _) => UpdateClock();
        timer.Start();
    }

    internal void Retire()
    {
        timer.Stop();
        clock.Stop();
    }

    private void UpdateClock()
    {
        var seconds = clock.ElapsedMilliseconds / 1000;
        if (seconds == lastSecond) return;
        lastSecond = seconds;
        var action = child?.CurrentStep ?? tool?.Name;
        var time = FormatDuration(seconds);
        section.SetDetail($"{action ?? activity} {time}",
            whenExpanded: action == null ? null : $"工作过程 · {time}");
    }

    private static string FormatDuration(long seconds) =>
        seconds < 60 ? $"{seconds}s" : $"{seconds / 60}m {seconds % 60}s";

    private void RecordHandoff(JsonElement transfer, string? status = null)
    {
        if (transfer.String("from") is not { } from || transfer.String("to") is not { } to) return;
        var record = new JsonObject { ["kind"] = "handoff", ["from"] = from, ["to"] = to,
            ["id"] = transfer.String("id"), ["state"] = status };
        entries.Add(record);
    }

    private static Label ProcessText(string text) => new() { Text = text, Wrap = WrapMode.Word,
        TextColor = System.Windows.SystemParameters.HighContrast ? SystemColors.ControlText : Color.FromArgb(104, 104, 104) };

    private void Busy(string detail)
    {
        activity = detail;
        lastSecond = -1;
        UpdateClock();
        section.SetRunning(true);
    }

    internal void Append(string text)
    {
        preamble.Append(text);
        if (liveNote == null)
        {
            liveNote = ProcessText("");
            steps.Items.Add(liveNote);
        }
        liveNote.Text = preamble.ToString();
    }

    private string? TakePreamble()
    {
        var text = preamble.ToString().Trim();
        preamble.Clear();
        if (liveNote != null)
        {
            var row = steps.Items.FirstOrDefault(item => item.Control == liveNote);
            if (row != null) steps.Items.Remove(row);
            liveNote = null;
        }
        return text.Length == 0 ? null : text;
    }

    internal void Observe(JsonElement item)
    {
        if (item.String("stage") == "task")
        {
            child?.UpdateStage(item);
            if (item.Value("cases").ValueKind == JsonValueKind.Object) LastReceipt = "已保留案例检索结果";
            if (item.Value("standards").ValueKind == JsonValueKind.Object) LastReceipt = "已保留案例与规范检索记录";
            if (item.Items("verified_findings").Any()) LastReceipt = "已保留核对过原文的解读";
            return;
        }
        switch (item.String("event"))
        {
            case "thinking":
                Busy("正在思考");
                break;
            case "retry":
                preamble.AppendLine(item.String("reason"));
                Busy("正在重试");
                break;
            case "speaking":
                answering = item.String("action") is "final" or "ask" or "pick_boundary" or "pick_site_redline" or "attach_brief" or "confirm_topology" or "generate_plan";
                if (answering && entries.Count == 0)
                {
                    var note = TakePreamble() ?? (item.String("action") == "ask" ? "已回复并提问" : "直接回答");
                    entries.Add(new JsonObject { ["kind"] = "note", ["text"] = note });
                    steps.Items.Add(ProcessText(note));
                }
                Busy(answering ? "正在回答" : "正在分析");
                break;
            case "call":
                if (item.String("action") is not { } action || !dispatched.Add(action)) return;
                section.SetRunning(false);
                if (item.Value("delegated").ValueKind == JsonValueKind.True)
                {
                    RecordHandoff(item.Value("handoff"));
                    var entry = new JsonObject { ["kind"] = "child", ["agent"] = item.Value("handoff").String("to"),
                        ["context"] = TakePreamble() };
                    entries.Add(entry);
                    child = AddChild(entry);
                    child.Start(action);
                    activity = item.String("name") ?? child.CurrentStep ?? "工作中";
                }
                else
                {
                    var call = new JsonObject { ["kind"] = "tool", ["tool"] = item.String("name"),
                        ["state"] = "进行中", ["context"] = TakePreamble(), ["lines"] = new JsonArray() };
                    entries.Add(call);
                    tool = AddTool(call);
                    activity = "正在调用工具";
                }
                lastSecond = -1;
                UpdateClock();
                break;
        }
    }

    private RequirementAnalysisCard AddChild(JsonObject entry)
    {
        var agent = entry["agent"]?.ToString();
        var owner = new RequirementAnalysisCard(separateResult: true,
            executor: agent is null or "requirements" ? "需求分析智能体" : agent, context: entry["context"]?.ToString());
        owner.DetailOpened += () => userChoseExpansion = true;
        children.Add(owner);
        steps.Items.Add(owner);
        outputs.Items.Add(owner.ResultSlot);
        return owner;
    }

    private AnalysisToolRow AddTool(JsonObject call)
    {
        var row = new AnalysisToolRow(call, call["tool"]!.ToString(), "MediPlan", call["context"]?.ToString());
        row.Header.Clicked += (_, _) => { if (row.Header.Expanded) userChoseExpansion = true; };
        steps.Items.Add(row.Header);
        return row;
    }

    internal void EndCall(string status, string? summary, JsonElement result = default, JsonElement handoff = default)
    {
        if (status == "已完成") LastReceipt = summary;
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
                    ["state"] = status, ["context"] = TakePreamble(), ["lines"] = new JsonArray() };
                entries.Add(failure);
                tool = AddTool(failure);
            }
        }
        child?.Finish(result, status, status == "已完成" ? null : summary);
        child = null;
        RecordHandoff(handoff, status == "已完成" ? "已返回" : status);
        if (tool != null)
        {
            if (status != "已完成" && summary != null) tool.Note(summary);
            tool.SetState(status, summary);
            tool = null;
        }
    }

    internal void Finish(string status, bool following = true)
    {
        Retire();
        elapsed = clock.ElapsedMilliseconds;
        state = status;
        SetFinished();
        if (!userChoseExpansion && following) section.Expanded = status is "未完成" or "部分完成";
    }

    private void SetFinished()
    {
        var time = FormatDuration(elapsed / 1000);
        section.SetRunning(false);
        bool failed = state is "未完成" or "部分完成";
        var hasWork = entries.Any(entry => entry["kind"]?.ToString() is "child" or "tool");
        var caption = failed && failedStep != null ? $"{failedStep}失败 · {state}"
            : hasWork && state == "已完成" ? "查看工作过程"
            : $"{(state == "已完成" ? "思考了" : state)} {time}";
        section.SetDetail(caption, failed);
    }

    internal Dictionary<string, object?> Capture(RequirementAnalysisCard? active) => new()
    {
        ["entries"] = entries.Select(entry => entry.DeepClone().AsObject()).ToArray(),
        ["children"] = children.Select(card => card.Capture(card == active)).ToArray(),
        ["state"] = state, ["elapsed"] = elapsed, ["failedStep"] = failedStep, ["expanded"] = section.Expanded
    };

    internal RequirementAnalysisCard? Restore(object previous, object? active)
    {
        Retire();
        RequirementAnalysisCard? restoredActive = null;
        var priorChildren = (LiveStateValues.Read(previous, "children") as System.Collections.IEnumerable)?
            .Cast<object>().ToArray() ?? [];
        var savedEntries = (LiveStateValues.Read(previous, "entries") as IEnumerable<JsonObject> ?? []).ToArray();
        var hadWork = savedEntries.Any(record => record["kind"]?.ToString() is "child" or "tool");
        string? legacyContext = null;
        foreach (var saved in savedEntries)
        {
            var entry = saved.DeepClone().AsObject();
            entries.Add(entry);
            switch (entry["kind"]?.ToString())
            {
                case "child":
                    entry["context"] ??= legacyContext;
                    legacyContext = null;
                    var prior = priorChildren[children.Count];
                    var owner = AddChild(entry);
                    owner.Restore(prior);
                    if (ReferenceEquals(prior, active) || LiveStateValues.Read(prior, "active") is true) restoredActive = owner;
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
        if (state == "正在思考") state = "已中断";
        if (state == "待你确认") state = "已完成";
        elapsed = LiveStateValues.Read(previous, "elapsed") as long? ?? 0;
        failedStep = LiveStateValues.Read(previous, "failedStep") as string;
        SetFinished();
        section.Expanded = LiveStateValues.Read(previous, "expanded") is true || LiveStateValues.Read(previous, "section")?.GetType().GetProperty("Expanded")?
            .GetValue(LiveStateValues.Read(previous, "section")) is true;
        return restoredActive;
    }
}
