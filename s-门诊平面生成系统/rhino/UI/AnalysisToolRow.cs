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
    private bool renderedReceipt;
    internal AnalysisDisclosure Header { get; }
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

    internal AnalysisToolRow(JsonObject data, string name, string? executor = null, string? context = null)
    {
        this.data = data;
        Name = name;
        details.Padding = new Padding(executor == null ? 28 : 7, 1, 6, 5);
        if (executor != null)
        {
            details.Items.Add(ChatTimeline.Text($"执行者 · {executor}", muted: true));
            if (!string.IsNullOrWhiteSpace(context)) details.Items.Add(ChatTimeline.Text(context, muted: true));
            receipt = ChatTimeline.Text("", muted: true);
            details.Items.Add(receipt);
        }
        if (!CompactMeasurement || executor != null)
            foreach (var line in data["lines"]!.AsArray()) details.Items.Add(ChatTimeline.Text(line!.ToString(), muted: true));
        if (data["sources"] is JsonArray sources)
            foreach (var source in sources.OfType<JsonObject>()) ShowSource(source);
        Control body = details;
        if (executor != null)
        {
            var guide = new Panel { Width = 1, BackgroundColor = System.Windows.SystemParameters.HighContrast
                ? SystemColors.ControlText : Color.FromArgb(220, 220, 220) };
            body = new Panel { Padding = new Padding(12, 0, 0, 0),
                Content = ChatLayout.Row(guide, new TableCell(details, true)) };
        }
        Header = new AnalysisDisclosure(body, name, false, tool: true, toolId: Tool, timeline: executor != null);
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
        if (Running) Header.ShowSearchPhase(phase);
    }

    internal void AttachReport(JsonElement report)
    {
        data["report"] = JsonNode.Parse(report.GetRawText());
        Refresh();
        if (Header.Expanded) ShowReceipt();
    }

    private void ShowReceipt()
    {
        if (receipt != null) return; // Delegated searches have their own result widget below the working trace.
        if (renderedReceipt || data["report"] is not JsonObject report) return;
        details.Items.Add(FloorReviewView.SearchReceipt(Tool, JsonSerializer.SerializeToElement(report)));
        renderedReceipt = true;
    }

    private void Refresh()
    {
        if (receipt != null)
        {
            var summary = data["summary"]?.ToString();
            receipt.Visible = !string.IsNullOrWhiteSpace(summary) && summary != State &&
                summary != LastNote && summary != $"{State} · {LastNote}";
            if (receipt.Visible) receipt.Text = summary;
        }
        Header.SetDisclosure(receipt != null || !CompactMeasurement && (data["report"] != null || details.Items.Count > 0));
        Header.SetDetail(receipt != null ? State : Summary, Failed);
        Header.SetRunning(Running);
    }
}
