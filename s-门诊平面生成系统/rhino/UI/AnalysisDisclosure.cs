using Eto.Forms;
using System.Windows;
using ToggleButton = System.Windows.Controls.Primitives.ToggleButton;
using VerticalAlignment = System.Windows.VerticalAlignment;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using Wpf = System.Windows.Controls;
using Panel = Eto.Forms.Panel;

namespace OutpatientRhino;

internal sealed class AnalysisDisclosure : Panel
{
    internal static readonly Wpf.ControlTemplate Template = ChatChrome.LoadTemplate("AnalysisDisclosure");
    private static readonly Wpf.ControlTemplate SummaryTemplate = ChatChrome.LoadTemplate("RunSummary");
    private static readonly Brush Neutral = new SolidColorBrush(Color.FromRgb(104, 104, 104));
    private static readonly Brush Ink = new SolidColorBrush(Color.FromRgb(28, 59, 47));
    private static readonly Brush Muted = new SolidColorBrush(Color.FromRgb(126, 126, 126));
    private static readonly Brush Error = new SolidColorBrush(Color.FromRgb(154, 60, 46));
    private readonly Wpf.TextBlock detail = new() { Foreground = Muted, FontSize = 12, TextWrapping = TextWrapping.Wrap,
        VerticalAlignment = VerticalAlignment.Center };
    private readonly Wpf.TextBlock title;
    private readonly UIElement? activityIcon;
    private TranslateTransform? sweep;
    private bool running;
    private bool failed;
    private string summary = "";
    private string? expandedSummary;
    private readonly ToggleButton toggle = new() { Template = Template, Cursor = System.Windows.Input.Cursors.Hand };
    private readonly string name;
    private readonly bool summaryOnly;
    private readonly bool tool;
    private readonly bool timeline;
    private readonly Wpf.StackPanel? searchPhases;
    private readonly NativeControlHost? searchHost;

    internal AnalysisDisclosure(Control content, string name, bool open, bool agent = false, bool tool = false,
        bool summaryOnly = false, string? toolId = null, bool timeline = false)
    {
        this.name = name;
        this.summaryOnly = summaryOnly;
        this.tool = tool;
        this.timeline = timeline;
        toggle.FocusVisualStyle = null; // The arrow marks keyboard focus without wrapping the row.
        var heading = new Wpf.DockPanel();
        if (agent)
        {
            var file = Path.Combine(Path.GetDirectoryName(typeof(AnalysisDisclosure).Assembly.Location)!, "ChatProgress", "avatar-task.png");
            var logo = new Wpf.Image { Source = new BitmapImage(new Uri(file)), Width = 35, Height = 35,
                Margin = new Thickness(0, 0, 10, 0), SnapsToDevicePixels = true };
            RenderOptions.SetBitmapScalingMode(logo, BitmapScalingMode.HighQuality);
            heading.Children.Add(logo);
            activityIcon = logo;
        }
        if (tool)
        {
            var path = new System.Windows.Shapes.Path
            {
                Data = Geometry.Parse(ToolGeometry(toolId ?? name)),
                Stroke = SystemParameters.HighContrast ? SystemColors.ControlTextBrush : Muted,
                StrokeThickness = 1.35, StrokeLineJoin = PenLineJoin.Round,
                StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round,
                Stretch = Stretch.Uniform, Width = timeline ? 16 : 15, Height = timeline ? 16 : 14,
                Margin = new Thickness(1, 0, 8, 0), VerticalAlignment = VerticalAlignment.Center
            };
            heading.Children.Add(timeline ? TimelineIcon(path) : path);
            activityIcon = path;
        }
        title = new Wpf.TextBlock { Text = name, Foreground = tool ? Muted : Ink, FontSize = agent ? 15 : 13,
            FontWeight = agent ? FontWeights.SemiBold : FontWeights.Normal, TextWrapping = TextWrapping.Wrap,
            HorizontalAlignment = System.Windows.HorizontalAlignment.Left,
            Margin = new Thickness(0, 0, 6, 0), VerticalAlignment = VerticalAlignment.Center };
        title.IsVisibleChanged += (_, _) => UpdateSweep();
        if (summaryOnly)
        {
            toggle.Template = SummaryTemplate;
            toggle.Foreground = SystemParameters.HighContrast ? SystemColors.ControlTextBrush : Neutral;
            toggle.HorizontalAlignment = System.Windows.HorizontalAlignment.Left;
            title.Margin = new Thickness(0);
            title.FontSize = 14;
            heading.Children.Add(title);
        }
        else if (agent || timeline)
        {
            Wpf.DockPanel.SetDock(detail, Wpf.Dock.Right);
            heading.Children.Add(detail);
            heading.Children.Add(title);
        }
        else
        {
            detail.TextWrapping = TextWrapping.NoWrap;
            detail.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis;
            title.MaxWidth = 154;
            title.TextWrapping = TextWrapping.NoWrap;
            title.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis;
            title.ToolTip = name;
            heading.Children.Add(title);
            heading.Children.Add(detail);
        }
        toggle.Content = heading;
        toggle.Checked += (_, _) => { content.Visible = true; UpdateDetail(); Opened?.Invoke(); };
        toggle.Unchecked += (_, _) => { content.Visible = false; UpdateDetail(); };
        var column = ChatLayout.Column(summaryOnly || timeline ? 0 : 2);
        var host = new NativeControlHost(toggle);
        column.Items.Add(new StackLayoutItem(host, summaryOnly ? Eto.Forms.HorizontalAlignment.Left
            : Eto.Forms.HorizontalAlignment.Stretch));
        if (toolId == "recommend_cases")
        {
            searchPhases = new Wpf.StackPanel { Orientation = Wpf.Orientation.Horizontal };
            searchHost = new NativeControlHost(new Wpf.ScrollViewer {
                Content = searchPhases, HorizontalScrollBarVisibility = Wpf.ScrollBarVisibility.Auto,
                VerticalScrollBarVisibility = Wpf.ScrollBarVisibility.Disabled }) { Visible = false };
            column.Items.Add(searchHost);
        }
        column.Items.Add(content);
        Content = column;
        Expanded = content.Visible = open;
        SetDetail("");
    }

    internal string Summary => summary;
    public bool Expanded { get => toggle.IsChecked == true; set => toggle.IsChecked = value; }
    internal event Action? Opened;
    internal event RoutedEventHandler Clicked { add => toggle.Click += value; remove => toggle.Click -= value; }

    private static Wpf.Grid TimelineIcon(System.Windows.Shapes.Path icon)
    {
        var slot = new Wpf.Grid { Width = 16, MinHeight = 32, Margin = icon.Margin };
        icon.Margin = new Thickness(0);
        slot.RowDefinitions.Add(new Wpf.RowDefinition());
        slot.RowDefinitions.Add(new Wpf.RowDefinition { Height = new GridLength(19) });
        slot.RowDefinitions.Add(new Wpf.RowDefinition());
        foreach (var row in new[] { 0, 2 })
        {
            var line = new Wpf.Border { Width = 1.25, SnapsToDevicePixels = true,
                Background = SystemParameters.HighContrast ? SystemColors.GrayTextBrush : Brushes.Silver };
            Wpf.Grid.SetRow(line, row);
            slot.Children.Add(line);
        }
        Wpf.Grid.SetRow(icon, 1);
        slot.Children.Add(icon);
        return slot;
    }

    internal void SetDisclosure(bool expandable)
    {
        toggle.Tag = !expandable ? "Flat" : timeline ? "Timeline" : null;
        toggle.IsHitTestVisible = toggle.Focusable = toggle.IsTabStop = expandable;
        toggle.Cursor = expandable ? System.Windows.Input.Cursors.Hand : System.Windows.Input.Cursors.Arrow;
        if (!expandable) Expanded = false;
    }

    internal void SetRunning(bool value)
    {
        running = value;
        if (!value && searchHost != null) searchHost.Visible = false;
        UpdateSweep();
    }

    internal void ShowSearchPhase(string phase)
    {
        if (!running || searchPhases == null || searchHost == null ||
            searchPhases.Children.OfType<Wpf.TextBlock>().Any(t => t.Text == phase)) return;
        if (searchPhases.Children.Count > 0) searchPhases.Children.Add(new Wpf.TextBlock { Text = "  ›  " });
        searchPhases.Children.Add(new Wpf.TextBlock { Text = phase, FontSize = 12,
            Foreground = SystemParameters.HighContrast ? SystemColors.ControlTextBrush : Ink });
        searchHost.Visible = true;
    }

    private void UpdateSweep()
    {
        bool animate = running && title.IsVisible && SystemParameters.ClientAreaAnimation && !SystemParameters.HighContrast;
        if (animate && sweep == null)
        {
            sweep = new TranslateTransform();
            var brush = new LinearGradientBrush { StartPoint = new Point(0, .5), EndPoint = new Point(1, .5),
                RelativeTransform = sweep };
            var baseColor = tool || summaryOnly ? Color.FromRgb(101, 101, 101) : Color.FromRgb(39, 61, 50);
            brush.GradientStops.Add(new(baseColor, .2));
            brush.GradientStops.Add(new(Color.FromRgb(163, 163, 163), .5));
            brush.GradientStops.Add(new(baseColor, .8));
            title.Foreground = brush;
            var cycle = TimeSpan.FromSeconds(.9);
            sweep.BeginAnimation(TranslateTransform.XProperty, new DoubleAnimation(-.8, .8, cycle)
                { RepeatBehavior = RepeatBehavior.Forever });
            activityIcon?.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(1, .48, cycle / 2)
                { AutoReverse = true, RepeatBehavior = RepeatBehavior.Forever });
        }
        else if (!animate)
        {
            sweep?.BeginAnimation(TranslateTransform.XProperty, null);
            sweep = null;
            activityIcon?.BeginAnimation(UIElement.OpacityProperty, null);
            title.Foreground = SystemParameters.HighContrast ? SystemColors.ControlTextBrush
                : failed ? Error : tool ? Muted : summaryOnly ? Neutral : Ink;
        }
    }

    internal void SetDetail(string text, bool failed = false, string? whenExpanded = null)
    {
        summary = text;
        expandedSummary = whenExpanded;
        this.failed = failed;
        UpdateDetail();
    }

    private void UpdateDetail()
    {
        detail.ToolTip = summary;
        detail.Text = Expanded ? expandedSummary ?? summary : summary;
        detail.Foreground = SystemParameters.HighContrast ? SystemColors.ControlTextBrush
            : failed && (!Expanded || expandedSummary == null) ? Error : Muted;
        if (summaryOnly)
        {
            title.Text = detail.Text;
        }
        if (!running) UpdateSweep();
        System.Windows.Automation.AutomationProperties.SetName(toggle, $"{name}　{detail.Text}");
    }

    private static string ToolGeometry(string toolId) => toolId switch
    {
        "measure" or "测量建筑边界" =>
            "M1,11 L11,1 17,7 7,17 Z M4,8 L6,10 M7,5 L10,8 M10,2 L12,4",
        "read_brief" or "读取任务书文字" =>
            "M4,1 H11 L15,5 V17 H4 Z M11,1 V5 H15 M7,8 H12 M7,11 H12 M7,14 H10",
        "recommend_cases" =>
            "M1,9 A8,8 0 1 0 17,9 A8,8 0 1 0 1,9 M1,9 H17 M9,1 C4,5 4,13 9,17 M9,1 C14,5 14,13 9,17",
        "retrieve_standards" =>
            "M3,15 V3 Q3,1 5,1 H15 V17 H5 Q3,17 3,15 Q3,13 5,13 H15 M8,1 V8 L10,6 12,8 V1",
        "draft_program" or "inspect" or "查阅需求资料" =>
            "M2,2 H16 V16 H2 Z M2,7 H16 M7,7 V16 M2,11.5 H16",
        "解析设计边界" =>
            "M7,2 H2 V7 M11,2 H16 V7 M2,11 V16 H7 M16,11 V16 H11 M6,6 H12 V12 H6 Z",
        "interpret_journeys" =>
            "M3,12 A2,2 0 1 0 3,16 A2,2 0 1 0 3,12 M15,2 A2,2 0 1 0 15,6 A2,2 0 1 0 15,2 M5,14 H13 Q17,14 17,11 Q17,8 13,8 H6 Q3,8 3,6 Q3,4 6,4 H13",
        _ => "M1,4 L3,6 6,2 M8,4 H17 M1,10 L3,12 6,8 M8,10 H17 M1,16 L3,18 6,14 M8,16 H17"
    };
}
