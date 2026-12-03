using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;
using System.Windows.Threading;

namespace OutpatientRhino;

internal sealed class CaseSearchResults : Panel
{
    private readonly CaseSourceChips sources = new();
    private readonly Panel cards = new();
    private readonly AnalysisDisclosure search;
    private readonly AnalysisDisclosure cases;
    private readonly JsonObject data;
    private readonly DispatcherTimer reveal = new(DispatcherPriority.Background) { Interval = TimeSpan.FromMilliseconds(280) };
    private DispatcherOperation? startReveal;
    private JsonObject[] pendingCards = [];
    private JsonArray? displayed;

    internal CaseSearchResults(JsonObject data, Action? followCards)
    {
        this.data = data;
        var inset = new Padding(AnalysisDisclosure.TimelineLabelIndent, 2, 6, 4);
        var links = new Panel { Content = new NativeControlHost(sources), Padding = inset };
        cards.Padding = inset;
        search = new AnalysisDisclosure(links, "网页搜索", false, tool: true, toolId: "recommend_cases", timeline: true);
        cases = new AnalysisDisclosure(cards, "已搜索建筑案例", false, tool: true, toolId: "case_results", timeline: true) { Visible = false };
        search.Clicked += (_, _) => data["webExpanded"] = search.Expanded;
        cases.Clicked += (_, _) => data["casesExpanded"] = cases.Expanded;
        reveal.Tick += (_, _) =>
        {
            RevealCards();
            followCards?.Invoke();
        };
        var rows = ChatLayout.Column(2);
        rows.Items.Add(search);
        rows.Items.Add(cases);
        Content = rows;
    }

    internal void SetPhase(string phase) => sources.SetPhase(phase);

    internal void Update(string state, JsonArray? options, bool animate)
    {
        var running = state == "进行中";
        if (!running || options != null) sources.SetPhase(null);
        if (!JsonNode.DeepEquals(displayed, options))
        {
            CancelReveal();
            var items = (options ?? []).OfType<JsonObject>().ToArray();
            var links = items.Where(item => item["source"]?.ToString() != "reviewed_catalog")
                .Select(item => item.DeepClone()).ToArray();
            sources.SetSources(new JsonArray(links));
            search.Expanded = sources.HasSources && data["webExpanded"]?.GetValue<bool>() != false;
            displayed = options?.DeepClone().AsArray();
            pendingCards = items;
            if (animate && search.Expanded && items.Length > 0)
            {
                cases.Visible = false;
                cards.Content = null;
                // Start the pause after WPF has laid out and rendered the source rail.
                startReveal = reveal.Dispatcher.InvokeAsync(reveal.Start, DispatcherPriority.Loaded);
            }
            else RevealCards();
        }
        search.SetDisclosure(running || sources.HasSources);
        search.SetDetail(!running && options is { Count: 0 } && state == "已完成" ? "未找到案例" : state, state == "运行失败");
        search.SetRunning(running);
    }

    private void RevealCards()
    {
        reveal.Stop();
        var items = pendingCards;
        pendingCards = [];
        if (items.Length > 0)
        {
            var strip = new CasePreviewStrip();
            foreach (var item in items) strip.Add(JsonSerializer.SerializeToElement(item));
            cards.Content = new NativeControlHost(strip);
        }
        else cards.Content = null;
        cases.SetDetail($"{items.Length} 个案例");
        cases.Expanded = items.Length > 0 && data["casesExpanded"]?.GetValue<bool>() != false;
        cases.Visible = items.Length > 0;
    }

    private void CancelReveal()
    {
        startReveal?.Abort();
        startReveal = null;
        reveal.Stop();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) CancelReveal();
        base.Dispose(disposing);
    }
}
