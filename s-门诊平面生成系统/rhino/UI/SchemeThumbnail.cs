using System.Text.Json;
using System.Windows;
using System.Windows.Media;
using Eto.Forms;
using Brush = System.Windows.Media.Brush;
using Point = System.Windows.Point;

namespace OutpatientRhino;

internal static class SchemeThumbnail
{
    internal static Control Create(JsonElement layout, BoundarySelection boundary)
    {
        var minX = boundary.Ring.Min(p => p[0]);
        var maxY = boundary.Ring.Max(p => p[1]);
        var scale = 90 / Math.Max(boundary.Ring.Max(p => p[0]) - minX, maxY - boundary.Ring.Min(p => p[1]));
        Point Map(double[] p) => new((p[0] - minX) * scale, (maxY - p[1]) * scale);
        var drawing = new DrawingGroup();
        using (var dc = drawing.Open())
        {
            void Draw(IEnumerable<double[]> ring, Brush fill, Brush stroke)
            {
                var points = ring.Select(Map).ToArray();
                if (points.Length < 3) return;
                var shape = new StreamGeometry();
                using (var path = shape.Open())
                {
                    path.BeginFigure(points[0], true, true);
                    path.PolyLineTo(points[1..], true, false);
                }
                dc.DrawGeometry(fill, new Pen(stroke, 0.9), shape);
            }
            Draw(boundary.Ring, Brushes.WhiteSmoke, Brushes.SlateGray);
            Draw(layout.Items("corridor").Select(BoundarySelection.Coordinates), Brushes.Wheat, Brushes.Tan);
            Brush[] colors = [Brushes.PaleTurquoise, Brushes.LightSteelBlue, Brushes.Honeydew, Brushes.Lavender];
            int i = 0;
            foreach (var room in layout.Value("rooms").EnumerateObject().OrderBy(room => room.Name))
                Draw(room.Value.EnumerateArray().Select(BoundarySelection.Coordinates), colors[i++ % colors.Length], Brushes.SlateGray);
            dc.DrawEllipse(Brushes.DarkOrange, null, Map(BoundarySelection.Coordinates(layout.Value("entry"))), 2, 2);
        }
        drawing.Freeze();
        var image = new System.Windows.Controls.Image { Source = new DrawingImage(drawing), Stretch = Stretch.Uniform };
        return new NativeControlHost(image) { Width = 82, Height = 68 };
    }
}
