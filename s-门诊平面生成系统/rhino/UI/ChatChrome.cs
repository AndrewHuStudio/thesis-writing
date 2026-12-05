using Eto.Drawing;
using Eto.Forms;
using AutomationProperties = System.Windows.Automation.AutomationProperties;
using Border = System.Windows.Controls.Border;
using CornerRadius = System.Windows.CornerRadius;
using Thickness = System.Windows.Thickness;
using Media = System.Windows.Media;

namespace OutpatientRhino;

internal static class ChatChrome
{
    internal const byte TranscriptGray = 247;
    internal static readonly Media.Brush TranscriptGround = Brush(TranscriptGray, TranscriptGray, TranscriptGray);
    private static readonly Media.Brush Frame = Brush(222, 222, 222);
    private static readonly Media.Brush Accent = Brush(40, 40, 40);
    private static readonly Media.Brush Disabled = Brush(231, 231, 231);
    private static readonly Media.Brush Ink = Brush(37, 37, 37);
    private static readonly Media.Brush Muted = Brush(98, 98, 98);

    internal static System.Windows.Controls.ControlTemplate LoadTemplate(string resource)
    {
        using var stream = typeof(ChatChrome).Assembly.GetManifestResourceStream("OutpatientRhino." + resource + ".xaml")!;
        return (System.Windows.Controls.ControlTemplate)System.Windows.Markup.XamlReader.Load(stream);
    }

    internal static Panel Rounded(Control content, Color fill, Padding padding, double radius, bool outlined = false)
    {
        var surface = new Panel { Content = content, BackgroundColor = fill, Padding = padding };
        if (surface.ControlObject is Border border)
        {
            border.CornerRadius = new CornerRadius(radius);
            if (outlined)
            {
                border.BorderThickness = new Thickness(1);
                border.BorderBrush = Frame;
            }
        }
        return surface;
    }

    internal static Panel Composer(TextArea editor, Button add, Button action, BriefUpload intake, ConversationArea area,
        Panel decisions)
    {
        var content = ChatLayout.Column(4);
        content.Items.Add(intake);
        content.Items.Add(ChatLayout.Row(add, new TableCell(editor, true), action));
        editor.ToolTip = "Enter 发送消息和附件，Shift+Enter 换行。";
        var frameContent = ChatLayout.Column(0);
        frameContent.Items.Add(decisions);
        frameContent.Items.Add(new Panel { Content = content, Padding = new Padding(7, 4) });
        var surface = Rounded(frameContent, Colors.White, new Padding(0), 16, outlined: true);
        if (editor.ControlObject is System.Windows.Controls.TextBox textbox)
        {
            const int inset = 4;
            var lineHeight = textbox.FontFamily.LineSpacing * textbox.FontSize;
            var compactHeight = Math.Max(30, (int)Math.Ceiling(lineHeight) + inset);
            var maxHeight = Math.Max(compactHeight, (int)Math.Ceiling(lineHeight * 5) + inset);
            // Eto TextArea has its own preferred height. Size it from the wrapped WPF content instead.
            editor.Height = compactHeight;
            textbox.AddHandler(System.Windows.Controls.ScrollViewer.ScrollChangedEvent,
                new System.Windows.Controls.ScrollChangedEventHandler((_, args) =>
                {
                    if (args.OriginalSource is not System.Windows.Controls.ScrollViewer scroll ||
                        !double.IsFinite(scroll.ExtentHeight)) return;
                    var desired = Math.Clamp((int)Math.Ceiling(scroll.ExtentHeight) + inset, compactHeight, maxHeight);
                    if (textbox.Height != desired) editor.Height = desired;
                }));
            textbox.VerticalAlignment = System.Windows.VerticalAlignment.Center;
            textbox.BorderThickness = new Thickness(0);
            textbox.Padding = new Thickness(0);
            textbox.Foreground = Media.Brushes.Black;
            textbox.CaretBrush = textbox.Foreground;
            AutomationProperties.SetName(textbox, "发消息");
            textbox.Template = (System.Windows.Controls.ControlTemplate)System.Windows.Markup.XamlReader.Parse("""
                <ControlTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
                                 xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" TargetType="TextBox">
                  <Border Background="Transparent" Padding="2,2,2,2">
                    <Grid>
                      <ScrollViewer x:Name="PART_ContentHost" Focusable="False" VerticalAlignment="Center"
                                    HorizontalScrollBarVisibility="Disabled" VerticalScrollBarVisibility="Auto"/>
                      <TextBlock x:Name="Hint" Text="发消息..." Foreground="#707070" Margin="2,0,0,0"
                                 VerticalAlignment="Center" Visibility="Collapsed" IsHitTestVisible="False"/>
                    </Grid>
                  </Border>
                  <ControlTemplate.Triggers>
                    <Trigger Property="Text" Value="">
                      <Setter TargetName="Hint" Property="Visibility" Value="Visible"/>
                    </Trigger>
                  </ControlTemplate.Triggers>
                </ControlTemplate>
                """);
        }
        foreach (var button in new[] { add, action })
        {
            if (button.ControlObject is System.Windows.Controls.Button native)
            {
                native.MaxHeight = 30;
                native.VerticalAlignment = System.Windows.VerticalAlignment.Bottom;
            }
        }
        if (surface.ControlObject is Border frame && editor.ControlObject is System.Windows.Controls.TextBox input)
        {
            var idleEdge = Brush(200, 200, 200);
            var focusEdge = Brush(102, 102, 102);
            var shadow = new Media.Effects.DropShadowEffect();
            frame.Effect = shadow;
            void RefreshGlow()
            {
                var focused = input.IsKeyboardFocused;
                var landing = area.CenterWelcome;
                frame.BorderBrush = focused ? focusEdge : idleEdge;
                shadow.Color = Media.Colors.Black;
                shadow.BlurRadius = focused ? 15 : 9;
                shadow.ShadowDepth = focused ? 0 : 2;
                shadow.Direction = 270;
                shadow.Opacity = landing ? (focused ? 0.12 : 0.07) : focused ? 0.16 : 0.09;
            }
            area.PresentationChanged += RefreshGlow;
            input.IsKeyboardFocusedChanged += (_, _) => RefreshGlow();
            RefreshGlow();
        }
        return surface;
    }

    internal static Button AddButton()
    {
        var button = new Button { Text = "＋", Width = 30, Height = 30 };
        if (button.ControlObject is not System.Windows.Controls.Button native)
            return button;
        native.MinWidth = 0;
        AutomationProperties.SetName(native, "添加任务书");
        native.Template = (System.Windows.Controls.ControlTemplate)System.Windows.Markup.XamlReader.Parse("""
            <ControlTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
                             xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" TargetType="Button">
              <Border x:Name="HitArea" Background="Transparent" CornerRadius="15">
                <Path Data="M 0,7 L 14,7 M 7,0 L 7,14" Stroke="#404040" StrokeThickness="1.5"
                      HorizontalAlignment="Center" VerticalAlignment="Center"/>
              </Border>
              <ControlTemplate.Triggers>
                <Trigger Property="IsMouseOver" Value="True">
                  <Setter TargetName="HitArea" Property="Background" Value="#EFEFEF"/>
                </Trigger>
                <Trigger Property="IsKeyboardFocused" Value="True">
                  <Setter TargetName="HitArea" Property="Background" Value="#E6E6E6"/>
                </Trigger>
                <Trigger Property="IsEnabled" Value="False">
                  <Setter TargetName="HitArea" Property="Opacity" Value="0.45"/>
                </Trigger>
              </ControlTemplate.Triggers>
            </ControlTemplate>
            """);
        return button;
    }

    internal static Button ComposerActionButton()
    {
        var button = new Button { Text = "发送消息", Width = 30, Height = 30, Enabled = false };
        if (button.ControlObject is System.Windows.Controls.Button native)
        {
            native.MinWidth = 0;
            var empty = Media.Color.FromRgb(238, 238, 238);
            var active = Media.Color.FromRgb(48, 48, 48);
            var fill = new Media.SolidColorBrush(empty);
            native.Background = fill;
            native.IsEnabledChanged += (_, _) =>
            {
                var start = fill.Color;
                var target = native.IsEnabled ? active : empty;
                fill.Color = target;
                var fade = System.Windows.SystemParameters.ClientAreaAnimation
                    ? new Media.Animation.ColorAnimation(start, target, TimeSpan.FromMilliseconds(160))
                        { FillBehavior = Media.Animation.FillBehavior.Stop }
                    : null;
                fill.BeginAnimation(Media.SolidColorBrush.ColorProperty, fade);
            };
            using var source = typeof(ChatChrome).Assembly.GetManifestResourceStream("OutpatientRhino.ComposerAction.xaml")!;
            native.Template = (System.Windows.Controls.ControlTemplate)System.Windows.Markup.XamlReader.Load(source);
        }
        return button;
    }

    internal static void SetComposerAction(Button button, bool busy, bool enabled)
    {
        var caption = busy ? "停止当前任务" : "发送消息";
        if (button.ControlObject is System.Windows.Controls.Button native)
        {
            native.Tag = busy ? "Stop" : "Send";
            AutomationProperties.SetName(native, caption);
        }
        button.ToolTip = caption;
        button.Enabled = enabled;
    }

    // Rhino themes the Eto button's inner label independently of its WPF foreground.
    // Draw the caption and surface together so both use the same interaction state.
    private static readonly System.Windows.Controls.ControlTemplate ChatButtonTemplate =
        (System.Windows.Controls.ControlTemplate)System.Windows.Markup.XamlReader.Parse("""
            <ControlTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
                             xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" TargetType="Button">
              <Border x:Name="Surface" Background="{TemplateBinding Background}"
                      BorderBrush="{TemplateBinding BorderBrush}" BorderThickness="1"
                      CornerRadius="5" Padding="7,3">
                <TextBlock Text="{Binding Path=(AutomationProperties.Name), RelativeSource={RelativeSource TemplatedParent}}"
                           Foreground="{TemplateBinding Foreground}"
                           HorizontalAlignment="Center" VerticalAlignment="Center"/>
              </Border>
              <ControlTemplate.Triggers>
                <Trigger Property="IsMouseOver" Value="True">
                  <Setter TargetName="Surface" Property="BorderBrush" Value="#707070"/>
                </Trigger>
                <Trigger Property="IsKeyboardFocused" Value="True">
                  <Setter TargetName="Surface" Property="BorderBrush" Value="#737373"/>
                </Trigger>
                <Trigger Property="IsPressed" Value="True">
                  <Setter TargetName="Surface" Property="Opacity" Value="0.78"/>
                </Trigger>
              </ControlTemplate.Triggers>
            </ControlTemplate>
            """);

    internal static Button Button(string text, bool primary)
    {
        var button = new Button { Text = text };
        if (button.ControlObject is not System.Windows.Controls.Button native)
            return button;
        native.Template = ChatButtonTemplate;
        AutomationProperties.SetName(native, text);
        void Refresh()
        {
            native.Background = !native.IsEnabled ? Disabled : primary ? Accent : Media.Brushes.White;
            native.Foreground = !native.IsEnabled ? Muted : primary ? Media.Brushes.White : Ink;
            native.BorderBrush = native.IsEnabled && primary ? Accent : Frame;
        }
        native.IsEnabledChanged += (_, _) => Refresh();
        Refresh();
        return button;
    }

    internal static void SetCaption(Button button, string caption)
    {
        button.Text = caption;
        if (button.ControlObject is System.Windows.Controls.Button native)
            AutomationProperties.SetName(native, caption);
    }

    private static readonly System.Windows.Controls.ControlTemplate FollowUpTemplate = LoadTemplate("ChatFollowUp");

    internal static Button FollowUpButton(string text)
    {
        var button = new Button { Text = text, Height = 30, ToolTip = text };
        if (button.ControlObject is System.Windows.Controls.Button native)
        {
            AutomationProperties.SetName(native, text);
            native.MinWidth = 0;
            native.Cursor = System.Windows.Input.Cursors.Hand;
            native.Template = FollowUpTemplate;
        }
        return button;
    }

    internal static Media.Brush Brush(byte red, byte green, byte blue)
    {
        var brush = new Media.SolidColorBrush(Media.Color.FromRgb(red, green, blue));
        brush.Freeze();
        return brush;
    }
}
