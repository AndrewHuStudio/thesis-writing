using System.Text.Json;
using Eto.Drawing;
using Eto.Forms;
using Wpf = System.Windows;
using Media = System.Windows.Media;
using Native = System.Windows.Controls;

namespace OutpatientRhino;

internal sealed class SiteMapCard : Panel
{
    internal JsonElement Snapshot { get; private set; }
    private readonly List<Button> pickButtons = [];
    private readonly Func<bool, Task>? pick;
    private static readonly Media.FontFamily BodyFont = new("Segoe UI, Microsoft YaHei UI");

    internal SiteMapCard(JsonElement snapshot, Func<bool, Task>? pick = null)
    {
        this.pick = pick;
        UpdateSnapshot(snapshot);
    }

    private static bool IsBoundarySummary(JsonElement snapshot) =>
        snapshot.Number("footprint_area_m2") == null && snapshot.String("scheme_id") == null &&
        snapshot.Value("comparison").ValueKind != JsonValueKind.True;

    internal bool CanApplySetback(JsonElement next) =>
        IsBoundarySummary(Snapshot) && IsBoundarySummary(next) &&
        Snapshot.Value("pending_line").ValueKind != JsonValueKind.Array &&
        next.Value("pending_line").ValueKind != JsonValueKind.Array &&
        next.String("title")?.Split(" · ", 2)[0] == "已选择建筑退线" &&
        next.Value("setback").ValueKind == JsonValueKind.Array &&
        Snapshot.Value("redline") is { ValueKind: JsonValueKind.Array } redline &&
        next.Value("redline") is { ValueKind: JsonValueKind.Array } nextRedline &&
        JsonElement.DeepEquals(redline, nextRedline);

    internal void UpdateSnapshot(JsonElement snapshot)
    {
        var prior = Content;
        pickButtons.Clear();
        Snapshot = snapshot.Clone();
        var redline = new SiteMapBoundary(snapshot.Value("redline"), false);
        var setback = new SiteMapBoundary(snapshot.Value("setback"), true);
        var compact = IsBoundarySummary(snapshot);
        var diagram = new SiteMapDiagram(snapshot, redline, setback, compact);
        var preview = new NativeControlHost(diagram) { Height = compact ? 86 : 210 };
        if (compact)
        {
            preview.Width = 96;
            if (ControlObject is Wpf.FrameworkElement frame)
            {
                frame.MaxWidth = 390;
                frame.HorizontalAlignment = Wpf.HorizontalAlignment.Left;
            }
        }
        var column = ChatLayout.Column(6);
        var title = snapshot.String("title") ?? "场地成果";
        var suffix = title.IndexOf(" · ", StringComparison.Ordinal);
        if (suffix > 0 && title.EndsWith(" m²", StringComparison.Ordinal) &&
            title[..suffix] is "已选择用地红线" or "已选择建筑退线") title = title[..suffix];
        var metrics = ChatLayout.Column(5);
        metrics.Items.Add(Metrics(redline));
        metrics.Items.Add(Metrics(setback));
        ((Wpf.FrameworkElement)metrics.ControlObject).VerticalAlignment = Wpf.VerticalAlignment.Center;
        column.Items.Add(Caption(title, ChatChrome.Brush(37, 37, 37)));
        if (compact)
            column.Items.Add(ChatLayout.Row(preview, new TableCell(metrics, true)));
        else
        {
            column.Items.Add(preview);
            column.Items.Add(metrics);
        }
        if (snapshot.Value("fixed_reference").ValueKind == JsonValueKind.Array)
            column.Items.Add(Caption("已有固定轮廓", ChatChrome.Brush(81, 88, 96)));
        if (snapshot.Value("pending_line").ValueKind == JsonValueKind.Array)
            column.Items.Add(Caption(snapshot.String("pending_label") ?? "待确认用地红线", ChatChrome.Brush(127, 72, 18)));
        if (snapshot.Number("footprint_area_m2") is { } area)
        {
            var label = snapshot.Value("comparison").ValueKind == JsonValueKind.True ? "上版建筑轮廓" : "建筑轮廓";
            column.Items.Add(Caption($"{label}　{area:0.##} m²", ChatChrome.Brush(37, 37, 37)));
        }
        Content = ChatChrome.Rounded(column, Colors.White, new Padding(compact ? 8 : 12), 9, outlined: true);
        prior?.Dispose();

        Control Metrics(SiteMapBoundary boundary)
        {
            var color = boundary.IsSetback ? ChatChrome.Brush(28, 88, 156) : ChatChrome.Brush(168, 43, 40);
            var present = boundary.Ring.Length > 0;
            var target = boundary.IsSetback ? "建筑退线" : "用地红线";
            var label = Caption(target, color);
            var value = Caption(present ? $"{boundary.Area:0.##} m²" : "待选择",
                present ? ChatChrome.Brush(37, 37, 37) : ChatChrome.Brush(98, 98, 98));
            Button? select = null;
            if (!present && pick != null)
            {
                select = ChatChrome.Button("选择", false);
                select.Height = 24;
                if (select.ControlObject is Native.Button nativeButton)
                {
                    nativeButton.FontFamily = BodyFont;
                    nativeButton.FontSize = 14;
                    nativeButton.FontWeight = Wpf.FontWeights.Normal;
                }
                select.ToolTip = "选择" + target;
                if (select.ControlObject is Wpf.DependencyObject native)
                    Wpf.Automation.AutomationProperties.SetHelpText(native, select.ToolTip);
                select.Click += async (_, _) => await pick(boundary.IsSetback);
                pickButtons.Add(select);
            }
            return select == null ? ChatLayout.Row(label, new TableCell(value, true))
                : ChatLayout.Row(label, select);
        }
    }

    internal void HidePickActions()
    {
        foreach (var button in pickButtons) button.Visible = false;
    }

    internal void EnablePickActions(bool enabled)
    {
        foreach (var button in pickButtons) button.Enabled = enabled;
    }

    private static Control Caption(string text, Media.Brush color) => new NativeControlHost(new Native.TextBlock
    {
        Text = text, FontFamily = BodyFont, FontSize = 14, FontWeight = Wpf.FontWeights.Normal,
        LineHeight = 14 * 1.72, LineStackingStrategy = Wpf.LineStackingStrategy.BlockLineHeight,
        TextWrapping = Wpf.TextWrapping.Wrap,
        Foreground = Wpf.SystemParameters.HighContrast ? Wpf.SystemColors.ControlTextBrush : color
    });
}
