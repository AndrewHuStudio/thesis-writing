using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace OutpatientRhino;

internal sealed class CasePreviewStrip : HorizontalCaseStrip
{
    private static readonly Brush CardEdge = new SolidColorBrush(Color.FromRgb(224, 224, 224));
    private static readonly ControlTemplate CardLink = (ControlTemplate)XamlReader.Parse("""
        <ControlTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" TargetType="Button">
          <ContentPresenter/>
        </ControlTemplate>
        """);
    private static readonly HashSet<string> ImageHosts = new(StringComparer.OrdinalIgnoreCase)
    {
        "oss.gooood.cn", "images.adsttc.com", "www.archina.com", "archina.com", "hao.shejidaren.com"
    };
    private readonly StackPanel tiles = new() { Orientation = Orientation.Horizontal };
    private readonly HashSet<string> shown = new(StringComparer.Ordinal);

    internal CasePreviewStrip()
    {
        Content = tiles;
        System.Windows.Automation.AutomationProperties.SetName(this, "已找到的建筑案例");
    }

    internal void Add(JsonElement item)
    {
        var name = item.String("name");
        if (string.IsNullOrWhiteSpace(name) || !shown.Add(item.String("url") ?? name)) return;
        var tile = new StackPanel();
        var cover = new Grid { Height = 104, ClipToBounds = true };
        cover.Children.Add(new Border { Background = new SolidColorBrush(Color.FromRgb(244, 244, 244)),
            Child = new TextBlock { Text = "图片暂缺", Foreground = SystemColors.GrayTextBrush,
                FontSize = 11, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center } });
        if (ImageUrl(item) is { } url)
        {
            var photo = new Image { Stretch = Stretch.UniformToFill };
            var bitmap = new BitmapImage();
            bitmap.DownloadFailed += (_, _) => photo.Visibility = Visibility.Collapsed;
            bitmap.DecodeFailed += (_, _) => photo.Visibility = Visibility.Collapsed;
            try
            {
                bitmap.BeginInit();
                bitmap.DecodePixelWidth = 304;
                bitmap.UriSource = url;
                bitmap.EndInit();
                photo.Source = bitmap;
                cover.Children.Add(photo);
            }
            catch (Exception error) when (error is IOException or NotSupportedException or ArgumentException)
            {
                // Keep the case name and placeholder when the preview is inaccessible.
            }
        }
        tile.Children.Add(cover);
        tile.Children.Add(new TextBlock { Text = name, FontSize = 13, FontWeight = FontWeights.SemiBold,
            Foreground = SystemColors.WindowTextBrush, Margin = new Thickness(9, 6, 9, 5), LineHeight = 17,
            LineStackingStrategy = LineStackingStrategy.BlockLineHeight, Height = 36,
            TextWrapping = TextWrapping.Wrap, TextTrimming = TextTrimming.CharacterEllipsis });
        var card = new Border { Child = tile, Width = 152, CornerRadius = new CornerRadius(8),
            Background = SystemColors.WindowBrush, BorderThickness = new Thickness(1),
            BorderBrush = SystemParameters.HighContrast ? SystemColors.WindowTextBrush : CardEdge };
        card.SizeChanged += (_, _) => card.Clip = new RectangleGeometry(new Rect(card.RenderSize), 8, 8);
        var margin = new Thickness(0, 2, 9, 3);
        if (CaseSourceChips.SourceLink(item.String("url")) is { } link)
        {
            var button = new Button { Template = CardLink, Content = card, Cursor = Cursors.Hand, Margin = margin,
                ToolTip = name };
            System.Windows.Automation.AutomationProperties.SetName(button, name);
            button.Click += (_, _) => FloorReviewView.OpenSource(name, link.AbsoluteUri);
            tiles.Children.Add(button);
        }
        else
        {
            card.Margin = margin;
            card.ToolTip = name;
            tiles.Children.Add(card);
        }
    }

    internal static Uri? ImageUrl(JsonElement item) =>
        Uri.TryCreate(item.String("image_url"), UriKind.Absolute, out var uri) && uri.Scheme == Uri.UriSchemeHttps &&
        uri.IsDefaultPort && uri.UserInfo.Length == 0 && ImageHosts.Contains(uri.IdnHost) ? uri : null;
}
