using System.Text.Json;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;

namespace OutpatientRhino;

// Native controls keep focus, keyboard activation and text scaling inside the Rhino panel.
internal sealed partial class FloorReviewView : Border
{
    private static readonly ControlTemplate DisclosureToggle = ChatChrome.LoadTemplate("AnalysisDisclosure");
    private readonly StackPanel body = new();
    private readonly Func<Func<Task>, Task> invoke;
    private Brush Paint(string key) => (Brush)Resources[key];

    internal FloorReviewView(Func<Func<Task>, Task> invoke)
    {
        this.invoke = invoke;
        using var resource = typeof(FloorReviewView).Assembly.GetManifestResourceStream("OutpatientRhino.FloorReview.xaml")!;
        Resources = (ResourceDictionary)System.Windows.Markup.XamlReader.Load(resource);
        Resources["DisclosureToggle"] = DisclosureToggle;
        Background = Brushes.White;
        BorderBrush = Paint("Line");
        BorderThickness = new Thickness(1);
        Padding = new Thickness(16, 14, 16, 10);
        CornerRadius = new CornerRadius(10);
        // A vertical StackPanel gives its child unbounded height even while Eto sizes the host
        // using the previous layout. This lets collapsed and expanded content report its natural size.
        var measure = new StackPanel();
        measure.Children.Add(body);
        Child = measure;
        TextOptions.SetTextFormattingMode(this, TextFormattingMode.Display);
    }

    internal void ShowMetrics(JsonElement draft)
    {
        body.Children.Add(Text("首层空间配置", 20, true));
        var project = draft.Value("project");
        var context = string.Join(" · ", new[] { project.String("hospital_type"), project.String("scale") }
            .Where(s => !string.IsNullOrWhiteSpace(s)));
        body.Children.Add(Text(context.Length > 0 ? context : draft.Value("source").String("name") ?? "任务书", 12, muted: true));
        var departments = draft.Items("departments").Select(row => row.String("name")).Where(name => !string.IsNullOrWhiteSpace(name));
        var conversational = draft.Value("composed_from_conversation").ValueKind == JsonValueKind.True;
        if (conversational)
            body.Children.Add(Text(string.Join("、", departments)));
        var metrics = new UniformGrid { Columns = 2 };
        var area = draft.Value("area_account");
        string Area(string key) => area.Number(key)?.ToString("#,##0.##") ?? "待核对";
        Metric("部门", draft.Items("departments").Count().ToString());
        Metric("空间条目", draft.Items("spaces").Count().ToString());
        Metric("净面积 m²", Area("scheduled_net_m2"));
        Metric("首层建面 m²", Area("total_m2"));
        body.Children.Add(new Border { Background = Paint("Tint"), CornerRadius = new CornerRadius(6),
            Padding = new Thickness(10, 6, 2, 6), Margin = new Thickness(0, 12, 0, 12), Child = metrics });
        SizeChanged += (_, args) =>
        {
            metrics.Columns = args.NewSize.Width >= 425 ? 4 : 2;
            if (BorderThickness.Left > 0)
                Padding = args.NewSize.Width <= 320 ? new Thickness(10, 10, 10, 8) : new Thickness(16, 14, 16, 10);
        };

        void Metric(string label, string value)
        {
            var item = new StackPanel { Margin = new Thickness(2, 3, 6, 3) };
            item.Children.Add(Text(value, 20, true));
            item.Children.Add(Text(label, 12, muted: true));
            metrics.Children.Add(item);
        }
    }

    internal StackPanel Body => body;

    internal TextBlock Text(string value, double size = 13, bool strong = false, bool muted = false) => new()
    {
        Text = value, FontSize = size, FontFamily = new FontFamily("Microsoft YaHei UI, Segoe UI"),
        FontWeight = strong ? FontWeights.SemiBold : FontWeights.Normal, Foreground = Paint(muted ? "Muted" : "Ink"),
        TextWrapping = TextWrapping.Wrap, LineHeight = Math.Ceiling(size * 1.55), Margin = new Thickness(0, 1, 0, 2)
    };

    internal StackPanel Current(string heading, string instruction)
    {
        body.Children.Add(Text(heading, 16, true));
        body.Children.Add(Text(instruction, muted: true));
        var content = new StackPanel { Margin = new Thickness(0, 5, 0, 8) };
        body.Children.Add(content);
        return content;
    }

    internal StackPanel Disclosure(string name, bool open = false)
    {
        body.Children.Add(new Border { Background = Paint("Line"), Height = 1, Margin = new Thickness(0, 3, 0, 1) });
        var content = new StackPanel { Margin = new Thickness(6, 3, 6, 10) };
        var group = new Expander { Header = Text(name, 13, true), Content = content,
            IsExpanded = open, Template = (ControlTemplate)Resources["Disclosure"], Foreground = Paint("Ink") };
        AutomationProperties.SetName(group, name);
        body.Children.Add(group);
        return content;
    }

    internal void BindHostHeight(Eto.Forms.Panel host, Func<bool>? isCurrent = null)
    {
        var preferred = -1;
        body.SizeChanged += (_, e) =>
        {
            var height = (int)Math.Ceiling(e.NewSize.Height + Padding.Top + Padding.Bottom +
                BorderThickness.Top + BorderThickness.Bottom);
            if (preferred == height || host.IsDisposed || isCurrent?.Invoke() is false) return;
            preferred = height;
            host.Height = height;
        };
    }

    internal void EvidenceHeading(StackPanel group, string heading)
    {
        var label = Text(heading, 13, strong: true);
        label.Margin = new Thickness(0, 7, 0, 3);
        group.Children.Add(label);
    }

    internal Grid EntryTable(StackPanel group)
    {
        var grid = new Grid();
        foreach (var width in new[] { 1.08, 1.16, 1.0 })
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(width, GridUnitType.Star) });
        EntryRow(grid, "进场点", "坐标（m）", "位置来源");
        group.Children.Add(grid);
        return grid;
    }

    internal void EntryRow(Grid grid, string name, string position, string source)
    {
        var index = grid.RowDefinitions.Count;
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        var values = new[] { name, position, source };
        for (var i = 0; i < values.Length; i++)
        {
            var cell = new Border { Padding = new Thickness(4, 3, 4, 3),
                BorderBrush = Paint("Line"), BorderThickness = new Thickness(0, 0, 0, 1),
                Background = index == 0 ? Paint("Tint") : Brushes.White,
                Child = Text(values[i], index == 0 ? 12 : 13, strong: index > 0 && i == 0, muted: index == 0 || i == 2) };
            Grid.SetRow(cell, index);
            Grid.SetColumn(cell, i);
            grid.Children.Add(cell);
        }
    }

    internal static WrapPanel Actions(StackPanel group)
    {
        var row = new WrapPanel();
        group.Children.Add(row);
        return row;
    }

    internal Button Action(WrapPanel row, string name, Func<Task> run, bool primary = false)
    {
        var button = new Button { Content = name, Style = (Style)Resources[primary ? "Primary" : "Action"] };
        AutomationProperties.SetName(button, name);
        button.Click += async (_, _) => await invoke(run);
        row.Children.Add(button);
        return button;
    }
}
