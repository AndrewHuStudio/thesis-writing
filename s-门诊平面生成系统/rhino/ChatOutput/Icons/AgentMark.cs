using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Xml.Linq;

namespace OutpatientRhino;

internal static class AgentMark
{
    // Use the same named SVG paths as the WebViews, including the same square viewport.
    private static readonly Dictionary<string, DrawingImage> Images = Load();

    private static Dictionary<string, DrawingImage> Load()
    {
        using var stream = typeof(AgentMark).Assembly.GetManifestResourceStream("OutpatientRhino.AgentMarks.svg")!;
        var svg = XDocument.Load(stream).Root!;
        return svg.Elements(svg.Name.Namespace + "path").ToDictionary(path => (string)path.Attribute("id")!, path =>
        {
            var drawing = new DrawingGroup();
            using (var context = drawing.Open())
            {
                context.DrawRectangle(Brushes.Transparent, null, new Rect(0, 0, 32, 32));
                var color = (Color)ColorConverter.ConvertFromString((string)path.Attribute("fill")!);
                context.DrawGeometry(new SolidColorBrush(color), null, Geometry.Parse((string)path.Attribute("d")!));
            }
            var image = new DrawingImage(drawing);
            image.Freeze();
            return image;
        });
    }

    internal static Image Create(string agent, int size) => new()
    {
        Tag = agent, Source = Images[agent], Width = size, Height = size, Stretch = Stretch.Uniform,
        SnapsToDevicePixels = true, HorizontalAlignment = HorizontalAlignment.Center
    };
}
