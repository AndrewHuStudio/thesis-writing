using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;

namespace OutpatientRhino;

internal sealed class RequirementAnalysisCard : Panel
{
    private static readonly Dictionary<string, string> Names = new()
    {
        ["extract"] = "读取与解读任务书", ["resume"] = "打开需求草稿", ["propose"] = "拟定空间清单",
        ["propose_floor"] = "编制首层需求草稿", ["revise_floor"] = "补全首层需求草稿",
        ["chat"] = "核对空间清单", ["confirm_site"] = "确认红线与进场点", ["edit_site"] = "调整场地",
        ["clear_redline"] = "撤下红线", ["suggest_redline"] = "推算暂定红线", ["revise_space"] = "更正空间配置",
        ["recommend_cases"] = "查找参考案例", ["select_cases"] = "选择参考案例",
        ["retrieve_standards"] = "检索规范条文", ["confirm_standards"] = "核对规范条文",
        ["release"] = "准备首层需求交接", ["design_research"] = "案例与规范调研",
        ["research_scope"] = "核对项目条件", ["interpret_cases"] = "分析案例的空间组织"
    };

    private readonly List<JsonObject> records = [];
    private readonly StackLayout steps = ChatLayout.Column(4);
    private readonly Panel resultSlot = new();
    private readonly StackLayout presentation = ChatLayout.Column(0);
    private readonly StackLayout searchReceipts = ChatLayout.Column(2);
    private readonly List<AnalysisDisclosure> searchWidgets = [];
    private readonly AnalysisDisclosure? section;
    private readonly Stopwatch clock = new();
    private readonly AnalysisDisclosure? toolGroup;
    private readonly string? executor;
    private readonly Action? followCards;
    private readonly List<AnalysisToolRow> batch = [];
    private int callCount;
    private int legacyCount;
    private string? nextAction;

    internal Control ResultSlot => presentation;
    internal bool SeparateResult { get; }
    internal string? CurrentStep => batch.LastOrDefault()?.Name ??
        (records.LastOrDefault()?["action"]?.ToString() is { } action ? NameOf(action) : null);

    private void SetResult(Control? content)
    {
        if (SeparateResult) resultSlot.Padding = new Padding(0, content == null ? 0 : 5, 0, 0);
        resultSlot.Content = content;
    }

    internal RequirementAnalysisCard(bool separateResult = false, string? executor = null, string? context = null,
        string? taskName = null, Action? followCards = null)
    {
        SeparateResult = separateResult;
        this.followCards = followCards;
        presentation.Items.Add(resultSlot);
        if (separateResult)
        {
            this.executor = executor ?? "需求分析智能体";
            steps.Spacing = 2;
            var process = ChatLayout.Column(2);
            process.Padding = new Padding(0, 1, 0, 0);
            if (!string.IsNullOrWhiteSpace(context)) process.Items.Add(ChatTimeline.Text(context));
            process.Items.Add(steps);
            process.Items.Add(searchReceipts);
            var title = string.IsNullOrWhiteSpace(taskName) ? "处理设计需求" : taskName;
            section = new AnalysisDisclosure(process, title, false, agent: this.executor == "需求分析智能体", timeline: true);
            Content = section;
            return;
        }
        var body = ChatLayout.Column(8);
        body.Padding = new Padding(4, 2, 0, 3);
        toolGroup = new AnalysisDisclosure(steps, "工具调用", false) { Visible = false };
        body.Items.Add(toolGroup);
        body.Items.Add(searchReceipts);
        body.Items.Add(presentation);
        section = new AnalysisDisclosure(body, "需求分析记录", false, agent: true);
        Content = section;
    }

    internal void Start(string action)
    {
        records.Add(new JsonObject { ["action"] = action, ["state"] = "已委派", ["lines"] = new JsonArray(),
            ["calls"] = new JsonArray() });
        batch.Clear();
        section?.SetDetail("已委派");
        section?.SetRunning(false);
        clock.Restart();
    }

    internal static string NameOf(string tool) => tool switch
    {
        "read_brief" => "读取任务书", "interpret_brief" => "解读空间需求", "interpret_journeys" => "解读使用流线",
        "draft_program" => "拟定空间清单", _ => Names.GetValueOrDefault(tool, tool)
    };

    private AnalysisToolRow ShowCall(JsonObject call, bool counted = true)
    {
        var row = new AnalysisToolRow(call, NameOf(call["tool"]!.ToString()), executor, inlineSearch: SeparateResult,
            followCards: followCards);
        steps.Items.Add(row.Header);
        if (row.CaseResults is { } cases) searchReceipts.Items.Add(cases);
        if (toolGroup != null) toolGroup.Visible = true;
        if (counted) callCount++;
        return row;
    }

    private void ShowLatest(AnalysisToolRow row)
    {
        if (toolGroup == null) return;
        var count = legacyCount == 0 ? $"{callCount} 次" : $"{callCount} 次 · 另有 {legacyCount} 项旧版操作";
        toolGroup.SetDetail($"{count} · {row.Name} · {row.Summary}", row.Failed, whenExpanded: count);
    }

    internal void AddLine(string text)
    {
        var saved = records[^1]["lines"]!.AsArray();
        if (saved.LastOrDefault()?.ToString() != text) saved.Add(text);
        batch.LastOrDefault()?.Note(text);
    }

    internal void UpdateStage(JsonElement message)
    {
        var status = message.String("status");
        if (records.Count > 0 && records[^1]["state"]?.ToString() is "已委派" or "已接收" && status is "received" or "running")
        {
            var state = status == "received" ? "已接收" : "进行中";
            records[^1]["state"] = state;
            section?.SetDetail(state);
            section?.SetRunning(status == "running");
        }
        var toolId = message.String("tool");
        var activeRow = toolId == null ? batch.LastOrDefault() : batch.LastOrDefault(row => row.Tool == toolId);
        if (activeRow?.Tool == "recommend_cases" && message.Value("case_preview") is { ValueKind: JsonValueKind.Object } preview)
            activeRow.AddCasePreview(preview);
        if (message.String("search_phase") is { } phase && activeRow?.Tool == "recommend_cases")
            activeRow.SearchPhase(phase);
        if (status == "failed" && activeRow?.Tool == message.String("tool") && activeRow != null)
        {
            activeRow.SetState("运行失败", message.String("activity"));
            return;
        }
        if (status == "completed" && activeRow != null && activeRow.Tool == message.String("tool"))
        {
            var key = activeRow.Tool == "recommend_cases" ? "cases" : "standards";
            if (message.Value(key) is { ValueKind: JsonValueKind.Object } report)
                PublishSearch(activeRow, report);
        }
        var tools = message.Items("tools").Where(t => t.ValueKind == JsonValueKind.String).ToArray();
        if (status == "running" && tools.Length > 0 &&
            !(SeparateResult && batch.Any(row => row.Running) &&
              batch.Select(row => row.Tool).SequenceEqual(tools.Select(t => t.GetString()))))
        {
            section?.SetRunning(false);
            // The requirements backend emits a new batch only after the previous serial stage returns.
            foreach (var prior in batch.Where(row => row.Running)) prior.SetState("已完成", prior.LastNote);
            batch.Clear();
            foreach (var tool in tools)
            {
                var call = new JsonObject { ["tool"] = tool.GetString(), ["state"] = "进行中", ["lines"] = new JsonArray() };
                records[^1]["calls"]!.AsArray().Add(call);
                batch.Add(ShowCall(call));
            }
            if (SeparateResult) section?.SetTitle(batch[^1].Name);
        }
        if (message.Value("verified_findings") is { ValueKind: JsonValueKind.Array } findings)
        {
            var record = records[^1];
            record["model"] = message.String("model");
            var retained = (record["verified_findings"] ??= new JsonArray()).AsArray();
            foreach (var finding in findings.EnumerateArray())
            {
                if (JsonNode.Parse(finding.GetRawText()) is not JsonObject source) continue;
                if (!retained.Any(saved => JsonNode.DeepEquals(saved, source))) retained.Add(source);
                if (SeparateResult) batch.LastOrDefault()?.AddSource(source);
            }
        }
        if (message.String("activity") is { } activity)
        {
            AddLine(activity);
            if (batch.LastOrDefault() is { Running: true } active)
                active.SetState("进行中", activity);
        }
        if (status is "completed" or "awaiting_confirmation")
        {
            var waiting = status == "awaiting_confirmation";
            foreach (var row in batch.Where(row => row.Running && (toolId == null || row.Tool == toolId)))
                row.SetState("已完成", waiting ? "已完成 · 待设计者确认" : message.String("activity"));
            if (waiting) section?.SetDetail(nextAction = "待设计者确认");
        }
        if (batch.LastOrDefault() is { } latest) ShowLatest(latest);
    }

    internal void Finish(JsonElement reply, string state = "已完成", string? reason = null)
    {
        clock.Stop();
        section?.SetRunning(false);
        var record = records[^1];
        record["state"] = state;
        if (reason != null) record["reason"] = reason;
        record["ms"] = clock.ElapsedMilliseconds;
        var draft = reply.Value("draft");
        var action = record["action"]!.ToString();
        var fact = reason ?? (action switch
        {
            "resume" => $"已打开「{draft.Value("source").String("name")}」的首层需求草稿。",
            "confirm_site" => $"已确认用地红线和 {draft.Value("site").Items("entries").Count()} 个进场点。",
            "select_cases" => draft.Value("cases").String("status") == "skipped" ? "已跳过参考案例。" :
                $"已采用 {draft.Value("cases").Items("selected").Count()} 项案例做法。",
            "recommend_cases" => SearchSummary(draft.ValueKind == JsonValueKind.Object ? draft.Value("cases") : reply.Value("cases"), false),
            "retrieve_standards" => SearchSummary(draft.ValueKind == JsonValueKind.Object ? draft.Value("standards") : reply.Value("standards"), true),
            "confirm_standards" => $"已确认 {draft.Value("standards").Items("clauses").Count()} 条规范依据。",
            "release" => "首层需求已通过交接校验。",
            _ => null
        });
        var latest = batch.LastOrDefault();
        var summary = fact ?? record["lines"]!.AsArray().LastOrDefault()?.ToString() ?? latest?.Summary;
        if (summary == "进行中") summary = state;
        if (state != "已完成") summary = $"{state} · {reason}";
        if (fact != null)
        {
            if (state == "已完成" && action is ("retrieve_standards" or "recommend_cases"))
                record["lines"]!.AsArray().Add(fact);
            else if (latest?.Running != false) AddLine(fact);
            else record["lines"]!.AsArray().Add(fact);
        }
        if (latest == null)
        {
            // Startup can fail or be cancelled before the backend reports any tool.
            ShowOperation(record);
        }
        else
        {
            foreach (var row in batch)
                if (row.Running || state == "已完成" && row.State == state) row.SetState(state, row == latest ? summary : null);
            var key = latest.Tool switch { "retrieve_standards" => "standards", "recommend_cases" => "cases", _ => null };
            if (key != null)
            {
                var report = draft.ValueKind == JsonValueKind.Object ? draft.Value(key) : reply.Value(key);
                if (report.ValueKind == JsonValueKind.Object && state == "已完成")
                    PublishSearch(latest, report);
            }
            ShowLatest(latest);
        }
        section?.SetDetail(state == "已完成" ? nextAction ?? state : state, state == "运行失败");
        if (SeparateResult) SetTaskSummary(record);
        if (state != "已完成") ShowPartialReadings(record, reason);
    }

    private void PublishSearch(AnalysisToolRow row, JsonElement report)
    {
        row.AttachReport(report);
        if (!SeparateResult) AddSearchWidget(row.Tool, report);
    }

    private void SetTaskSummary(JsonObject record)
    {
        var summaries = new List<string>();
        foreach (var call in (record["calls"] as JsonArray ?? []).OfType<JsonObject>())
        {
            if (call["tool"]?.ToString() == "recommend_cases" && call["report"]?["options"] is JsonArray cases)
                summaries.Add(cases.Count == 0 ? "未找到可核对的案例" : $"检索了 {cases.Count} 个建筑案例");
            if (call["tool"]?.ToString() == "retrieve_standards" && call["report"]?["clauses"] is JsonArray standards)
                summaries.Add(standards.Count == 0 ? "记录了规范检索缺口" : $"检索了 {standards.Count} 条规范依据");
        }
        section?.SetTitle(summaries.Count > 0 ? string.Join(" · ", summaries.Distinct())
            : NameOf(record["action"]?.ToString() ?? "处理设计需求"));
    }

    private void AddSearchWidget(string tool, JsonElement report)
    {
        var standards = tool == "retrieve_standards";
        var count = report.Items(standards ? "clauses" : "options").Count();
        var label = standards ? $"查看 {count} 条规范依据" : $"查看 {count} 个建筑案例";
        if (count == 0) label = standards ? "查看规范检索缺口" : "未找到可核对的案例 · 查看原因";
        var content = new Panel();
        var disclosure = new AnalysisDisclosure(content, label, false);
        disclosure.Opened += () => content.Content ??= FloorReviewView.SearchReceipt(tool, report);
        if (!standards && count > 0)
        {
            var online = report.Items("options").Count(item => item.String("source") == "project_page");
            var catalog = report.Items("options").Count(item => item.String("source") == "reviewed_catalog");
            disclosure.SetDetail(online + catalog == count ? $"网页 {online} · 案例库 {catalog}" : "");
        }
        searchWidgets.Add(disclosure);
        searchReceipts.Items.Add(disclosure);
    }

    private void ShowPartialReadings(JsonObject record, string? reason)
    {
        if (record["verified_findings"] is not JsonArray { Count: > 0 } findings) return;
        var analysis = new JsonObject { ["model"] = record["model"]?.ToString(), ["findings"] = findings.DeepClone() };
        var material = new Panel();
        var details = new AnalysisDisclosure(material, "查看已保留的解读", false);
        details.Opened += () => material.Content ??= FloorReviewView.BriefReadings(JsonSerializer.SerializeToElement(analysis), reason);
        steps.Items.Add(details);
        section?.SetDetail(record["state"]?.ToString() is "已取消" or "已停止" ? "已停止 · 保留部分解读" : "部分完成");
    }

    private static string SearchSummary(JsonElement report, bool standards)
    {
        var count = report.Items(standards ? "clauses" : "options").Count();
        var summary = standards ? $"{count} 条规范依据" : $"{count} 个参考案例";
        var gaps = report.Items("gaps").Count();
        if (gaps > 0) summary += $" · {gaps} 项检索缺口";
        else if (standards && count > 0) summary += " · 待设计者核对";
        return summary;
    }

    internal void SetFloorResult(Panel? card, JsonElement draft = default)
    {
        SetResult(card);
        if (card == null) { nextAction = null; section?.SetDetail("已归档"); return; }
        SetFloorState(draft);
    }

    internal void SetFloorState(JsonElement draft)
    {
        var approvals = draft.Value("approvals");
        nextAction = draft.String("status") == "ready_for_topology" ? "可以交接"
            : approvals.String("site") == null ? "待核对场地"
            : draft.Value("cases").String("status") is not ("selected" or "skipped") ? "待选择案例"
            : approvals.String("standards") == null ? "待核对规范" : "待复核配置";
        section?.SetDetail(nextAction);
    }

    internal void SetProgramResult(Control card)
    {
        SetResult(ChatChrome.Rounded(card, ChatTimeline.CardSurface, new Padding(11, 8), 10));
        section?.SetDetail(nextAction = "待设计者确认");
    }

    private AnalysisToolRow ShowOperation(JsonObject record)
    {
        // Old sessions saved the dispatched operation, with no per-tool events or result snapshots.
        var legacy = record["calls"] == null;
        var state = record["state"]?.ToString() ?? "状态未知";
        var last = (record["lines"] as JsonArray)?.LastOrDefault()?.ToString();
        var call = new JsonObject { ["tool"] = record["action"]?.ToString() ?? "操作记录", ["state"] = state,
            ["summary"] = last == null ? state : $"{state} · {last}", ["lines"] = record["lines"]?.DeepClone() ?? new JsonArray() };
        if (legacy) legacyCount++;
        var row = ShowCall(call, counted: false);
        ShowLatest(row);
        return row;
    }

    internal Dictionary<string, object?> Capture(bool active) => new()
    {
        ["records"] = records.Select(record => record.DeepClone().AsObject()).ToArray(), ["active"] = active,
        ["expanded"] = section?.Expanded, ["summary"] = section?.Summary, ["toolsExpanded"] = toolGroup?.Expanded,
        ["stepsExpanded"] = steps.Items.Select(row => row.Control is AnalysisDisclosure { Expanded: true }).ToArray(),
        ["searchExpanded"] = searchWidgets.Select(widget => widget.Expanded).ToArray()
    };

    internal void Restore(object previous)
    {
        if (LiveStateValues.Read(previous, "records") is IEnumerable<JsonObject> saved)
            foreach (var savedRecord in saved)
            {
                var record = savedRecord.DeepClone().AsObject();
                if (record["state"]?.ToString() == "进行中") record["state"] = "会话已中断";
                records.Add(record);
                if (record["calls"] is not JsonArray { Count: > 0 } calls) { ShowOperation(record); continue; }
                foreach (var call in calls.OfType<JsonObject>())
                {
                    if (call["state"]?.ToString() == "进行中")
                    {
                        call["state"] = "会话已中断";
                        call.Remove("summary");
                    }
                    ShowLatest(ShowCall(call));
                    if (!SeparateResult && call["report"] is JsonObject report && call["tool"]?.ToString() is ("recommend_cases" or "retrieve_standards"))
                        AddSearchWidget(call["tool"]!.ToString(), JsonSerializer.SerializeToElement(report));
                }
            }
        if (previous is Dictionary<string, object?> snapshot)
        {
            if (snapshot.GetValueOrDefault("searchExpanded") is bool[] expandedSearch)
                foreach (var (widget, expand) in searchWidgets.Zip(expandedSearch)) widget.Expanded = expand;
            if (snapshot["stepsExpanded"] is bool[] opened)
                foreach (var (row, expand) in steps.Items.Zip(opened))
                    if (row.Control is AnalysisDisclosure step) step.Expanded = expand;
            if (section != null && snapshot["expanded"] is bool expanded) section.Expanded = expanded;
            if (section != null && snapshot["summary"] is string summary)
                section.SetDetail(summary == "进行中" ? "会话已中断" : summary);
            if (toolGroup != null && snapshot["toolsExpanded"] is bool toolsExpanded) toolGroup.Expanded = toolsExpanded;
        }
        if (LiveStateValues.Read(previous, "steps") is StackLayout priorSteps)
            foreach (var (old, next) in priorSteps.Items.Zip(steps.Items))
                if (next.Control is AnalysisDisclosure step)
                {
                    CopyExpanded(old.Control, step);
                    if (step.Expanded && toolGroup != null) toolGroup.Expanded = true;
                }
        var oldSection = LiveStateValues.Read(previous, "section");
        if (LiveStateValues.Read(oldSection, "detail") is System.Windows.Controls.TextBlock priorStatus)
            section?.SetDetail(priorStatus.Text == "进行中" ? "会话已中断" : priorStatus.Text);
        else if (LiveStateValues.Read(previous, "status") is Label label) section?.SetDetail(label.Text);
        CopyExpanded(oldSection, section);
        CopyExpanded(LiveStateValues.Read(previous, "toolGroup"), toolGroup);
        if (SeparateResult && section is { Summary.Length: 0 } && records.LastOrDefault()?["state"]?.ToString() is { } status)
            section.SetDetail(status, status == "运行失败");
        if (SeparateResult && records.LastOrDefault() is { } operation) SetTaskSummary(operation);
        if (records.LastOrDefault() is { } last && last["state"]?.ToString() != "已完成")
            ShowPartialReadings(last, last["reason"]?.ToString() ?? "这次解读未完成。");
    }

    private static void CopyExpanded(object? prior, AnalysisDisclosure? target)
    {
        if (target != null && prior?.GetType().GetProperty("Expanded")?.GetValue(prior) is bool open) target.Expanded = open;
    }

    internal static string? LegacyAction(object? previous)
    {
        if (LiveStateValues.Read(previous, "briefRead") is true ||
            LiveStateValues.Read(previous, "title") as string == "任务书已读取") return "extract";
        if (LiveStateValues.Read(previous, "events") is not IEnumerable<JsonObject> events) return null;
        return events.SelectMany(e => e["tools"] as JsonArray ?? []).Select(t => t?.ToString())
            .FirstOrDefault(id => id != null && Names.ContainsKey(id));
    }

    internal void RestoreLegacy(object previous, string action)
    {
        var events = LiveStateValues.Read(previous, "events") as IEnumerable<JsonObject> ?? [];
        var title = LiveStateValues.Read(previous, "title") as string;
        var state = title is "已取消" or "运行失败" ? title : "已完成";
        var elapsed = LiveStateValues.Read(previous, "restoredDuration") as TimeSpan? ??
            (LiveStateValues.Read(previous, "elapsed") as Stopwatch)?.Elapsed;
        var open = (LiveStateValues.Read(previous, "details") as Panel)?.Visible ?? false;
        if (events.Any(e => e["status"]?.ToString() == "running" && e["tools"] is JsonArray { Count: > 0 }))
        {
            Start(action);
            foreach (var e in events)
            {
                UpdateStage(JsonSerializer.SerializeToElement(e));
                if (e["reason"]?.ToString() is { } reason) AddLine(reason);
            }
            Finish(default, state, title ?? state);
            records[^1]["ms"] = (long?)elapsed?.TotalMilliseconds;
            batch[^1].Header.Expanded = open;
        }
        else
        {
            var log = new JsonArray();
            foreach (var e in events)
                if ((e["activity"] ?? e["reason"])?.ToString() is { } text) log.Add(text);
            if (log.Count == 0 && title != null) log.Add(title);
            var record = new JsonObject { ["action"] = action, ["state"] = state, ["lines"] = log,
                ["ms"] = (long?)elapsed?.TotalMilliseconds };
            records.Add(record);
            ShowOperation(record).Header.Expanded = open;
        }
        if (open && toolGroup != null) toolGroup.Expanded = true;
        section?.SetDetail(state);
    }
}
