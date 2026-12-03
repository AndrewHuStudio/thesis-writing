using System.Text.Json;

namespace OutpatientRhino;

internal sealed partial class FloorReviewView
{
    internal static Eto.Forms.Panel BriefReadings(JsonElement analysis, string? issue = null)
    {
        var view = new FloorReviewView(action => action());
        view.ShowReadings(analysis, issue);
        var host = new Eto.Forms.Panel { Content = new Eto.Forms.NativeControlHost(view) };
        view.BindHostHeight(host);
        return host;
    }

    internal void LegacyReadingNote() => body.Children.Add(Text(
        "这份草稿只含本机提取结果。重新添加任务书后可生成智能体解读。", 12, muted: true));

    internal void ShowReadings(JsonElement analysis, string? issue = null, bool showDetails = true, bool expandDetails = false)
    {
        var items = analysis.Items("findings").ToList();
        if (items.Count == 0) return;
        var routes = items.Where(item => item.Value("paths").ValueKind == JsonValueKind.Array).ToList();
        body.Children.Add(Text(issue == null ? "任务书解读" : "已保留的任务书解读", 16, strong: true));
        body.Children.Add(Text($"已核对 {items.Count} 项原文出处 · 空间需求 {items.Count - routes.Count} 项 · 使用流线 {routes.Count} 条",
            12, muted: true));
        if (!string.IsNullOrWhiteSpace(issue))
            body.Children.Add(Text(issue, 12));
        var routePreview = routes.OrderByDescending(r => r.Items("paths").Any()).Take(1);
        foreach (var item in items.Where(i => i.Value("paths").ValueKind != JsonValueKind.Array).Take(1)
                                  .Concat(routePreview))
        {
            EvidenceHeading(body, item.String("title") ?? "需求解读");
            AddPreview(item.String("reading") ?? "", 2);
            var branch = item.Items("paths").FirstOrDefault();
            if (branch.ValueKind == JsonValueKind.Object)
            {
                var steps = branch.Items("steps").Select(s => s.String("activity")).ToArray();
                var preview = string.Join(" → ", steps.Take(4));
                if (steps.Length > 4) preview += " → …";
                AddPreview($"{branch.String("name")}　{preview}", 1);
            }
            else if (item.String("question") is { Length: > 0 } question)
                body.Children.Add(Text("待确认　" + question, 12, muted: true));
        }
        if (!showDetails) return;
        var details = Disclosure($"逐条核对原文与解读（{items.Count}）", expandDetails);
        details.Children.Add(Text($"分析模型　{analysis.String("model")}", 12, muted: true));
        foreach (var item in items)
        {
            EvidenceHeading(details, item.String("title") ?? "需求解读");
            details.Children.Add(Text(item.String("reading") ?? ""));
            details.Children.Add(Text($"「{item.String("quote")}」　{item.String("source")}", 12, muted: true));
            foreach (var branch in item.Items("paths"))
                details.Children.Add(Text($"{branch.String("name")}　{Journey(branch)}", 12));
            if (item.String("question") is { } question)
                details.Children.Add(Text("待确认　" + question, 13, strong: true));
        }

        void AddPreview(string text, int lines)
        {
            var preview = Text(text, lines == 1 ? 12 : 13, muted: lines == 1);
            preview.MaxHeight = lines * preview.LineHeight;
            preview.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis;
            preview.ToolTip = text;
            body.Children.Add(preview);
        }
    }

    private static string Journey(JsonElement branch)
    {
        var labels = new List<string>();
        var prior = new Dictionary<string, string>();
        foreach (var step in branch.Items("steps"))
        {
            var activity = step.String("activity") ?? "";
            var rooms = string.Join("、", step.Items("candidate_space_ids").Select(id => id.GetString()));
            var target = step.String("same_instance_as") is { } id && prior.TryGetValue(id, out var earlier)
                ? $"返回「{earlier}」的同一房间" : rooms;
            labels.Add(target.Length > 0 ? $"{activity}（{target}）" : activity);
            if (step.String("stage_id") is { } stage) prior[stage] = activity;
        }
        return string.Join(" → ", labels);
    }
}
