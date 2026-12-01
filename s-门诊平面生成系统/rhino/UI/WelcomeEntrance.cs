using Eto.Drawing;
using Eto.Forms;
using System.Windows.Automation;
using System.Windows.Input;
using System.Windows.Media.Animation;
using Wpf = System.Windows;
using Native = System.Windows.Controls;

namespace OutpatientRhino;

internal sealed class ConversationArea : Panel
{
    private readonly ChatTimeline chat;
    private readonly WelcomeEntrance home;
    private bool enteredConversation;

    internal event Action? PresentationChanged;
    internal bool ShowingWelcome => Content == home;
    internal bool CenterWelcome => ShowingWelcome && !home.HasPreparation;

    internal ConversationArea(ChatTimeline chat)
    {
        this.chat = chat;
        Content = home = new WelcomeEntrance();
        chat.UserMessageAdded += Enter;
        chat.HasRowsChanged += hasRows =>
        {
            if (enteredConversation) return;
            home.ShowPreparation(hasRows ? chat : null);
            PresentationChanged?.Invoke();
        };
    }

    internal void Enter(bool animate = false)
    {
        if (enteredConversation) return;
        enteredConversation = true;
        if (!animate || !System.Windows.SystemParameters.ClientAreaAnimation ||
            Content?.ControlObject is not System.Windows.FrameworkElement { IsVisible: true } welcome)
        {
            ShowTranscript();
            return;
        }

        welcome.IsHitTestVisible = false;
        KeyboardNavigation.SetTabNavigation(welcome, KeyboardNavigationMode.None);
        var fade = new DoubleAnimation(1, 0, TimeSpan.FromMilliseconds(180))
        {
            EasingFunction = new QuadraticEase { EasingMode = EasingMode.EaseIn }
        };
        fade.Completed += (_, _) => { if (!IsDisposed && enteredConversation) ShowTranscript(); };
        welcome.BeginAnimation(System.Windows.UIElement.OpacityProperty, fade);
    }

    private void ShowTranscript()
    {
        home.ShowPreparation(null);
        Content = chat;
        PresentationChanged?.Invoke();
    }

    internal void ReturnHome()
    {
        enteredConversation = false;
        var welcome = (Wpf.FrameworkElement)home.ControlObject;
        welcome.BeginAnimation(Wpf.UIElement.OpacityProperty, null);
        welcome.IsHitTestVisible = true;
        KeyboardNavigation.SetTabNavigation(welcome, KeyboardNavigationMode.Continue);
        home.ShowPreparation(null);
        Content = home;
        PresentationChanged?.Invoke();
    }
}

internal sealed class WelcomeEntrance : Panel
{
    private readonly TableLayout group;
    private readonly Panel header = new();
    private readonly Panel preparation = new();
    private readonly TableLayout withPreparation;

    internal bool HasPreparation => preparation.Content != null;

    internal WelcomeEntrance()
    {
        withPreparation = new TableLayout
        {
            Spacing = new Size(0, 12),
            Rows = { new TableRow(header), new TableRow(preparation) { ScaleHeight = true } }
        };
        var logo = new ImageView
        {
            Image = Bitmap.FromResource("OutpatientRhino.Welcome.png", typeof(WelcomeEntrance).Assembly),
            Size = new Size(60, 60)
        };
        const string introduction = "你好我是MediPlan，";
        const string question = "有什么可以帮到你？";
        var greeting = new Label
        {
            Text = introduction + question,
            Font = new Font(SystemFont.Bold, 15), TextColor = Color.FromArgb(27, 43, 35),
            Wrap = WrapMode.Word, TextAlignment = TextAlignment.Center
        };
        if (greeting.ControlObject is System.Windows.Controls.ContentControl label)
        {
            // Wrap at the boundary between phrases during measure, including the first frame.
            var text = new System.Windows.Controls.TextBlock
            {
                TextWrapping = System.Windows.TextWrapping.Wrap,
                TextAlignment = System.Windows.TextAlignment.Center
            };
            foreach (var phrase in new[] { introduction, question })
                text.Inlines.Add(new System.Windows.Documents.InlineUIContainer(
                    new System.Windows.Controls.TextBlock { Text = phrase }) { BaselineAlignment = System.Windows.BaselineAlignment.Baseline });
            label.Content = text;
            AutomationProperties.SetName(text, introduction + question);
        }
        group = new TableLayout
        {
            Spacing = new Size(0, 12),
            Rows = { new TableRow(logo), new TableRow(greeting) }
        };
        Content = group;
        if (logo.ControlObject is System.Windows.FrameworkElement image)
            image.HorizontalAlignment = System.Windows.HorizontalAlignment.Center;
        if (group.ControlObject is System.Windows.FrameworkElement surface)
            surface.VerticalAlignment = System.Windows.VerticalAlignment.Center;
    }

    internal void ShowPreparation(ChatTimeline? chat)
    {
        if (preparation.Content == chat) return;
        preparation.Content = chat;
        Content = null;
        if (chat == null)
        {
            header.Content = null;
            Content = group;
            return;
        }
        header.Content = group;
        Content = withPreparation;
    }

    internal static Button Suggestion(string caption, string icon)
    {
        var button = new Button { Text = caption, Height = 30 };
        var native = (Native.Button)button.ControlObject;
        native.MinWidth = 0;
        native.Margin = new Wpf.Thickness(3, 3, 3, 3);
        native.FontSize = 13;
        native.Tag = Wpf.Media.Geometry.Parse(icon);
        native.Template = ActionTemplate;
        AutomationProperties.SetName(native, caption);
        return button;
    }

    internal static Control SuggestionRow(params Button[] buttons)
    {
        var row = new Native.WrapPanel { HorizontalAlignment = Wpf.HorizontalAlignment.Center,
            Margin = new Wpf.Thickness(0, 10, 0, 0) };
        foreach (var button in buttons) row.Children.Add((Native.Button)button.ControlObject);
        // Eto stretches the hosted root; its child can measure and center the chips.
        return new NativeControlHost(new Native.Grid { Children = { row } });
    }

    private static readonly Native.ControlTemplate ActionTemplate =
        (System.Windows.Controls.ControlTemplate)System.Windows.Markup.XamlReader.Parse("""
            <ControlTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
                xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" TargetType="Button">
              <Border x:Name="Chip" Background="#EFFFFFFF" BorderBrush="#C9DCD1" BorderThickness="1"
                      CornerRadius="9" Padding="8,0" SnapsToDevicePixels="True">
                <StackPanel Orientation="Horizontal" VerticalAlignment="Center" HorizontalAlignment="Center">
                  <Viewbox Width="14" Height="14" Margin="0,0,5,0" IsHitTestVisible="False">
                    <Canvas Width="16" Height="16">
                      <Path x:Name="Icon" Data="{Binding Tag, RelativeSource={RelativeSource TemplatedParent}}"
                            Stroke="#4D6D5E" StrokeThickness="1.35" StrokeLineJoin="Round"
                            StrokeStartLineCap="Round" StrokeEndLineCap="Round"/>
                    </Canvas>
                  </Viewbox>
                  <TextBlock Text="{Binding Path=(AutomationProperties.Name), RelativeSource={RelativeSource TemplatedParent}}"
                             Foreground="#3C5549" VerticalAlignment="Center" TextTrimming="CharacterEllipsis"/>
                </StackPanel>
              </Border>
              <ControlTemplate.Triggers>
                <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="Chip" Property="Background" Value="#EAF6EF"/></Trigger>
                <Trigger Property="IsKeyboardFocused" Value="True"><Setter TargetName="Chip" Property="BorderBrush" Value="#397856"/></Trigger>
                <Trigger Property="IsPressed" Value="True"><Setter TargetName="Chip" Property="Background" Value="#DDEDE3"/></Trigger>
                <Trigger Property="IsEnabled" Value="False"><Setter TargetName="Chip" Property="Opacity" Value=".55"/></Trigger>
              </ControlTemplate.Triggers>
            </ControlTemplate>
            """);
}
