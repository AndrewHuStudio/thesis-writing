using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Shape = System.Windows.Shapes.Path;

namespace OutpatientRhino;

// Adorn Rhino's existing caption. Transparent gaps pass mouse input through to Rhino for dragging.
internal sealed class WindowCaption : Adorner
{
    private readonly AdornerLayer layer;
    private readonly Grid row = new();
    private readonly TextBlock title = new() { VerticalAlignment = VerticalAlignment.Center,
        TextTrimming = TextTrimming.CharacterEllipsis, Padding = new Thickness(3, 0, 4, 0) };
    private readonly Button back, pin, more, history, create, close;
    private readonly Brush iconInk, pinnedInk, pinnedSurface;
    private readonly FrameworkElement? dockHeader;
    private readonly Thickness originalMargin;
    private const double CloseWidth = 22;
    private const double GlyphSize = 12;
    private const double GlyphOffsetY = 1.6; // Match the native gear's lower optical baseline.
    private static readonly Brush LightIconInk = new SolidColorBrush(Color.FromRgb(131, 132, 137));
    private static readonly ControlTemplate ButtonTemplate = (ControlTemplate)System.Windows.Markup.XamlReader.Parse("""
        <ControlTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
                         xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" TargetType="Button">
          <Border Background="{TemplateBinding Background}">
            <Grid>
              <Border x:Name="Feedback" IsHitTestVisible="False"/>
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Grid>
          </Border>
          <ControlTemplate.Triggers>
            <MultiTrigger>
              <MultiTrigger.Conditions>
                <Condition Property="IsMouseOver" Value="True"/>
                <Condition Property="IsEnabled" Value="True"/>
              </MultiTrigger.Conditions>
              <Setter TargetName="Feedback" Property="Background" Value="#14000000"/>
            </MultiTrigger>
            <Trigger Property="IsPressed" Value="True">
              <Setter TargetName="Feedback" Property="Background" Value="#26000000"/>
            </Trigger>
          </ControlTemplate.Triggers>
        </ControlTemplate>
        """);
    private readonly FrameworkElement strip;
    private readonly Thickness inset;
    internal FrameworkElement Strip => strip;

    internal WindowCaption(FrameworkElement strip, FrameworkElement anchor, AdornerLayer layer, Thickness inset, FrameworkElement? dockHeader,
        Action home, Action toggle, Action<Button> menu, Action<Button> browse, Action dismiss) : base(anchor)
    {
        this.layer = layer;
        this.strip = strip;
        this.inset = inset;
        this.dockHeader = dockHeader;
        var surface = CaptionBackground(strip);
        var dark = surface.Color.R * .2126 + surface.Color.G * .7152 + surface.Color.B * .0722 < 115;
        iconInk = SystemParameters.HighContrast ? SystemColors.ControlTextBrush :
            dark ? Brushes.Silver : LightIconInk;
        pinnedInk = SystemParameters.HighContrast ? SystemColors.HighlightTextBrush : Brushes.Black;
        pinnedSurface = SystemParameters.HighContrast ? SystemColors.HighlightBrush : dark ? Brushes.Silver : Brushes.Transparent;
        title.Foreground = SystemParameters.HighContrast || dark ? iconInk : new SolidColorBrush(Color.FromRgb(96, 96, 96));
        var wash = new Border { Background = surface, IsHitTestVisible = false };
        Grid.SetColumnSpan(wash, 6);
        row.Children.Add(wash);
        title.IsHitTestVisible = false;
        for (var i = 0; i < 6; i++) row.ColumnDefinitions.Add(new ColumnDefinition {
            Width = i == 1 ? new GridLength(1, GridUnitType.Star) : GridLength.Auto });
        back = Icon(0, "返回首页", "M13,3 L6,10 L13,17 M6,10 H19", _ => home());
        Grid.SetColumn(title, 1);
        row.Children.Add(title);
        pin = Icon(2, "置顶 MediPlan 窗口", "M5,2 L15,2 L13,4 V8 L16,11 V12 H4 V11 L7,8 V4 Z M10,12 V19", _ => toggle());
        more = Icon(3, "更多操作", "M3,10 h1 M9.5,10 h1 M16,10 h1", menu);
        history = Icon(4, "对话历史", "M2,4 V9 H7 M2,9 A8,8 0 1 1 4,16 M10,5 V10 L14,12", browse);
        create = Icon(5, "新建对话", "M10,3 H4 Q2,3 2,5 V16 Q2,18 4,18 H15 Q17,18 17,16 V10 M8,13 L9,9 L16,2 L19,5 L12,12 Z", _ => home());
        close = MakeButton("关闭 MediPlan", "M4,4 L16,16 M16,4 L4,16", _ => dismiss());
        close.Width = CloseWidth;
        close.Background = surface;
        AddVisualChild(row);
        AddVisualChild(close);
        if (dockHeader != null)
        {
            // Reserve space after the native gear. Both custom visuals belong to the adorner.
            originalMargin = dockHeader.Margin;
            var margin = originalMargin;
            margin.Right += CloseWidth;
            dockHeader.SetCurrentValue(MarginProperty, margin);
        }
        strip.SizeChanged += StripSizeChanged;
        layer.Add(this);
    }

    private static SolidColorBrush CaptionBackground(FrameworkElement strip)
    {
        // The tab is painted by Rhino's theme, not by a WPF ControlTemplate.
        var pixel = new RenderTargetBitmap(1, 1, 96, 96, PixelFormats.Pbgra32);
        var sample = new DrawingVisual();
        using (var dc = sample.RenderOpen())
            dc.DrawRectangle(new VisualBrush(strip) { ViewboxUnits = BrushMappingMode.Absolute,
                Viewbox = new Rect(Math.Max(0, strip.ActualWidth / 2), 2, 1, 1) }, null, new Rect(0, 0, 1, 1));
        pixel.Render(sample);
        byte[] bgra = new byte[4];
        pixel.CopyPixels(bgra, 4, 0);
        return bgra[3] == 255 ? new SolidColorBrush(Color.FromRgb(bgra[2], bgra[1], bgra[0])) : SystemColors.ControlBrush;
    }

    private Button Icon(int column, string hint, string geometry, Action<Button> click)
    {
        var button = MakeButton(hint, geometry, click);
        Grid.SetColumn(button, column);
        row.Children.Add(button);
        return button;
    }

    private Button MakeButton(string hint, string geometry, Action<Button> click)
    {
        var button = new Button { Width = 24, Padding = new Thickness(0), Background = Brushes.Transparent,
            BorderThickness = new Thickness(0), ToolTip = hint, Template = ButtonTemplate };
        button.Content = new Shape { Data = Geometry.Parse(geometry), Stroke = iconInk, StrokeThickness = 1.1,
            StrokeLineJoin = PenLineJoin.Round, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round,
            Width = GlyphSize, Height = GlyphSize, Stretch = Stretch.Uniform,
            RenderTransform = new TranslateTransform(0, GlyphOffsetY) };
        AutomationProperties.SetName(button, hint);
        button.Click += (_, _) => click(button);
        return button;
    }

    internal void Update(string name, bool active, bool hasChat, bool canNavigate)
    {
        title.Text = name;
        var glyph = (Shape)pin.Content;
        glyph.Stroke = active ? pinnedInk : iconInk;
        glyph.Fill = active ? pinnedInk : Brushes.Transparent;
        pin.Background = active ? pinnedSurface : Brushes.Transparent;
        pin.ToolTip = active ? "取消窗口置顶" : "置顶 MediPlan 窗口";
        AutomationProperties.SetName(pin, (string)pin.ToolTip);
        more.IsEnabled = hasChat && canNavigate;
        back.IsEnabled = history.IsEnabled = create.IsEnabled = canNavigate;
    }

    // Docked panel and grey tab strip are siblings in Rhino's Eto grid. Attach only
    // to this panel's caption canvas; the gear has its own adjacent cell.
    internal static FrameworkElement? FindDockedStrip(FrameworkElement panel, out Thickness inset, out FrameworkElement? dockHeader)
    {
        inset = default;
        dockHeader = null;
        for (DependencyObject child = panel; VisualTreeHelper.GetParent(child) is { } parent; child = parent)
        {
            if (parent is not Grid grid || child is not FrameworkElement content || Grid.GetRow(content) == 0) continue;
            foreach (var header in grid.Children.OfType<FrameworkElement>())
                if (Grid.GetRow(header) == Grid.GetRow(content) - 1 && Grid.GetColumn(header) == Grid.GetColumn(content)
                    && header.ActualHeight is > 0 and <= 45)
                {
                    if (header is Canvas direct)
                    {
                        inset = new Thickness(0, 0, 20, 0);
                        dockHeader = header;
                        return direct;
                    }
                    if (header is Border { Child: Grid headerGrid } &&
                        headerGrid.Children.OfType<Canvas>().FirstOrDefault(item => Grid.GetColumn(item) == 0) is { } canvas)
                    {
                        dockHeader = header;
                        return canvas;
                    }
                }
        }
        return null;
    }

    internal void Remove()
    {
        strip.SizeChanged -= StripSizeChanged;
        layer.Remove(this);
        dockHeader?.SetCurrentValue(MarginProperty, originalMargin);
    }
    private void StripSizeChanged(object sender, SizeChangedEventArgs args) => InvalidateMeasure();
    protected override int VisualChildrenCount => 2;
    protected override Visual GetVisualChild(int index) => index == 0 ? row : close;
    protected override Size MeasureOverride(Size available)
    {
        row.Measure(new Size(Math.Max(0, strip.RenderSize.Width - inset.Right), 22));
        close.Measure(new Size(CloseWidth, 22));
        return AdornedElement.RenderSize;
    }
    protected override Size ArrangeOverride(Size size)
    {
        if (strip != AdornedElement && !strip.IsDescendantOf(AdornedElement))
        {
            row.Arrange(new Rect(0, 0, 0, 0));
            close.Arrange(new Rect(0, 0, 0, 0));
            return size;
        }
        var offset = strip.TranslatePoint(new Point(), AdornedElement);
        var stripSize = strip.RenderSize;
        var height = Math.Min(dockHeader?.RenderSize.Height ?? stripSize.Height, 22);
        row.Arrange(new Rect(offset.X, offset.Y + inset.Top, Math.Max(0, stripSize.Width - inset.Right), height));
        var edge = dockHeader == null ? stripSize.Width
            : dockHeader.TranslatePoint(new Point(dockHeader.RenderSize.Width + CloseWidth, 0), AdornedElement).X;
        close.Arrange(new Rect(Math.Max(0, edge - CloseWidth), offset.Y + inset.Top, CloseWidth, height));
        return size;
    }
    protected override HitTestResult? HitTestCore(PointHitTestParameters hit) => null;
}
