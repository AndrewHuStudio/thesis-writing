using Eto.Forms;
using System.Windows;
using ToggleButton = System.Windows.Controls.Primitives.ToggleButton;
using VerticalAlignment = System.Windows.VerticalAlignment;
using System.Windows.Media;
using System.Windows.Media.Animation;
using Wpf = System.Windows.Controls;
using Panel = Eto.Forms.Panel;

namespace OutpatientRhino;

internal sealed class AnalysisDisclosure : Panel
{
    private static readonly Wpf.ControlTemplate Template = ChatChrome.LoadTemplate("AnalysisDisclosure");
    private static readonly Wpf.ControlTemplate SummaryTemplate = ChatChrome.LoadTemplate("RunSummary");
    private static readonly Brush Neutral = new SolidColorBrush(Color.FromRgb(104, 104, 104));
    private static readonly Brush Ink = new SolidColorBrush(Color.FromRgb(40, 40, 40));
    private static readonly Brush Muted = new SolidColorBrush(Color.FromRgb(126, 126, 126));
    private static readonly Brush Error = new SolidColorBrush(Color.FromRgb(37, 37, 37));
    private readonly Wpf.TextBlock detail = new() { Foreground = Muted, FontSize = 12, TextWrapping = TextWrapping.Wrap,
        VerticalAlignment = VerticalAlignment.Center };
    private readonly Wpf.TextBlock title;
    private readonly Wpf.TextBlock? preview;
    private readonly UIElement? activityIcon;
    private TranslateTransform? sweep;
    private bool running;
    private bool failed;
    private string summary = "";
    private string? expandedSummary;
    private readonly ToggleButton toggle = new() { Template = Template, Cursor = System.Windows.Input.Cursors.Hand };
    private string name;
    private readonly bool summaryOnly;
    private readonly bool tool;
    private readonly bool timeline;
    internal const int TimelineIconWidth = 20;
    internal const int TimelineLabelIndent = TimelineIconWidth + 6;

    internal AnalysisDisclosure(Control content, string name, bool open, bool agent = false, bool tool = false,
        bool summaryOnly = false, string? toolId = null, bool timeline = false)
    {
        this.name = name;
        this.summaryOnly = summaryOnly;
        this.tool = tool;
        this.timeline = timeline;
        if (timeline) toggle.Tag = "Timeline";
        var heading = new Wpf.DockPanel();
        if (agent)
        {
            var logo = AgentMark.Create("requirements", timeline ? TimelineIconWidth : 26);
            logo.Margin = new Thickness(0, 0, timeline ? 6 : 8, 0);
            heading.Children.Add(logo);
            activityIcon = logo;
        }
        if (tool)
        {
            var path = new System.Windows.Shapes.Path
            {
                Data = Geometry.Parse(ToolIcons.GeometryFor(toolId ?? name)),
                Stroke = SystemParameters.HighContrast ? SystemColors.ControlTextBrush : Muted,
                StrokeThickness = timeline ? 1.2 : 1.35, StrokeLineJoin = PenLineJoin.Round,
                StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round,
                Stretch = Stretch.Uniform, Width = timeline ? 13 : 15, Height = timeline ? 13 : 14,
                Margin = timeline ? new Thickness(0) : new Thickness(1, 0, 8, 0), VerticalAlignment = VerticalAlignment.Center
            };
            heading.Children.Add(timeline ? TimelineIcon(path) : path);
            activityIcon = path;
        }
        title = new Wpf.TextBlock { Text = name, Foreground = tool || timeline ? Muted : Ink, FontSize = agent && !timeline ? 15 : 13,
            FontWeight = agent && !timeline ? FontWeights.SemiBold : FontWeights.Normal, TextWrapping = TextWrapping.Wrap,
            HorizontalAlignment = System.Windows.HorizontalAlignment.Left,
            Margin = new Thickness(0, 0, 6, 0), VerticalAlignment = VerticalAlignment.Center };
        title.IsVisibleChanged += (_, _) => UpdateSweep();
        if (summaryOnly)
        {
            toggle.Template = SummaryTemplate;
            toggle.Foreground = SystemParameters.HighContrast ? SystemColors.ControlTextBrush : Neutral;
            toggle.HorizontalAlignment = System.Windows.HorizontalAlignment.Left;
            var grid = new System.Windows.Shapes.Path
            {
                Width = 12, Height = 12, Stretch = Stretch.Uniform, Fill = toggle.Foreground,
                Data = Geometry.Parse("M0,0h3v3h-3z M5,0h3v3h-3z M10,0h3v3h-3z M0,5h3v3h-3z M5,5h3v3h-3z M10,5h3v3h-3z M0,10h3v3h-3z M5,10h3v3h-3z M10,10h3v3h-3z")
            };
            heading.Children.Add(TimelineIcon(grid));
            activityIcon = grid;
            title.Margin = new Thickness(0);
            title.FontSize = 14;
            heading.Children.Add(title);
        }
        else if (tool)
        {
            detail.TextWrapping = TextWrapping.NoWrap;
            Wpf.DockPanel.SetDock(detail, Wpf.Dock.Right);
            heading.Children.Add(detail);
            title.MaxWidth = 154;
            title.TextWrapping = TextWrapping.NoWrap;
            title.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis;
            title.ToolTip = name;
            heading.Children.Add(title);
            preview = new Wpf.TextBlock
            {
                Foreground = Muted, FontSize = 12, Margin = new Thickness(0, 0, 8, 0),
                TextTrimming = System.Windows.TextTrimming.CharacterEllipsis, VerticalAlignment = VerticalAlignment.Center
            };
            heading.Children.Add(preview);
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
        column.Items.Add(content);
        Content = column;
        Expanded = content.Visible = open;
        SetDetail("");
    }

    private static Wpf.Border TimelineIcon(UIElement icon) => new()
    {
        Width = TimelineIconWidth, Margin = new Thickness(0, 0, TimelineLabelIndent - TimelineIconWidth, 0), Child = icon
    };

    internal string Summary => summary;
    public bool Expanded { get => toggle.IsChecked == true; set => toggle.IsChecked = value; }
    internal event Action? Opened;
    internal event RoutedEventHandler Clicked { add => toggle.Click += value; remove => toggle.Click -= value; }

    internal void SetDisclosure(bool expandable)
    {
        toggle.IsHitTestVisible = toggle.Focusable = toggle.IsTabStop = expandable;
        toggle.Cursor = expandable ? System.Windows.Input.Cursors.Hand : System.Windows.Input.Cursors.Arrow;
        if (!expandable) Expanded = false;
    }

    internal void SetRunning(bool value)
    {
        running = value;
        UpdateSweep();
    }

    private void UpdateSweep()
    {
        bool animate = running && title.IsVisible && SystemParameters.ClientAreaAnimation && !SystemParameters.HighContrast;
        if (animate && sweep == null)
        {
            sweep = new TranslateTransform();
            var brush = new LinearGradientBrush { StartPoint = new Point(0, .5), EndPoint = new Point(1, .5),
                RelativeTransform = sweep };
            var baseColor = tool || summaryOnly ? Color.FromRgb(101, 101, 101) : Color.FromRgb(54, 54, 54);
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
                : failed ? Error : tool || timeline ? Muted : summaryOnly ? Neutral : Ink;
        }
    }

    internal void SetTitle(string text)
    {
        if (name == text) return;
        name = title.Text = text;
        UpdateDetail();
    }

    internal void SetDetail(string text, bool failed = false, string? whenExpanded = null)
    {
        summary = text;
        expandedSummary = whenExpanded;
        this.failed = failed;
        UpdateDetail();
    }

    internal void SetPreview(string? text)
    {
        if (preview == null) return;
        preview.Text = text == null ? "" : string.Join(" ", text.Split(['\r', '\n'],
            StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries));
        preview.ToolTip = text;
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
        if (preview != null)
        {
            preview.Visibility = Expanded || preview.Text.Length == 0 ? Visibility.Collapsed : Visibility.Visible;
            preview.Foreground = detail.Foreground;
        }
        if (!running) UpdateSweep();
        var accessible = summaryOnly ? title.Text : $"{name}　{detail.Text}";
        if (preview?.Visibility == Visibility.Visible) accessible += $"　{preview.Text}";
        System.Windows.Automation.AutomationProperties.SetName(toggle, accessible);
    }
}
