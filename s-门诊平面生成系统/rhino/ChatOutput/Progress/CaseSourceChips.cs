using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media.Imaging;

namespace OutpatientRhino;

internal sealed class CaseSourceChips : StackPanel
{
    private static readonly ControlTemplate ChipTemplate = (ControlTemplate)XamlReader.Parse("""
        <ControlTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
                         xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" TargetType="Button">
          <Border x:Name="Chip" CornerRadius="6" BorderThickness="1" BorderBrush="#DCDCDC"
                  Background="{TemplateBinding Background}" Padding="{TemplateBinding Padding}">
            <ContentPresenter VerticalAlignment="Center"/>
          </Border>
          <ControlTemplate.Triggers>
            <Trigger Property="IsMouseOver" Value="True">
              <Setter TargetName="Chip" Property="BorderBrush" Value="#929292"/>
            </Trigger>
            <Trigger Property="IsKeyboardFocused" Value="True">
              <Setter TargetName="Chip" Property="BorderBrush" Value="{DynamicResource {x:Static SystemColors.ControlTextBrushKey}}"/>
            </Trigger>
          </ControlTemplate.Triggers>
        </ControlTemplate>
        """);

    private readonly TextBlock phase = new() { FontSize = 12, TextWrapping = TextWrapping.Wrap,
        Foreground = SystemColors.GrayTextBrush, Visibility = Visibility.Collapsed };
    private readonly StackPanel chips = new() { Orientation = Orientation.Horizontal };
    private readonly HorizontalCaseStrip strip = new() { Visibility = Visibility.Collapsed };
    private readonly List<Source> sources = [];

    private sealed record Source(Uri Link, string Title);

    internal bool HasSources => sources.Count > 0;

    internal CaseSourceChips()
    {
        Visibility = Visibility.Collapsed;
        AutomationProperties.SetName(strip, "参考案例来源");
        strip.Content = chips;
        Children.Add(phase);
        Children.Add(strip);
    }

    internal void SetPhase(string? text)
    {
        phase.Text = text ?? "";
        Refresh();
    }

    internal void SetSources(JsonArray? results)
    {
        var next = new List<Source>();
        foreach (var item in (results ?? []).OfType<JsonObject>())
        {
            if (SourceLink(item["url"]?.ToString()) is not { } url || next.Any(source => source.Link == url)) continue;
            var title = item["name"]?.ToString();
            next.Add(new Source(url, string.IsNullOrWhiteSpace(title) ? url.IdnHost : title));
        }
        if (sources.SequenceEqual(next)) return;
        // Keep existing links mounted as new results arrive, so focus stays on the same chip.
        var common = sources.Zip(next).TakeWhile(pair => pair.First == pair.Second).Count();
        if (common < sources.Count) chips.Children.RemoveRange(common, sources.Count - common);
        for (int i = common; i < next.Count; i++) chips.Children.Add(LinkChip(next[i]));
        sources.Clear();
        sources.AddRange(next);
        Refresh();
    }

    internal static Uri? SourceLink(string? target) => Uri.TryCreate(target, UriKind.Absolute, out var url) &&
        url.Scheme == Uri.UriSchemeHttps && url.HostNameType == UriHostNameType.Dns && url.UserInfo.Length == 0 &&
        url.IsDefaultPort ? url : null;

    private void Refresh()
    {
        var hasSources = sources.Count > 0;
        phase.Visibility = !hasSources && phase.Text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        strip.Visibility = hasSources ? Visibility.Visible : Visibility.Collapsed;
        Visibility = phase.Visibility == Visibility.Visible || hasSources ? Visibility.Visible : Visibility.Collapsed;
    }

    private static Button Chip() => new()
    {
        Template = ChipTemplate, Cursor = Cursors.Hand, FontSize = 12, MaxWidth = 220, MinHeight = 27,
        Padding = new Thickness(7, 3, 8, 3), Margin = new Thickness(0, 0, 5, 4),
        Background = SystemColors.WindowBrush, Foreground = SystemColors.WindowTextBrush
    };

    private static Button LinkChip(Source source)
    {
        var button = Chip();
        var host = source.Link.IdnHost;
        var label = new TextBlock { Text = source.Title, TextTrimming = TextTrimming.CharacterEllipsis };
        button.Content = new DockPanel { Children = { SiteIcon(source.Link), label } };
        button.ToolTip = $"{source.Title}\n{source.Link.AbsoluteUri}";
        AutomationProperties.SetName(button, $"{source.Title} · {host}");
        button.Click += (_, _) => FloorReviewView.OpenSource(source.Title, source.Link.AbsoluteUri);
        return button;
    }

    private static Grid SiteIcon(Uri link)
    {
        var host = link.IdnHost;
        if (host.Length > 4 && host.StartsWith("www.", StringComparison.OrdinalIgnoreCase)) host = host[4..];
        var fallback = new Border { Background = SystemColors.ControlBrush, CornerRadius = new CornerRadius(3),
            Child = new TextBlock { Text = host[..1].ToUpperInvariant(), FontSize = 10,
                Foreground = SystemColors.ControlTextBrush, HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center } };
        var grid = new Grid { Width = 15, Height = 15, Margin = new Thickness(0, 0, 5, 0), Children = { fallback } };
        var image = new Image { Visibility = Visibility.Hidden };
        var icon = new BitmapImage();
        void ShowIcon()
        {
            image.Visibility = Visibility.Visible;
            fallback.Visibility = Visibility.Hidden;
        }
        icon.DownloadCompleted += (_, _) => ShowIcon();
        void ShowFallback()
        {
            image.Visibility = Visibility.Hidden;
            fallback.Visibility = Visibility.Visible;
        }
        icon.DownloadFailed += (_, _) => ShowFallback();
        icon.DecodeFailed += (_, _) => ShowFallback();
        try
        {
            icon.BeginInit();
            icon.UriSource = new Uri(link, "/favicon.ico");
            icon.DecodePixelWidth = 24;
            icon.EndInit();
            image.Source = icon;
            grid.Children.Add(image);
            if (!icon.IsDownloading && icon.PixelWidth > 0) ShowIcon();
        }
        catch (Exception error) when (error is IOException or NotSupportedException or ArgumentException)
        {
            ShowFallback();
        }
        return grid;
    }
}
