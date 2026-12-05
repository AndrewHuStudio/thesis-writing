using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using Rhino.Input;
using Rhino.Input.Custom;

namespace OutpatientRhino;

internal sealed class BoundaryPickGlow : Adorner
{
    private const double LapSeconds = 1.5;
    private const int LapsPerColorCycle = 2;
    private const double GlowRadius = 22;
    private const double SampleSpacing = 8;
    private static readonly ImageBrush[][] Glow = CreateGlowPalette();
    private static readonly DependencyProperty Phase = AnimatedProperty("Phase");
    private static readonly DependencyProperty Strength = AnimatedProperty("Strength");
    private readonly AdornerLayer layer;
    private Size frameSize;
    private Rect[] samples = [];

    private static DependencyProperty AnimatedProperty(string name) =>
        DependencyProperty.Register(name, typeof(double), typeof(BoundaryPickGlow),
            new FrameworkPropertyMetadata(0d, FrameworkPropertyMetadataOptions.AffectsRender));

    internal BoundaryPickGlow(FrameworkElement target, AdornerLayer layer) : base(target)
    {
        this.layer = layer;
        IsHitTestVisible = false;
        Focusable = false;
        ClipToBounds = true;
        layer.Add(this);
    }

    internal void Start()
    {
        var strength = (double)GetValue(Strength);
        BeginAnimation(Strength, null);
        SetValue(Strength, 1d);
        if (SystemParameters.ClientAreaAnimation)
        {
            BeginAnimation(Strength, new DoubleAnimation(strength, 1, TimeSpan.FromMilliseconds(120))
                { FillBehavior = FillBehavior.Stop });
            BeginAnimation(Phase, new DoubleAnimation(0, LapsPerColorCycle, TimeSpan.FromSeconds(LapSeconds * LapsPerColorCycle))
                { RepeatBehavior = RepeatBehavior.Forever });
        }
    }

    internal void Stop()
    {
        var phase = (double)GetValue(Phase);
        var strength = (double)GetValue(Strength);
        BeginAnimation(Phase, null);
        SetValue(Phase, phase);
        BeginAnimation(Strength, null);
        SetValue(Strength, 0d);
        if (SystemParameters.ClientAreaAnimation)
            BeginAnimation(Strength, new DoubleAnimation(strength, 0, TimeSpan.FromMilliseconds(140))
                { FillBehavior = FillBehavior.Stop });
    }

    internal void Remove()
    {
        BeginAnimation(Phase, null);
        BeginAnimation(Strength, null);
        layer.Remove(this);
    }

    protected override void OnRender(DrawingContext dc)
    {
        var strength = (double)GetValue(Strength);
        if (strength <= 0) return;

        var size = AdornedElement.RenderSize;
        if (size != frameSize)
        {
            samples = SamplePerimeter(size);
            frameSize = size;
        }
        var laps = (double)GetValue(Phase);
        dc.PushOpacity(strength);
        for (var i = 0; i < samples.Length; i++)
        {
            double position = (i + 0.5) / samples.Length;
            double wave = (1 + Math.Cos(Math.Tau * (position - laps))) / 2;
            double opposite = 1 - wave;
            // Two broad crests travel over a continuously visible floor of light.
            double opacity = 0.22 + 0.78 * wave * wave * wave + 0.60 * Math.Pow(opposite, 4);
            double mix = (1 - Math.Cos(Math.Tau * (position - laps / LapsPerColorCycle))) / 2;
            var shades = Glow[(int)Math.Round(mix * (Glow.Length - 1))];
            dc.DrawRectangle(shades[(int)Math.Round(opacity * (shades.Length - 1))], null, samples[i]);
        }
        dc.Pop();
    }

    private static Rect[] SamplePerimeter(Size size)
    {
        const double inset = 1;
        double right = size.Width - inset, bottom = size.Height - inset;
        if (right <= inset || bottom <= inset) return [];
        var rect = new Rect(new Point(inset, inset), new Point(right, bottom));
        var r = Math.Min(8 - inset, Math.Min(rect.Width, rect.Height) / 2);

        Point[] tangent = [new(inset + r, inset), new(right - r, inset), new(right, inset + r),
            new(right, bottom - r), new(right - r, bottom), new(inset + r, bottom),
            new(inset, bottom - r), new(inset, inset + r)];
        double horizontal = rect.Width - 2 * r, vertical = rect.Height - 2 * r, arc = Math.PI * r / 2;
        double[] spans = [horizontal, arc, vertical, arc, horizontal, arc, vertical, arc];
        double perimeter = 2 * (horizontal + vertical) + 4 * arc;
        var bounds = new Rect[(int)Math.Ceiling(perimeter / SampleSpacing)];
        for (var i = 0; i < bounds.Length; i++)
        {
            double distance = (i + 0.5) * perimeter / bounds.Length;
            var center = PointOnFrame(distance, tangent, spans);
            bounds[i] = new Rect(center.X - GlowRadius, center.Y - GlowRadius, 2 * GlowRadius, 2 * GlowRadius);
        }
        return bounds;
    }

    private static Point PointOnFrame(double distance, Point[] tangent, double[] spans)
    {
        for (int i = 0; i < spans.Length; i++)
        {
            if (distance >= spans[i])
            {
                distance -= spans[i];
                continue;
            }
            var a = tangent[i];
            var b = tangent[(i + 1) % tangent.Length];
            double t = distance / spans[i];
            var d = b - a;
            if (i % 2 == 0) return a + t * d;
            // For a clockwise quarter circle the center lies to the right of its chord.
            var center = a + new Vector((d.X - d.Y) / 2, (d.X + d.Y) / 2);
            var v = a - center;
            var angle = t * Math.PI / 2;
            return center + Math.Cos(angle) * v + Math.Sin(angle) * new Vector(-v.Y, v.X);
        }
        return tangent[0];
    }

    private static ImageBrush[][] CreateGlowPalette()
    {
        // Every tint uses the same soft edge and shares its bitmap across opacity levels.
        const int diameter = (int)(4 * GlowRadius);
        var mask = new byte[diameter * diameter];
        double cutoff = Math.Exp(-4);
        for (var y = 0; y < diameter; y++)
        for (var x = 0; x < diameter; x++)
        {
            double dx = (2 * x + 1d) / diameter - 1, dy = (2 * y + 1d) / diameter - 1;
            double weight = Math.Max(0, (Math.Exp(-4 * (dx * dx + dy * dy)) - cutoff) / (1 - cutoff));
            mask[y * diameter + x] = (byte)Math.Round(145 * weight);
        }
        var light = Color.FromRgb(166, 166, 166);
        var medium = Color.FromRgb(113, 113, 113);
        var dark = Color.FromRgb(70, 70, 70);
        var palette = new ImageBrush[49][];
        for (int i = 0; i < palette.Length; i++)
        {
            double position = 2d * i / (palette.Length - 1);
            var color = position <= 1 ? Blend(light, medium, position) : Blend(medium, dark, position - 1);
            palette[i] = CreateGlowBrushes(mask, diameter, color);
        }
        return palette;
    }

    private static Color Blend(Color from, Color to, double t)
    {
        byte Channel(byte a, byte b) => (byte)Math.Round(a + (b - a) * t);
        return Color.FromRgb(Channel(from.R, to.R), Channel(from.G, to.G), Channel(from.B, to.B));
    }

    private static ImageBrush[] CreateGlowBrushes(byte[] mask, int diameter, Color color)
    {
        var pixels = new byte[mask.Length * 4];
        for (int i = 0; i < mask.Length; i++)
        {
            int alpha = mask[i];
            pixels[4 * i] = (byte)(color.B * alpha / 255);
            pixels[4 * i + 1] = (byte)(color.G * alpha / 255);
            pixels[4 * i + 2] = (byte)(color.R * alpha / 255);
            pixels[4 * i + 3] = (byte)alpha;
        }
        var image = BitmapSource.Create(diameter, diameter, 192, 192, PixelFormats.Pbgra32,
            null, pixels, diameter * 4);
        image.Freeze();
        var brushes = new ImageBrush[33];
        for (int i = 0; i < brushes.Length; i++)
        {
            var brush = new ImageBrush(image) { Opacity = (double)i / (brushes.Length - 1) };
            brush.Freeze();
            brushes[i] = brush;
        }
        return brushes;
    }
}

public sealed partial class OutpatientPanel
{
    private BoundaryPickGlow? boundaryFrame;
    private Func<GetResult>? waitingForBoundary;

    private void ConnectBoundaryFrame()
    {
        PinElement.Loaded += FrameLoaded;
        PinElement.Unloaded += FrameUnloaded;
        PinElement.IsVisibleChanged += FrameVisibilityChanged;
    }

    private void DisconnectBoundaryFrame()
    {
        PinElement.Loaded -= FrameLoaded;
        PinElement.Unloaded -= FrameUnloaded;
        PinElement.IsVisibleChanged -= FrameVisibilityChanged;
        CloseBoundaryFrame();
    }

    private void FrameLoaded(object sender, RoutedEventArgs e) => EnsureBoundaryFrame();
    private void FrameUnloaded(object sender, RoutedEventArgs e) => CloseBoundaryFrame();
    private void FrameVisibilityChanged(object sender, DependencyPropertyChangedEventArgs e)
    {
        if (PinElement.IsVisible) EnsureBoundaryFrame();
        else RemoveBoundaryFrame();
    }

    private void RemoveBoundaryFrame()
    {
        boundaryFrame?.Remove();
        boundaryFrame = null;
    }

    private void CloseBoundaryFrame()
    {
        waitingForBoundary = null;
        RemoveBoundaryFrame();
    }

    internal GetResult GetBoundaryWithFrame(GetObject getter) => GetWithBoundaryFrame(getter.Get);

    private GetResult GetWithBoundaryFrame(Func<GetResult> pick)
    {
        EnsureBoundaryFrame();
        waitingForBoundary = pick;
        boundaryFrame?.Start();
        try { return pick(); }
        finally
        {
            if (ReferenceEquals(waitingForBoundary, pick))
            {
                waitingForBoundary = null;
                boundaryFrame?.Stop();
            }
        }
    }

    private void EnsureBoundaryFrame()
    {
        var panel = PinElement;
        if (boundaryFrame != null || !panel.IsLoaded || !panel.IsVisible) return;
        var host = CurrentPinHost();
        var floatingContent = host != 0 && host != Rhino.RhinoApp.MainWindowHandle()
            ? (System.Windows.Interop.HwndSource.FromHwnd(host)?.RootVisual as Window)?.Content as FrameworkElement
            : null;
        var target = floatingContent ?? panel;
        var layer = AdornerLayer.GetAdornerLayer(target);
        if (layer == null)
        {
            target = panel;
            layer = AdornerLayer.GetAdornerLayer(panel);
        }
        if (layer == null)
        {
            // A native dock can host Eto without a window-level WPF adorner layer.
            var border = (Border)panel;
            if (border.Child is not AdornerDecorator decorator)
            {
                var content = border.Child;
                border.Child = null;
                decorator = new AdornerDecorator { Child = content };
                border.Child = decorator;
            }
            target = (FrameworkElement)decorator.Child;
            layer = decorator.AdornerLayer;
        }
        boundaryFrame = new BoundaryPickGlow(target, layer);
        if (waitingForBoundary != null) boundaryFrame.Start();
    }
}
