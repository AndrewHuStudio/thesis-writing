using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Xml.Linq;

namespace OutpatientRhino;

internal static class AgentMark
{
    internal const int HeadingHeight = 28;
    private sealed record Mark(DrawingImage Default, DrawingImage Crew, Color Color);

    // Use the same named SVG paths as the WebViews, including the same square viewport.
    private static readonly Dictionary<string, Mark> Images = Load();

    private static Dictionary<string, Mark> Load()
    {
        using var stream = typeof(AgentMark).Assembly.GetManifestResourceStream("OutpatientRhino.AgentMarks.svg")!;
        var svg = XDocument.Load(stream).Root!;
        return svg.Elements(svg.Name.Namespace + "path").ToDictionary(path => (string)path.Attribute("id")!, path =>
        {
            var geometry = Geometry.Parse((string)path.Attribute("d")!);
            var fill = (Color)ColorConverter.ConvertFromString((string)path.Attribute("fill")!);
            var crew = (Color)ColorConverter.ConvertFromString((string?)path.Attribute("data-crew-color") ?? fill.ToString());
            return new Mark(Draw(geometry, fill), Draw(geometry, crew), crew);
        });
    }

    private static DrawingImage Draw(Geometry geometry, Color color)
    {
        var drawing = new DrawingGroup();
        using (var context = drawing.Open())
        {
            context.DrawRectangle(Brushes.Transparent, null, new Rect(0, 0, 32, 32));
            context.DrawGeometry(new SolidColorBrush(color), null, geometry);
        }
        var image = new DrawingImage(drawing);
        image.Freeze();
        return image;
    }

    internal static FrameworkElement Heading(string agent)
    {
        var row = new StackPanel { Orientation = Orientation.Horizontal, Height = HeadingHeight };
        var highContrast = SystemParameters.HighContrast;
        if (Images.TryGetValue(agent, out var mark))
        {
            row.Children.Add(new Border
            {
                Width = 22, Height = 22, CornerRadius = new CornerRadius(5), Margin = new Thickness(0, 0, 7, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Background = highContrast ? SystemColors.WindowBrush :
                    new SolidColorBrush(Color.FromArgb(29, mark.Color.R, mark.Color.G, mark.Color.B)),
                BorderBrush = highContrast ? SystemColors.WindowTextBrush :
                    new SolidColorBrush(Color.FromArgb(52, mark.Color.R, mark.Color.G, mark.Color.B)),
                BorderThickness = new Thickness(1),
                Child = new Image { Source = mark.Crew, Width = 13, Height = 13, SnapsToDevicePixels = true }
            });
        }
        row.Children.Add(new TextBlock
        {
            Text = CrewPulseState.Name(agent), FontFamily = new FontFamily("Segoe UI"),
            FontSize = 14, FontWeight = FontWeights.Bold, VerticalAlignment = VerticalAlignment.Center,
            Foreground = highContrast ? SystemColors.ControlTextBrush : new SolidColorBrush(Color.FromRgb(35, 35, 35))
        });
        return row;
    }

    internal static Image Create(string agent, int size) => new()
    {
        Tag = agent, Source = Images[agent].Default, Width = size, Height = size, Stretch = Stretch.Uniform,
        SnapsToDevicePixels = true, HorizontalAlignment = HorizontalAlignment.Center
    };
}
