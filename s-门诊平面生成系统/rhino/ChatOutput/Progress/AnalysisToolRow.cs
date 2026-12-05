using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;

namespace OutpatientRhino;

internal sealed class AnalysisToolRow
{
    private readonly JsonObject data;
    private readonly StackLayout details = ChatLayout.Column(3);
    private readonly Label receipt;
    private readonly bool separateResult;
    private readonly bool inlineSearch;
    private readonly bool hasContext;
    private readonly CaseSourceChips? searchProgress;
    private CasePreviewStrip? casePreviews;
    private bool renderedReceipt;
    internal AnalysisDisclosure Header { get; }
    internal string Name { get; }
    internal string Tool => data["tool"]!.ToString();
    internal string State => data["state"]!.ToString();
    internal string Summary => Preview is { Length: > 0 } text ? $"{DisplayState} · {text}" : DisplayState;
    private string DisplayState => Failed ? "运行失败" : State;
    private string? Preview
    {
        get
        {
            if (Running)
                return (data["phases"] as JsonArray)?.LastOrDefault()?.ToString() ?? RecordedSummary ?? LastNote;
            if (State == "已完成" && data["report"] is JsonObject report)
            {
                var evidence = JsonSerializer.SerializeToElement(report);
                var caption = Tool == "retrieve_standards" ? FloorReviewView.StandardSummary(evidence)
                    : CaseSearchResults.Caption(evidence);
                return data["reused"]?.GetValue<bool>() == true ? $"沿用已有结果 · {caption}" : caption;
            }
            return RecordedSummary;
        }
    }
    internal bool Running => State == "进行中";
    internal bool Failed => State == "运行失败" || State == "已完成" &&
        data["report"]?["status"]?.ToString() is "connection_failed" or "search_failed";
    internal bool HasReport => data["report"] is JsonObject;
    internal bool HasReceipt => RecordedSummary != null || HasReport;
    internal string? LastNote => data["lines"]!.AsArray().LastOrDefault()?.ToString();
    private string? RecordedSummary
    {
        get
        {
            var text = data["summary"]?.ToString()?.Trim();
            if (string.IsNullOrEmpty(text) || text == State) return null;
            var prefix = $"{State} · ";
            return text.StartsWith(prefix, StringComparison.Ordinal) ? text[prefix.Length..] : text;
        }
    }
    internal AnalysisToolRow(JsonObject data, string name, string? executor = null, string? context = null,
        bool inlineSearch = false)
    {
        this.data = data;
        this.inlineSearch = inlineSearch;
        separateResult = executor != null;
        hasContext = !string.IsNullOrWhiteSpace(context);
        Name = name;
        details.Padding = new Padding(executor == null ? 28 : AnalysisDisclosure.TimelineLabelIndent, 2, 6, 4);
        if (Tool == "recommend_cases")
        {
            searchProgress = new CaseSourceChips();
            details.Items.Add(new NativeControlHost(searchProgress));
        }
        if (hasContext) details.Items.Add(ChatTimeline.Text(context!, muted: true));
        foreach (var line in data["lines"]!.AsArray()) details.Items.Add(ChatTimeline.Text(line!.ToString(), muted: true));
        receipt = ChatTimeline.Text("", muted: true);
        details.Items.Add(receipt);
        if (data["sources"] is JsonArray sources)
            foreach (var source in sources.OfType<JsonObject>()) ShowSource(source);
        if (data["case_previews"] is JsonArray previews)
            foreach (var preview in previews) ShowCase(JsonSerializer.SerializeToElement(preview));
        Header = new AnalysisDisclosure(details, name, false, tool: true, toolId: Tool, timeline: executor != null);
        Header.Opened += ShowReceipt;
        Refresh();
    }

    internal void AddSource(JsonObject source)
    {
        var sources = (data["sources"] ??= new JsonArray()).AsArray();
        if (sources.Any(saved => JsonNode.DeepEquals(saved, source))) return;
        sources.Add(source.DeepClone());
        ShowSource(source);
    }

    private void ShowSource(JsonObject source)
    {
        if (source["quote"]?.ToString() is { Length: > 0 } quote)
            details.Items.Add(ChatTimeline.Text($"{source["source"]} · 「{quote}」", muted: true));
    }

    internal void Note(string line)
    {
        var lines = data["lines"]!.AsArray();
        if (lines.LastOrDefault()?.ToString() == line) return;
        lines.Add(line);
        details.Items.Add(ChatTimeline.Text(line, muted: true));
        Refresh();
    }

    internal void SetState(string state, string? summary = null)
    {
        data["state"] = state;
        data["summary"] = summary;
        Refresh();
    }

    internal void SearchPhase(string phase)
    {
        if (!Running) return;
        var phases = (data["phases"] ??= new JsonArray()).AsArray();
        if (phases.LastOrDefault()?.ToString() != phase) phases.Add(phase);
        Refresh();
    }

    internal void MarkReused()
    {
        data["reused"] = true;
        Note(Tool == "retrieve_standards" ? "沿用已有规范核对结果" : "沿用已有案例检索结果");
    }

    internal void AttachReport(JsonElement report)
    {
        data["report"] = JsonNode.Parse(report.GetRawText());
        Refresh();
        if (Header.Expanded) ShowReceipt();
    }

    internal void AddCase(JsonElement item)
    {
        var previews = (data["case_previews"] ??= new JsonArray()).AsArray();
        if (previews.Any(saved => saved?["url"]?.ToString() == item.String("url"))) return;
        previews.Add(JsonNode.Parse(item.GetRawText()));
        ShowCase(item);
    }

    private void ShowCase(JsonElement item)
    {
        if (casePreviews == null)
        {
            casePreviews = new CasePreviewStrip();
            details.Items.Add(new NativeControlHost(casePreviews));
        }
        casePreviews.Add(item);
    }

    private void ShowReceipt()
    {
        if (Tool == "recommend_cases" && data["report"] is JsonObject cases)
        {
            var caseReport = JsonSerializer.SerializeToElement(cases);
            foreach (var page in caseReport.Items("pages").Concat(caseReport.Items("options"))) ShowCase(page);
        }
        if (separateResult && !inlineSearch) return;
        if (renderedReceipt || data["report"] is not JsonObject report) return;
        if (inlineSearch && report["options"] is JsonArray)
        {
            details.Items.Add(ChatTimeline.Text(CaseSearchResults.Caption(JsonSerializer.SerializeToElement(report)), muted: true));
            foreach (var gap in report["gaps"] as JsonArray ?? [])
                details.Items.Add(ChatTimeline.Text(gap!.ToString(), muted: true));
        }
        else details.Items.Add(FloorReviewView.SearchReceipt(Tool, JsonSerializer.SerializeToElement(report)));
        renderedReceipt = true;
    }

    private void Refresh()
    {
        var summary = RecordedSummary;
        receipt.Visible = !(inlineSearch && data["report"] != null) && summary != null &&
            !data["lines"]!.AsArray().Any(line => line?.ToString() == summary);
        if (receipt.Visible) receipt.Text = summary!;
        if (searchProgress != null)
        {
            var phases = data["phases"] as JsonArray;
            searchProgress.SetPhase(Running ? phases?.LastOrDefault()?.ToString() ?? "正在查找参考案例" :
                phases is { Count: > 0 } ? string.Join(" → ", phases.Select(p => p?.ToString())) : null);
        }
        Header.SetDisclosure(data["report"] != null || receipt.Visible || hasContext || LastNote != null ||
            data["sources"] is JsonArray { Count: > 0 } || data["phases"] is JsonArray { Count: > 0 } || casePreviews != null);
        Header.SetDetail(DisplayState, Failed);
        Header.SetPreview(Preview);
        Header.SetRunning(Running);
    }
}
