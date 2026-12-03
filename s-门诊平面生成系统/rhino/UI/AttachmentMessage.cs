using Eto.Forms;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace OutpatientRhino;

internal static class AttachmentMessage
{
    private static readonly Dictionary<string, BitmapImage> Icons = new();

    internal static Eto.Forms.Control Create(string file, string caption)
    {
        var kind = Path.GetExtension(file).ToLowerInvariant() switch
        {
            ".doc" or ".docx" => "word",
            ".ppt" or ".pptx" => "powerpoint",
            ".pdf" => "pdf",
            ".xls" or ".xlsx" => "excel",
            ".txt" => "text",
            ".png" or ".jpg" or ".jpeg" or ".gif" or ".webp" or ".bmp" => "image",
            _ => "file"
        };
        if (!Icons.TryGetValue(kind, out var bitmap))
        {
            using var stream = typeof(AttachmentMessage).Assembly.GetManifestResourceStream($"OutpatientRhino.Attachment.{kind}.png")!;
            bitmap = new BitmapImage();
            bitmap.BeginInit();
            bitmap.CacheOption = BitmapCacheOption.OnLoad;
            bitmap.StreamSource = stream;
            bitmap.EndInit();
            bitmap.Freeze();
            Icons.Add(kind, bitmap);
        }

        var title = kind == "file" ? file : Path.GetFileNameWithoutExtension(file);
        var line = new TextBlock { TextWrapping = TextWrapping.Wrap, Foreground = ChatChrome.Brush(30, 30, 30) };
        line.Inlines.Add(new InlineUIContainer(new Image { Width = 21, Height = 21,
            Source = new FormatConvertedBitmap(bitmap, PixelFormats.Gray8, null, 0),
            OpacityMask = new ImageBrush(bitmap) { Stretch = Stretch.Uniform },
            Margin = new Thickness(0, 0, 4, 0), ToolTip = file }) { BaselineAlignment = BaselineAlignment.Center });
        line.Inlines.Add(new Run(string.IsNullOrWhiteSpace(title) ? file : title) { ToolTip = file });
        if (caption.Length > 0) line.Inlines.Add(new Run("  " + caption));
        AutomationProperties.SetName(line, (file + " " + caption).TrimEnd());
        return new NativeControlHost(line);
    }
}
