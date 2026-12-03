using System.Text.Json;
using Eto.Drawing;
using Eto.Forms;
using Wpf = System.Windows.Controls;
using Media = System.Windows.Media;
using WpfSystem = System.Windows;

namespace OutpatientRhino;

internal sealed class TopologyGraphDialog : Dialog
{
    private static readonly Media.Brush CanvasFill = new Media.SolidColorBrush(Media.Color.FromRgb(246, 246, 246));
    private static readonly Media.Brush TextColor = new Media.SolidColorBrush(Media.Color.FromRgb(46, 46, 46));
    private static readonly Media.Brush LinkColor = new Media.SolidColorBrush(Media.Color.FromRgb(126, 126, 126));
    private readonly Wpf.Canvas canvas = new() { Width = 855, Background = CanvasFill };
    private readonly TextArea details = new() { Height = 140, ReadOnly = true, Wrap = true };
    private readonly DropDown department = new() { Width = 190 };
    private readonly DropDown verification = new() { Width = 350 };
    private readonly Dictionary<string, JsonElement> nodes;
    private readonly JsonElement[] departments, edges, checks, candidates;
    private readonly JsonElement advice;
    private string? selected;

    internal TopologyGraphDialog(JsonElement graph)
    {
        Title = "空间拓扑图谱";
        ClientSize = new Size(930, 735);
        Resizable = true;
        nodes = graph.Items("nodes").ToDictionary(n => n.String("id")!);
        departments = graph.Items("departments").ToArray();
        edges = graph.Items("edges").ToArray();
        checks = graph.Items("checks").ToArray();
        candidates = graph.Items("candidates").ToArray();
        advice = graph.Value("advice");
        department.Items.Add(departments.Length == 0 ? "当前设计区" : "整层总览");
        foreach (var group in departments) department.Items.Add(group.String("name") ?? "");
        department.SelectedIndex = 0;
        verification.Items.Add("全部验证结果");
        foreach (var check in checks)
            verification.Items.Add($"{Status(check.String("status"))} · {check.String("label")}");
        verification.SelectedIndex = 0;
        department.SelectedIndexChanged += (_, _) => { selected = null; Render(); };
        verification.SelectedIndexChanged += (_, _) => { selected = null; Render(); };

        var surface = new Wpf.ScrollViewer { Content = canvas, Height = 455,
            HorizontalScrollBarVisibility = Wpf.ScrollBarVisibility.Auto, VerticalScrollBarVisibility = Wpf.ScrollBarVisibility.Auto };
        var layout = new StackLayout { Padding = new Padding(18), Spacing = 10, HorizontalContentAlignment = HorizontalAlignment.Stretch };
        layout.Items.Add(new StackLayout { Orientation = Orientation.Horizontal, Spacing = 12,
            Items = { department, verification } });
        layout.Items.Add(new Label { Text = departments.Length == 0
            ? "实线为通行关系。点击节点查看空间信息、连接依据和 GCN 候选。"
            : "点击部门展开空间。实线为通行关系，虚线为邻近、交接或其他非通行关系。" });
        layout.Items.Add(new StackLayoutItem(new NativeControlHost(surface), HorizontalAlignment.Stretch, expand: true));
        layout.Items.Add(details);
        Content = layout;
        Render();
    }

    private static string Status(string? status) => status switch
    {
        "passed" => "通过", "failed" => "冲突", "deferred" => "待出图核验", _ => "待核对"
    };

    private string Name(string id) => nodes[id].String("name") ?? id;
    private static string[] Pair(JsonElement edge) => edge.Items("pair").Select(x => x.GetString()!).ToArray();
    private static string Relation(string? kind) => kind switch
    {
        "access" => "通行", "near" => "邻近", "adjacent" => "相邻意图", "separate" => "分离意图", "transfer_window" => "交接窗口",
        "staff_door" => "医护门", "service_frontage" => "服务面", _ => kind ?? ""
    };

    private static string Mode(string? mode) => mode switch
    {
        "patient" => "患者", "staff" => "医护", "stretcher" => "推床",
        "clean_supply" => "洁物", "used_supply" => "回收", _ => mode ?? ""
    };

    private void Render()
    {
        canvas.Children.Clear();
        var group = department.SelectedIndex > 0 ? departments[department.SelectedIndex - 1].String("id") : null;
        var check = verification.SelectedIndex > 0 ? checks[verification.SelectedIndex - 1] : default;
        var path = check.Items("path").Select(n => n.GetString()!).ToArray();
        var floorOverview = departments.Length > 0 && group == null && path.Length == 0;
        var positions = new Dictionary<string, WpfSystem.Point>();
        if (floorOverview)
        {
            for (var i = 0; i < departments.Length; i++)
            {
                var index = i;
                var item = departments[i];
                var id = item.String("id")!;
                var count = nodes.Values.Count(n => n.String("department") == id && n.String("kind") == "room");
                var key = "department:" + id;
                positions[key] = new WpfSystem.Point(150 + (i % 2) * 240, 55 + (i / 2) * 72);
                AddNode(positions[key], $"{item.String("name")} · {count} 处", () => department.SelectedIndex = index + 1);
            }
            var traffic = nodes.Keys.Where(id => nodes[id].String("kind") != "room").ToArray();
            for (var i = 0; i < traffic.Length; i++)
            {
                var id = traffic[i];
                positions[id] = new WpfSystem.Point(698, 49 + i * 57);
                AddNode(positions[id], Name(id), () => { selected = id; Render(); }, selected == id, true);
            }
            string Aggregate(string id) => nodes[id].String("kind") == "room" ? "department:" + nodes[id].String("department") : id;
            var overviewEdges = edges.Select(e =>
            {
                var pair = Pair(e).Select(Aggregate).Order(StringComparer.Ordinal).ToArray();
                return (left: pair[0], right: pair[1], walkable: e.Items("modes").Any());
            }).Where(e => e.left != e.right && positions.ContainsKey(e.left) && positions.ContainsKey(e.right)).Distinct();
            foreach (var edge in overviewEdges)
                AddLine(positions[edge.left], positions[edge.right], !edge.walkable, edge.left == selected || edge.right == selected);
            canvas.Height = Math.Max(420, Math.Max(55 + ((departments.Length + 1) / 2) * 72, 49 + traffic.Length * 57));
        }
        else
        {
            var shown = nodes.Keys.Where(id => group == null || nodes[id].String("department") == group || path.Contains(id)).ToHashSet();
            if (group == null && path.Length > 0 && departments.Length > 0) shown = path.ToHashSet();
            if (group != null)
                foreach (var edge in edges.Select(Pair).Where(p => shown.Contains(p[0]) || shown.Contains(p[1])).ToArray())
                    shown.UnionWith(edge);
            var visibleEdges = edges.Where(edge => Pair(edge).All(shown.Contains));
            var circulation = shown.Where(id => nodes[id].String("kind") != "room").ToArray();
            var rooms = shown.Where(id => nodes[id].String("kind") == "room").ToArray();
            for (var i = 0; i < circulation.Length; i++) positions[circulation[i]] = new WpfSystem.Point(427, 48 + i * 57);
            for (var i = 0; i < rooms.Length; i++) positions[rooms[i]] = new WpfSystem.Point(i % 2 == 0 ? 165 : 690, 48 + i / 2 * 57);
            canvas.Height = Math.Max(420, 85 + 57 * Math.Max(circulation.Length, (rooms.Length + 1) / 2));
            foreach (var edge in visibleEdges)
            {
                var pair = Pair(edge);
                var active = selected != null && pair.Contains(selected) ||
                    edge.Items("modes").Any() &&
                    path.Zip(path.Skip(1)).Any(step => pair.Contains(step.First) && pair.Contains(step.Second));
                AddLine(positions[pair[0]], positions[pair[1]], !edge.Items("modes").Any(), active);
            }
            foreach (var (id, point) in positions)
                AddNode(point, Name(id) + ((nodes[id].Number("schedule_count") ?? nodes[id].Number("count")) > 1 ? $" {nodes[id].Number("instance"):0}" : ""),
                    () => { selected = id; Render(); }, selected == id || path.Contains(id), nodes[id].String("kind") != "room");
        }
        details.Text = selected is { } idSelected ? NodeDetails(idSelected) : OverviewDetails(check);
    }

    private string NodeDetails(string id)
    {
        var node = nodes[id];
        var lines = new List<string> { $"{Name(id)} · {id}" };
        if (node.Number("target_net_m2") is { } target) lines.Add($"单处目标净面积 {target:g} m² · 同类 {node.Number("schedule_count") ?? node.Number("count"):0} 处");
        if (node.Number("min_area_m2") is { } minimum) lines.Add($"面积范围 {minimum:g}–{node.Number("max_area_m2"):g} m²");
        if (node.Number("width_m") is { } width) lines.Add($"计划净宽 {width:g} m");
        if (node.String("source") is { } basis) lines.Add(basis);
        foreach (var edge in edges.Where(e => Pair(e).Contains(id)))
        {
            var modes = string.Join("、", edge.Items("modes").Select(mode => Mode(mode.GetString())));
            lines.Add($"{Relation(edge.String("kind"))} · {Name(Pair(edge).First(end => end != id))} · {edge.String("source")}"
                + (modes.Length > 0 ? $" · {modes}可通行" : ""));
        }
        var ranked = candidates.Where(e => Pair(e).Contains(id))
            .OrderByDescending(e => e.Value("nominated").ValueKind == JsonValueKind.True).ThenByDescending(e => e.Number("score")).ToArray();
        if (ranked.Length > 0) lines.Add($"GCN 评分 {ranked.Length} 对，显示前 {Math.Min(5, ranked.Length)} 对");
        foreach (var edge in ranked.Take(5))
        {
            var nomination = edge.Value("nominated").ValueKind == JsonValueKind.True ? $"已提名 · 第 {edge.Number("rank"):0} 位 · " : "";
            lines.Add($"{nomination}{Name(Pair(edge).First(end => end != id))} · 排序分数 {edge.Number("score"):G5} · {edge.String("support")}");
        }
        return string.Join(Environment.NewLine, lines);
    }

    private string OverviewDetails(JsonElement check)
    {
        if (check.ValueKind == JsonValueKind.Object)
        {
            var path = check.Items("path").Select(n => Name(n.GetString()!));
            return string.Join(Environment.NewLine, new[] { $"{Status(check.String("status"))} · {check.String("label")}",
                check.String("basis") ?? "", string.Join(" → ", path) }.Where(s => s.Length > 0));
        }
        var source = advice.String("source") == "apiyi" ? $"AI · {advice.String("model")}" : "已显示现有数据和规则结果";
        return string.Join(Environment.NewLine, new[] { source, advice.String("note"), advice.String("reason"), advice.String("error") }
            .Where(s => !string.IsNullOrWhiteSpace(s)).Concat(checks.Select(c => $"{Status(c.String("status"))} · {c.String("label")}")));
    }

    private void AddNode(WpfSystem.Point point, string label, Action click, bool active = false, bool circulation = false)
    {
        const int width = 174;
        var button = new Wpf.Button { Width = width, Height = 36, ToolTip = label, Foreground = active ? Media.Brushes.White : TextColor,
            Background = active ? TextColor : circulation ? Media.Brushes.Gainsboro : Media.Brushes.White,
            BorderBrush = LinkColor, Cursor = System.Windows.Input.Cursors.Hand,
            Content = new Wpf.TextBlock { Text = label, TextTrimming = WpfSystem.TextTrimming.CharacterEllipsis, MaxWidth = width - 16 } };
        button.Click += (_, _) => click();
        Wpf.Canvas.SetLeft(button, point.X - width / 2);
        Wpf.Canvas.SetTop(button, point.Y - 18);
        Wpf.Panel.SetZIndex(button, 2);
        canvas.Children.Add(button);
    }

    private void AddLine(WpfSystem.Point start, WpfSystem.Point end, bool dashed, bool active)
    {
        var line = new System.Windows.Shapes.Line { X1 = start.X, Y1 = start.Y, X2 = end.X, Y2 = end.Y,
            Stroke = active ? TextColor : LinkColor, Opacity = active ? 1 : .65, StrokeThickness = active ? 3 : 1.4 };
        if (dashed) line.StrokeDashArray = new Media.DoubleCollection { 4, 3 };
        canvas.Children.Add(line);
    }
}
