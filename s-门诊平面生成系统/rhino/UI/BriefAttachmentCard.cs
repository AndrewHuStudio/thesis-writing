using Eto.Forms;
using System.Text.Json;
using System.Windows.Automation;
using Wpf = System.Windows;
using Native = System.Windows.Controls;
using Media = System.Windows.Media;

namespace OutpatientRhino;

internal sealed class BriefAttachmentCard : Panel
{
    internal const int CardHeight = 112;
    internal const int TopSpacing = 3;
    private readonly Native.Border preview = new() { Height = 82, ClipToBounds = true, CornerRadius = new Wpf.CornerRadius(6) };
    private readonly Native.TextBlock iconMark = new()
    {
        FontSize = 8, FontWeight = Wpf.FontWeights.Bold, TextAlignment = Wpf.TextAlignment.Center,
        VerticalAlignment = Wpf.VerticalAlignment.Center
    };
    private readonly Native.Border icon;
    private readonly Native.TextBlock fileName = new()
    {
        FontSize = 12, FontWeight = Wpf.FontWeights.SemiBold, Foreground = ChatChrome.Brush(33, 47, 40),
        TextTrimming = Wpf.TextTrimming.CharacterEllipsis, VerticalAlignment = Wpf.VerticalAlignment.Center
    };
    private readonly Native.Button change;
    private readonly Native.Button remove;
    private Media.Brush accent = Media.Brushes.DimGray;
    private string extension = "";

    internal BriefAttachmentCard(Action choose, Action discard)
    {
        icon = new Native.Border { Width = 24, Height = 16, CornerRadius = new Wpf.CornerRadius(4), Child = iconMark };
        fileName.Margin = new Wpf.Thickness(5, 0, 0, 0);
        var footer = new Native.Grid
        {
            Margin = new Wpf.Thickness(2, 4, 2, 1),
            ColumnDefinitions = { new Native.ColumnDefinition { Width = Wpf.GridLength.Auto }, new Native.ColumnDefinition() },
            Children = { icon, fileName }
        };
        Native.Grid.SetColumn(fileName, 1);
        change = new Native.Button
        {
            Content = new Native.StackPanel { Margin = new Wpf.Thickness(3), Children = { preview, footer } },
            Template = ButtonTemplate, MinWidth = 0, Background = Media.Brushes.Transparent,
            HorizontalContentAlignment = Wpf.HorizontalAlignment.Stretch
        };
        change.Click += (_, _) => choose();
        remove = new Native.Button
        {
            Content = "×", ToolTip = "移除附件", Template = ButtonTemplate, Background = Media.Brushes.White,
            Width = 23, Height = 23, FontSize = 16, Foreground = ChatChrome.Brush(64, 86, 75),
            Margin = new Wpf.Thickness(0, 5, 5, 0),
            HorizontalAlignment = Wpf.HorizontalAlignment.Right, VerticalAlignment = Wpf.VerticalAlignment.Top,
            HorizontalContentAlignment = Wpf.HorizontalAlignment.Center,
            VerticalContentAlignment = Wpf.VerticalAlignment.Center
        };
        AutomationProperties.SetName(remove, "移除附件");
        remove.Click += (_, _) => discard();
        var chip = new Native.Border
        {
            Name = "BriefAttachmentChip", Width = 132, Height = CardHeight, Background = ChatChrome.Brush(247, 250, 248),
            BorderBrush = ChatChrome.Brush(218, 230, 222), BorderThickness = new Wpf.Thickness(1),
            CornerRadius = new Wpf.CornerRadius(10), HorizontalAlignment = Wpf.HorizontalAlignment.Left,
            Child = new Native.Grid { Children = { change, remove } }
        };
        Content = new NativeControlHost(new Native.Grid
        {
            Margin = new Wpf.Thickness(3, TopSpacing, 0, 0), Children = { chip }
        });
        Visible = false;
    }

    internal void ShowFile(string path)
    {
        var name = Path.GetFileName(path);
        extension = Path.GetExtension(path).ToLowerInvariant();
        var (mark, label, ink, tint) = extension switch
        {
            ".docx" => ("W", "Word 文档", ChatChrome.Brush(28, 77, 170), ChatChrome.Brush(230, 240, 255)),
            ".pdf" => ("PDF", "PDF 文档", ChatChrome.Brush(170, 34, 50), ChatChrome.Brush(254, 234, 237)),
            ".pptx" => ("P", "PowerPoint 演示", ChatChrome.Brush(155, 57, 23), ChatChrome.Brush(255, 237, 226)),
            ".xlsx" => ("X", "Excel 表格", ChatChrome.Brush(22, 102, 69), ChatChrome.Brush(229, 245, 235)),
            _ => ("TXT", "纯文本", ChatChrome.Brush(63, 77, 100), ChatChrome.Brush(233, 239, 247))
        };
        accent = iconMark.Foreground = ink;
        icon.Background = preview.Background = tint;
        iconMark.Text = mark;
        fileName.Text = name;
        var size = FormatSize(path);
        change.ToolTip = size.Length == 0 ? $"{name}\n{label}" : $"{name}\n{label} · {size}";
        AutomationProperties.SetName(change, $"更换附件：{name}，{label}");
        PreviewUnavailable();
        Visible = true;
    }

    internal void PreviewUnavailable()
    {
        preview.Child = new Native.TextBlock
        {
            Text = iconMark.Text, FontSize = 24, FontWeight = Wpf.FontWeights.SemiBold, Foreground = accent,
            HorizontalAlignment = Wpf.HorizontalAlignment.Center, VerticalAlignment = Wpf.VerticalAlignment.Center
        };
    }

    internal void ShowPreview(JsonElement result)
    {
        if (result.String("image") is { } encoded)
        {
            using var data = new MemoryStream(Convert.FromBase64String(encoded));
            var bitmap = Media.Imaging.BitmapFrame.Create(data, Media.Imaging.BitmapCreateOptions.None, Media.Imaging.BitmapCacheOption.OnLoad);
            preview.Child = new Native.Border
            {
                Background = new Media.ImageBrush(bitmap)
                {
                    Stretch = Media.Stretch.UniformToFill, AlignmentY = Media.AlignmentY.Top
                }
            };
        }
        else if (result.Items("rows").ToArray() is { Length: > 0 } rows)
            preview.Child = SpreadsheetPreview(result.String("title") ?? "Excel", rows);
        else if (result.Items("lines").Select(line => line.GetString() ?? "").ToArray() is { Length: > 0 } lines)
            preview.Child = TextPreview(lines);
    }

    private Native.Border TextPreview(string[] lines)
    {
        var text = new Native.StackPanel();
        foreach (var (line, index) in lines.Select((line, index) => (line, index)))
        {
            var title = index == 0 && extension != ".txt";
            var row = PreviewLine(line, title ? accent : ChatChrome.Brush(54, 62, 66));
            row.FontSize = title ? 9.5 : 8;
            row.FontWeight = title ? Wpf.FontWeights.SemiBold : Wpf.FontWeights.Normal;
            if (extension == ".txt") row.FontFamily = new Media.FontFamily("Consolas");
            text.Children.Add(row);
        }
        return new Native.Border
        {
            Background = extension == ".txt" ? null : Media.Brushes.White,
            Margin = extension == ".docx" ? new Wpf.Thickness(13, 4, 13, 0) : new Wpf.Thickness(4),
            Padding = new Wpf.Thickness(5), Child = text
        };
    }

    private Native.Border SpreadsheetPreview(string title, JsonElement[] rows)
    {
        var cells = new Native.Primitives.UniformGrid { Columns = 3 };
        for (var index = 0; index < rows.Length; index++)
        {
            foreach (var cell in rows[index].EnumerateArray())
            {
                cells.Children.Add(new Native.Border
                {
                    Background = index == 0 ? icon.Background : Media.Brushes.White,
                    BorderBrush = ChatChrome.Brush(211, 229, 217), BorderThickness = new Wpf.Thickness(0, 0, 1, 1),
                    Padding = new Wpf.Thickness(2),
                    Child = PreviewLine(cell.GetString() ?? "", ChatChrome.Brush(36, 70, 52))
                });
            }
        }
        return new Native.Border
        {
            Background = Media.Brushes.White, Margin = new Wpf.Thickness(4),
            Padding = new Wpf.Thickness(4),
            Child = new Native.StackPanel { Children = { PreviewLine(title, accent), cells } }
        };
    }

    private static Native.TextBlock PreviewLine(string text, Media.Brush foreground) => new()
    {
        Text = text, Foreground = foreground, FontSize = 8, Height = 12,
        TextTrimming = Wpf.TextTrimming.CharacterEllipsis
    };

    private static string FormatSize(string path)
    {
        long bytes;
        try { bytes = new FileInfo(path).Length; }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { return ""; }
        return bytes switch
        {
            < 1024 => $"{bytes} B",
            < 1024L * 1024 => $"{bytes / 1024d:0.#} KB",
            < 1024L * 1024 * 1024 => $"{bytes / (1024d * 1024):0.#} MB",
            _ => $"{bytes / (1024d * 1024 * 1024):0.#} GB"
        };
    }

    private static readonly Native.ControlTemplate ButtonTemplate =
        (Native.ControlTemplate)Wpf.Markup.XamlReader.Parse("""
            <ControlTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
                xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" TargetType="Button">
              <Border x:Name="HitArea" Background="{TemplateBinding Background}" BorderThickness="1" CornerRadius="6">
                <ContentPresenter HorizontalAlignment="{TemplateBinding HorizontalContentAlignment}"
                                  VerticalAlignment="{TemplateBinding VerticalContentAlignment}"/>
              </Border>
              <ControlTemplate.Triggers>
                <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="HitArea" Property="Background" Value="#EAF3EE"/></Trigger>
                <Trigger Property="IsKeyboardFocused" Value="True"><Setter TargetName="HitArea" Property="BorderBrush" Value="#4B8064"/></Trigger>
                <Trigger Property="IsPressed" Value="True"><Setter TargetName="HitArea" Property="Background" Value="#DFEEE5"/></Trigger>
              </ControlTemplate.Triggers>
            </ControlTemplate>
            """);
}
