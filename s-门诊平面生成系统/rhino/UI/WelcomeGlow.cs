using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;

namespace OutpatientRhino;

// Draw into the native panel background so the composer and Rhino keep their normal input.
internal sealed class WelcomeGlow
{
    private readonly Border surface;
    private readonly UIElement[] foreground;
    private readonly DrawingGroup frame = new();
    private readonly DrawingBrush background;
    private readonly DispatcherTimer timer = new(DispatcherPriority.Background) { Interval = TimeSpan.FromMilliseconds(40) };
    private readonly Stopwatch elapsed = new();
    private readonly WelcomeRoomScene scene = new();
    private readonly List<WelcomeRoomSplit> splits = [];
    private int previousCount;
    private Point? pressedAt;
    private static readonly Brush CenterWash = Wash(Color.FromRgb(249, 249, 249), new Point(.43, .52), .41, .33);
    private static readonly Brush EdgeWash = Wash(Color.FromRgb(251, 251, 251), new Point(.65, .49), .34, .30);
    private static readonly Pen[][] Lines = [Palette(159, 159, 159), Palette(124, 124, 124), Palette(142, 142, 142)];
    private bool showing;
    private double time = 1.85, pointerStrength;
    private Point pointer;

    internal WelcomeGlow(Border surface, params UIElement[] foreground)
    {
        this.surface = surface;
        this.foreground = foreground;
        background = new DrawingBrush(frame) { ViewboxUnits = BrushMappingMode.Absolute, Stretch = Stretch.Fill };
        timer.Tick += (_, _) => Paint();
        surface.IsVisibleChanged += (_, _) => Refresh();
        surface.Loaded += (_, _) => { SystemParameters.StaticPropertyChanged += MotionChanged; Refresh(); };
        surface.Unloaded += (_, _) => { SystemParameters.StaticPropertyChanged -= MotionChanged; Stop(); };
        surface.SizeChanged += (_, _) => { if (showing && surface.IsVisible) Paint(); };
        surface.PreviewMouseLeftButtonDown += (_, e) =>
        {
            var p = e.GetPosition(surface);
            pressedAt = IsBackground(p, e.OriginalSource) ? p : null;
        };
        surface.MouseLeave += (_, _) => pressedAt = null;
        surface.PreviewMouseMove += (_, e) =>
        {
            if (pressedAt is Point down && IsDrag(down, e.GetPosition(surface))) pressedAt = null;
        };
        surface.PreviewMouseLeftButtonUp += (_, e) =>
        {
            var down = pressedAt;
            pressedAt = null;
            var p = e.GetPosition(surface);
            if (down.HasValue && !IsDrag(down.Value, p) && IsBackground(p, e.OriginalSource)) Tap(p);
        };
    }

    private void MotionChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(SystemParameters.ClientAreaAnimation)) Refresh();
    }

    private static bool IsDrag(Point a, Point b) => Math.Abs(b.X - a.X) >= SystemParameters.MinimumHorizontalDragDistance ||
        Math.Abs(b.Y - a.Y) >= SystemParameters.MinimumVerticalDragDistance;

    private bool IsBackground(Point p, object source)
    {
        if (!showing || !new Rect(surface.RenderSize).Contains(p) ||
            source is Image or TextBlock or System.Windows.Documents.TextElement) return false;
        foreach (var control in foreground)
            if (control.IsVisible && new Rect(control.RenderSize).Contains(surface.TranslatePoint(p, control))) return false;
        return true;
    }

    private void Tap(Point p)
    {
        var size = surface.RenderSize;
        if (size.Width <= 0 || size.Height <= 0) return;
        splits.RemoveAll(split => (split.Position(size) - p).LengthSquared < 400);
        if (splits.Count == 4) splits.RemoveAt(0);
        var split = new WelcomeRoomSplit(new(p.X / size.Width, p.Y / size.Height), previousCount, Random.Shared);
        previousCount = split.Count;
        splits.Add(split);
        Refresh();
    }

    internal void Show(bool visible)
    {
        showing = visible;
        surface.Background = visible ? background : Brushes.White;
        Refresh();
    }

    private void Stop()
    {
        timer.Stop();
        elapsed.Reset();
        pressedAt = null;
        pointerStrength = 0;
        splits.Clear();
    }

    private void Refresh()
    {
        if (!showing || !surface.IsVisible || !surface.IsLoaded) { Stop(); return; }
        Paint();
        if (!SystemParameters.ClientAreaAnimation) return;
        timer.Interval = TimeSpan.FromMilliseconds(40);
        if (!timer.IsEnabled)
        {
            elapsed.Restart();
            timer.Start();
        }
    }

    private static Brush Wash(Color color, Point center, double rx, double ry)
    {
        var brush = new RadialGradientBrush(color, Color.FromArgb(0, color.R, color.G, color.B))
        { Center = center, GradientOrigin = center, RadiusX = rx, RadiusY = ry };
        brush.Freeze();
        return brush;
    }

    private static Pen[] Palette(byte r, byte g, byte b)
    {
        var levels = new Pen[33];
        for (int i = 0; i < levels.Length; i++)
        {
            var pen = new Pen(new SolidColorBrush(Color.FromArgb((byte)(255 * i / 32), r, g, b)), 1);
            pen.Freeze();
            levels[i] = pen;
        }
        return levels;
    }

    private static Pen Ink(int hue, double alpha) => Lines[hue][(int)Math.Round(32 * Math.Clamp(alpha, 0, 1))];

    private void Paint()
    {
        var size = surface.RenderSize;
        if (size.Width < 1 || size.Height < 1) return;
        var dt = Math.Min(.12, elapsed.Elapsed.TotalSeconds);
        if (elapsed.IsRunning) elapsed.Restart();
        bool animate = SystemParameters.ClientAreaAnimation;
        if (animate) time += dt;
        if (surface.IsMouseOver) pointer = Mouse.GetPosition(surface);
        pointerStrength = animate ? pointerStrength + ((surface.IsMouseOver ? 1 : 0) - pointerStrength) *
            (1 - Math.Exp(-(surface.IsMouseOver ? 17 : 11) * dt)) : 0;
        var bounds = new Rect(size);
        background.Viewbox = bounds;
        scene.Arrange(size, time);
        for (int i = splits.Count - 1; i >= 0; i--)
        {
            var split = splits[i];
            double age = Stopwatch.GetElapsedTime(split.Started).TotalSeconds;
            if (age >= (animate ? WelcomeRoomSplit.Lifetime : .49)) splits.RemoveAt(i);
            else split.AddTo(scene, size, animate ? age : .37);
        }
        if (!animate)
        {
            timer.Stop();
            elapsed.Reset();
            if (splits.Count > 0)
            {
                double remaining = .49 - Stopwatch.GetElapsedTime(splits[0].Started).TotalSeconds;
                timer.Interval = TimeSpan.FromSeconds(Math.Max(.001, remaining));
                timer.Start();
            }
        }
        using var dc = frame.Open();
        dc.DrawRectangle(Brushes.White, null, bounds);
        dc.DrawRectangle(CenterWash, null, bounds);
        dc.DrawRectangle(EdgeWash, null, bounds);
        dc.PushClip(new RectangleGeometry(bounds));
        DrawGlyphs(dc, size);
        foreach (var wall in scene.Walls) DrawWall(dc, wall, size);
        foreach (var detail in scene.Details)
        {
            var light = Light(detail.A, size, detail.Emphasis);
            dc.DrawLine(Ink(light.Hue, detail.Gain * .84 * light.Clear * (.13 + .73 * WelcomeRoomScene.Smooth((light.Wave - .06) / .74))), detail.A, detail.B);
        }
        foreach (var column in scene.Columns)
        {
            var p = column.Position;
            var light = Light(p, size, column.Emphasis);
            var gather = WelcomeRoomScene.Smooth((light.Wave - .08) / .70);
            var span = 1.35 + 2.35 * gather;
            int hue = light.Hue == 0 ? 2 : 1;
            var alpha = .84 * column.Gain * light.Clear * (.33 + .66 * gather);
            var axis = Ink(hue, alpha * .46);
            dc.DrawLine(axis, p - new Vector(span + 1.4, 0), p + new Vector(span + 1.4, 0));
            dc.DrawLine(axis, p - new Vector(0, span + 1.4), p + new Vector(0, span + 1.4));
            dc.DrawRectangle(Ink(hue, alpha).Brush, null, new Rect(p.X - span / 2, p.Y - span / 2, span, span));
        }
        dc.Pop();
    }

    private readonly record struct Field(double Wave, double Clear, double Near)
    {
        internal int Hue => Near > .24 ? 1 : 0;
    }

    private Field Light(Point p, Size size, double emphasis = 0)
    {
        double x = p.X / size.Width, y = p.Y / size.Height;
        var phase = y * 10.8 - x * 5.9 + 1.55 * Math.Sin(x * 5.8 + y * .85 + time * .24)
            + .66 * Math.Sin(y * 6.6 + x * 1.9 - time * .21) - time * .48;
        var crest = .5 + .5 * Math.Cos(phase);
        var distance = Math.Sqrt(Math.Pow((x - .5) / .51, 2) + Math.Pow((y - .49) / .32, 2));
        var clear = .018 + .982 * WelcomeRoomScene.Smooth((distance - .59) / .58);
        var near = pointerStrength > .003 ? pointerStrength * Math.Exp(-(p - pointer).LengthSquared / 6200) : 0;
        clear += (1 - clear) * .33 * near;
        var wave = (.05 + .95 * crest * crest + .07 * Math.Sin(x * 18 - y * 12 + time * .42) +
            .80 * near + scene.MergeLight(p) * (.87 + .13 * crest)) * clear;
        return new(Math.Clamp(wave, emphasis, 1), Math.Max(clear, emphasis), Math.Max(near, emphasis));
    }

    private void DrawGlyphs(DrawingContext dc, Size size)
    {
        // Keep the grid density bounded when a floating panel fills a large monitor.
        var spacing = Math.Max(1, Math.Sqrt(size.Width * size.Height / 650000));
        double stepX = 8.5 * spacing, stepY = 10 * spacing, dx = time * 5.1, dy = -time * 2.4;
        int firstCol = (int)Math.Floor(-dx / stepX), firstRow = (int)Math.Floor(-dy / stepY);
        for (int row = firstRow; row * stepY + dy < size.Height + 3; row++)
        for (int col = firstCol; col * stepX + dx < size.Width + 3; col++)
        {
            var p = new Point(col * stepX + dx, row * stepY + dy);
            var light = Light(p, size);
            var wall = scene.Attract(p, out var closest, out var vertical);
            var energy = Math.Min(1, light.Wave + .22 * wall * light.Clear);
            if (energy < .055) continue;
            uint hash = unchecked((uint)(col * 1597334677) ^ ((uint)row * 3812015801u));
            hash = unchecked((hash ^ (hash >> 16)) * 2246822519u);
            var seed = (hash ^ (hash >> 13)) / (double)uint.MaxValue;
            double alpha = .84 * WelcomeRoomScene.Smooth((energy - .045) / .44) * (.28 + .38 * energy + .21 * light.Near);
            var rank = Math.Clamp(3.55 * energy + .46 * Math.Sin(.85 * time + Math.Tau * seed), 0, 3.999);
            p += (closest - p) * (wall * (.18 + .65 * energy));
            double align = wall * (.27 + .69 * energy), baseInk = alpha * (1 - align);
            int level = (int)rank, first = MarkAt(level, seed), next = MarkAt(level + 1, seed);
            double blend = first == next ? 0 : WelcomeRoomScene.Smooth(rank - level);
            DrawMark(dc, p, first, light.Hue, baseInk * (1 - blend));
            if (blend > 0) DrawMark(dc, p, next, light.Hue, baseInk * blend);
            if (align > 0) DrawMark(dc, p, vertical ? 2 : 1, light.Hue, alpha * align);
        }
    }

    // Dots become dashed axes, corners and grid intersections as the stream gathers.
    private static int MarkAt(int level, double seed)
    {
        int axis = seed < .45 ? 1 : 2, corner = seed < .51 ? 3 : 4;
        return level switch
        {
            2 => seed < .32 ? axis : 0,
            3 => seed < .32 ? corner : axis,
            4 => seed < .32 ? 5 : seed > .81 ? corner : axis,
            _ => 0
        };
    }

    private static void DrawMark(DrawingContext dc, Point p, int mark, int hue, double alpha)
    {
        if (alpha < 1d / 64) return;
        var pen = Ink(hue, alpha);
        switch (mark)
        {
            case 0:
                dc.DrawRectangle(pen.Brush, null, new Rect(p.X - .72, p.Y - .72, 1.44, 1.44));
                break;
            case 1:
            case 2:
                var axis = mark == 1 ? new Vector(1, 0) : new Vector(0, 1);
                dc.DrawLine(pen, p - 2.6 * axis, p - .1 * axis);
                dc.DrawLine(pen, p + 1.4 * axis, p + 2.3 * axis);
                break;
            case 3:
            case 4:
                double arm = mark == 3 ? 2.7 : -2.7;
                dc.DrawLine(pen, p - new Vector(0, arm), p);
                dc.DrawLine(pen, p, p + new Vector(arm, 0));
                break;
            default:
                dc.DrawLine(pen, p - new Vector(2.7, 0), p + new Vector(2.7, 0));
                dc.DrawLine(pen, p - new Vector(0, 2.7), p + new Vector(0, 2.7));
                break;
        }
    }

    private void DrawWall(DrawingContext dc, WelcomeRoomScene.Wall wall, Size size)
    {
        var direction = wall.B - wall.A;
        int pieces = Math.Max(1, (int)Math.Ceiling(direction.Length / 4.5));
        var step = direction / pieces;
        var offset = wall.Vertical ? new Vector(1.75, 0) : new Vector(0, 1.75);
        for (var i = 0; i < pieces; i++)
        {
            var p = wall.A + step * (i + .5);
            var light = Light(p, size, wall.Emphasis);
            var growth = WelcomeRoomScene.Smooth((light.Wave - .045) / .73);
            var half = step * (.19 + .32 * growth);
            var alpha = .84 * wall.Gain * light.Clear * (.27 + .68 * growth);
            if (alpha < 1d / 64) continue;
            dc.DrawLine(Ink(light.Hue, alpha), p - half, p + half);
            if (wall.Double && growth > .42)
                dc.DrawLine(Ink(light.Hue, alpha * .62 * WelcomeRoomScene.Smooth((growth - .42) / .55)), p - half + offset, p + half + offset);
        }
    }
}
