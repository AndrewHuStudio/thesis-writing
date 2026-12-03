using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;

namespace OutpatientRhino;

internal sealed class AnalysisToolRow
{
    private readonly JsonObject data;
    private readonly StackLayout details = ChatLayout.Column(3);
    private readonly Label? receipt;
    private readonly bool inlineSearch;
    private readonly CaseSourceChips? searchProgress;
    private bool renderedReceipt;
    internal AnalysisDisclosure Header { get; }
    internal CaseSearchResults? CaseResults { get; }
    internal string Name { get; }
    internal string Tool => data["tool"]!.ToString();
    internal string State => data["state"]!.ToString();
    private bool CompactMeasurement => (Tool is "measure" or "测量建筑边界") && !Failed;
    internal string Summary
    {
        get
        {
            var text = data["summary"]?.ToString();
            if (CompactMeasurement || string.IsNullOrEmpty(text)) return State;
            return text.StartsWith(State, StringComparison.Ordinal) || State == "已完成" && text.StartsWith("已核对")
                ? text : $"{State} · {text}";
        }
    }
    internal bool Running => State == "进行中";
    internal bool Failed => State == "运行失败";
    internal string? LastNote => data["lines"]!.AsArray().LastOrDefault()?.ToString();
    private JsonArray? CaseOptions => (data["report"] as JsonObject)?["options"] as JsonArray ??
        (!Running ? data["previews"] as JsonArray : null);

    internal AnalysisToolRow(JsonObject data, string name, string? executor = null, string? context = null,
        bool inlineSearch = false, Action? followCards = null)
    {
        this.data = data;
        this.inlineSearch = inlineSearch;
        Name = name;
        details.Padding = new Padding(executor == null ? 28 : AnalysisDisclosure.TimelineLabelIndent, 2, 6, 4);
        if (Tool == "recommend_cases")
        {
            if (inlineSearch) CaseResults = new CaseSearchResults(data, followCards);
            else
            {
                searchProgress = new CaseSourceChips();
                details.Items.Add(new NativeControlHost(searchProgress));
            }
        }
        if (executor != null)
        {
            if (!string.IsNullOrWhiteSpace(context)) details.Items.Add(ChatTimeline.Text(context, muted: true));
            receipt = ChatTimeline.Text("", muted: true);
            details.Items.Add(receipt);
        }
        if (!CompactMeasurement || executor != null)
            foreach (var line in data["lines"]!.AsArray()) details.Items.Add(ChatTimeline.Text(line!.ToString(), muted: true));
        if (data["sources"] is JsonArray sources)
            foreach (var source in sources.OfType<JsonObject>()) ShowSource(source);
        Header = new AnalysisDisclosure(details, name, false, tool: true, toolId: Tool, timeline: executor != null);
        Header.Opened += ShowReceipt;
        Refresh(animateCaseResults: false);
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
        CaseResults?.SetPhase(phase);
        searchProgress?.SetPhase(phase);
    }

    internal void AttachReport(JsonElement report)
    {
        data["report"] = JsonNode.Parse(report.GetRawText());
        Refresh();
        if (Header.Expanded) ShowReceipt();
    }

    internal void AddCasePreview(JsonElement item)
    {
        if (CaseResults == null || item.String("url") is not { } url ||
            CaseSourceChips.SourceLink(url) == null) return;
        var found = (data["previews"] ??= new JsonArray()).AsArray();
        if (found.Any(saved => saved?["url"]?.ToString() == url)) return;
        found.Add(JsonNode.Parse(item.GetRawText()));
    }

    private void ShowReceipt()
    {
        if (CaseResults != null && CaseOptions is { Count: > 0 }) return;
        if (receipt != null && !inlineSearch) return;
        if (renderedReceipt || data["report"] is not JsonObject report) return;
        details.Items.Add(FloorReviewView.SearchReceipt(Tool, JsonSerializer.SerializeToElement(report)));
        renderedReceipt = true;
    }

    private void Refresh(bool animateCaseResults = true)
    {
        CaseResults?.Update(State, CaseOptions, animateCaseResults);
        if (receipt != null)
        {
            var summary = data["summary"]?.ToString();
            receipt.Visible = !(inlineSearch && data["report"] != null) && !string.IsNullOrWhiteSpace(summary) && summary != State &&
                summary != LastNote && summary != $"{State} · {LastNote}";
            if (receipt.Visible) receipt.Text = summary;
        }
        Header.SetDisclosure(receipt != null || !CompactMeasurement && (data["report"] != null || details.Items.Count > 0));
        var caption = receipt != null ? State : Summary;
        if (inlineSearch && State == "已完成" && data["report"] is JsonObject evidence)
        {
            if (evidence["options"] is JsonArray options)
                caption = options.Count == 0 ? "未找到案例" : $"{options.Count} 个建筑案例";
            else if (evidence["clauses"] is JsonArray clauses)
                caption = clauses.Count == 0 ? "查看规范缺口" : $"{clauses.Count} 条规范依据";
        }
        Header.SetDetail(caption, Failed);
        Header.SetRunning(Running);
        if (!Running) searchProgress?.SetPhase(null);
    }
}
