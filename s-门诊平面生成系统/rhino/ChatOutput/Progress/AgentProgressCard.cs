using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Forms;
using Microsoft.Web.WebView2.Wpf;

namespace OutpatientRhino;

internal sealed class AgentProgressCard : Panel
{
    private readonly List<JsonObject> events = [];
    private readonly Uri page = new(Path.Combine(Path.GetDirectoryName(typeof(AgentProgressCard).Assembly.Location)!,
        "ChatProgress", "index.html"));
    private WebView2? browser;
    private readonly Stopwatch elapsed = Stopwatch.StartNew();
    private readonly Button toggle = new() { Visible = false };
    private readonly Panel details = new() { Visible = false };
    private readonly Panel output = new() { Visible = false };
    internal JsonObject? Inputs { get; private set; }
    private Action? editInputs;
    private TimeSpan? restoredDuration;
    private bool durationKnown = true;
    private bool ready, retired, grouped;
    private string title, detail;
    private readonly Action<double> scroll;
    private readonly Action follow;

    internal AgentProgressCard(string initial, Action<double> scroll, Action follow)
    {
        this.scroll = scroll;
        this.follow = follow;
        title = initial;
        detail = "";
        if (toggle.ControlObject is System.Windows.Controls.Button button)
        {
            button.Template = (System.Windows.Controls.ControlTemplate)System.Windows.Markup.XamlReader.Parse(
                """
                <ControlTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" TargetType="Button">
                  <Grid Background="Transparent">
                    <Border Name="surface" HorizontalAlignment="Left" Background="White" CornerRadius="4" Padding="6,4" MinHeight="28">
                      <DockPanel LastChildFill="True">
                        <Path DockPanel.Dock="Left" VerticalAlignment="Center" Margin="0,0,7,0"
                              Data="M2,1 V10 Q2,12 4,12 H8 M2,5 H8 M8,3 H13 V7 H8 Z M8,10 H13 V14 H8 Z"
                              Width="15" Height="16" Stroke="#555555" StrokeThickness="1.4" StrokeLineJoin="Round"/>
                        <TextBlock DockPanel.Dock="Right" VerticalAlignment="Center" Margin="8,0,0,0" Foreground="#626262"
                                   Text="{Binding Tag, RelativeSource={RelativeSource TemplatedParent}}"/>
                        <TextBlock Name="caption" VerticalAlignment="Center" Foreground="#303030" FontWeight="SemiBold"
                                   TextTrimming="CharacterEllipsis"
                                   Text="{Binding Path=(AutomationProperties.Name), RelativeSource={RelativeSource TemplatedParent}}"/>
                      </DockPanel>
                    </Border>
                  </Grid>
                  <ControlTemplate.Triggers>
                    <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="surface" Property="Background" Value="#F4F4F4"/></Trigger>
                    <Trigger Property="IsPressed" Value="True"><Setter TargetName="surface" Property="Background" Value="#E8E8E8"/></Trigger>
                  </ControlTemplate.Triggers>
                </ControlTemplate>
                """);
            // WPF displays this adorner for keyboard navigation, separate from mouse-acquired focus.
            button.FocusVisualStyle = (System.Windows.Style)System.Windows.Markup.XamlReader.Parse("""
                <Style xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" TargetType="Control">
                  <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="Control">
                    <Border HorizontalAlignment="Left" VerticalAlignment="Center" Width="2" Height="18"
                            Background="#666666" CornerRadius="1" IsHitTestVisible="False"/>
                  </ControlTemplate></Setter.Value></Setter>
                </Style>
                """);
            button.Foreground = System.Windows.Media.Brushes.DimGray;
            button.Cursor = System.Windows.Input.Cursors.Hand;
            button.MinWidth = 0;
            button.FontSize = 12;
        }
        toggle.Click += (_, _) => { SetExpanded(!details.Visible); };
        var column = ChatLayout.Column(2);
        column.Items.Add(new StackLayoutItem(toggle, HorizontalAlignment.Stretch));
        column.Items.Add(details);
        column.Items.Add(output);
        Content = column;
    }

    internal void ShowToolGroup()
    {
        grouped = true;
        toggle.Visible = true;
        UpdateTime();
    }

    private void UpdateTime()
    {
        var seconds = (long)(restoredDuration ?? elapsed.Elapsed).TotalSeconds;
        var duration = seconds == 0 ? "不足 1 秒" : seconds < 60 ? $"{seconds} 秒" : $"{seconds / 60} 分钟 {seconds % 60} 秒";
        toggle.Text = grouped ? "工具调用" : title;
        if (toggle.ControlObject is System.Windows.Controls.Button button)
        {
            System.Windows.Automation.AutomationProperties.SetName(button, toggle.Text);
            button.Tag = (durationKnown ? duration + "   " : "") + (details.Visible ? "⌄" : "›");
            System.Windows.Automation.AutomationProperties.SetHelpText(button,
                $"{(details.Visible ? "收起" : "展开")}执行记录");
        }
    }

    private void SetExpanded(bool expanded)
    {
        if (retired || expanded == details.Visible) return;
        details.Visible = expanded;
        if (expanded && details.Content is null)
            Open();
        UpdateTime();
    }

    private void Open()
    {
        var view = new WebView2
        {
            CreationProperties = new CoreWebView2CreationProperties
            {
                UserDataFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "OutpatientRhino", "WebView2")
            }
        };
        browser = view;
        TranscriptClip.Attach(view);
        details.Height = 32;
        view.Loaded += Initialize;
        details.Content = new NativeControlHost(view);

        async void Initialize(object sender, System.Windows.RoutedEventArgs args)
        {
            view.Loaded -= Initialize;
            try
            {
                await view.EnsureCoreWebView2Async();
                if (browser != view) return;
                view.CoreWebView2.Settings.AreDefaultContextMenusEnabled = false;
                view.NavigationStarting += (_, args) => args.Cancel = !Uri.TryCreate(args.Uri, UriKind.Absolute, out var target) || target != page;
                view.NavigationCompleted += (_, args) =>
                {
                    if (!args.IsSuccess && browser == view) Fallback(args.WebErrorStatus.ToString());
                };
                view.WebMessageReceived += (_, args) =>
                {
                    if (browser != view || !Uri.TryCreate(args.Source, UriKind.Absolute, out var source) || source != page) return;
                    using var message = JsonDocument.Parse(args.WebMessageAsJson);
                    if (message.RootElement.TryGetProperty("ready", out var readyFlag))
                    {
                        ready = true;
                        Render();
                    }
                    else if (message.RootElement.TryGetProperty("scroll", out var dy) && dy.TryGetDouble(out var delta))
                        scroll(delta);
                    else if (message.RootElement.TryGetProperty("editInputs", out var edit) && edit.ValueKind == JsonValueKind.True && !elapsed.IsRunning)
                        editInputs?.Invoke();
                    else if (message.RootElement.TryGetProperty("height", out var height) && height.TryGetInt32(out var value))
                    {
                        var nextHeight = Math.Max(20, value + 2);
                        if (nextHeight != details.Height)
                        {
                            details.Height = nextHeight;
                            follow();
                        }
                    }
                };
                view.Source = page;
            }
            catch (Exception error)
            {
                if (browser == view) Fallback(error.Message);
            }
        }
    }

    private void ReleaseBrowser()
    {
        var old = browser;
        browser = null;
        ready = false;
        old?.Dispose();
    }

    private void Fallback(string reason)
    {
        ReleaseBrowser();
        details.Height = -1;
        details.Content = ChatTimeline.Text(title + " · 进度视图加载失败：" + reason);
    }

    internal void Archive()
    {
        SetExpanded(false);
        ReleaseBrowser();
        details.Content = null;
    }

    internal void AttachResult(Panel card)
    {
        output.Content = card;
        output.Visible = true;
        Render();
    }

    internal void SetInputs(JsonObject snapshot, Action? edit)
    {
        Inputs = snapshot;
        editInputs = edit;
        Render();
    }

    internal void DisableInputEditing()
    {
        editInputs = null;
        Render();
    }

    internal Dictionary<string, object?> Capture() => new()
    {
        ["events"] = events.Select(item => item.DeepClone().AsObject()).ToArray(), ["title"] = title, ["detail"] = detail,
        ["grouped"] = grouped, ["restoredDuration"] = restoredDuration ?? elapsed.Elapsed, ["durationKnown"] = durationKnown,
        ["inputs"] = Inputs?.DeepClone(), ["expanded"] = details.Visible
    };

    internal void RestoreGeneration(object? previous, string summary)
    {
        if (Inputs == null && LiveStateValues.Read(previous, "inputs") is JsonObject captured)
            Inputs = captured.DeepClone().AsObject();
        if (Inputs == null && previous?.GetType().GetProperty(nameof(Inputs),
            System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)?.GetValue(previous) is JsonObject snapshot)
            Inputs = snapshot.DeepClone().AsObject();
        detail = LiveStateValues.Read(previous, "detail") as string ?? "";
        if (LiveStateValues.Read(previous, "events") is IEnumerable<JsonObject> prior)
            events.AddRange(prior.Select(item => item.DeepClone().AsObject()));
        restoredDuration = LiveStateValues.Read(previous, "restoredDuration") as TimeSpan? ??
            (LiveStateValues.Read(previous, "elapsed") as Stopwatch)?.Elapsed;
        durationKnown = restoredDuration.HasValue && LiveStateValues.Read(previous, "durationKnown") is not false;
        grouped = LiveStateValues.Read(previous, "grouped") is true;
        Finish(summary);
        SetExpanded(LiveStateValues.Read(previous, "expanded") as bool? ?? (LiveStateValues.Read(previous, "details") as Panel)?.Visible ?? true);
    }

    internal void ReceivingReply()
    {
        if (retired || title == "正在生成回复") return;
        title = "正在生成回复";
        detail += " 已开始接收回复。";
        Render();
    }

    internal void UpdateStage(JsonElement message, bool confirmed)
    {
        if (!RecordStage(message, confirmed)) return;
        detail = "";
        Render();
    }

    internal void ReplaceStages(IEnumerable<JsonElement> stages, bool confirmed, TimeSpan duration)
    {
        events.Clear();
        foreach (var stage in stages) RecordStage(stage, confirmed);
        restoredDuration = duration;
        durationKnown = true;
        detail = "";
    }

    private bool RecordStage(JsonElement message, bool confirmed)
    {
        var stage = message.String("stage");
        if (retired || stage == null) return false;
        var record = new JsonObject { ["stage"] = stage, ["status"] = message.String("status") };
        if (confirmed && record["status"]?.ToString() == "awaiting_confirmation")
            record["status"] = "completed";
        foreach (var key in new[] {"attempt", "tools", "activity", "scheme_count", "room_count", "node_count", "edge_count", "score_count", "unreachable_count", "reason",
                                   "rooms", "required", "forbidden", "candidates", "doors", "routes", "unreachable", "connection_checks"})
            if (message.TryGetProperty(key, out var field))
                record[key] = JsonNode.Parse(field.GetRawText());
        if (message.TryGetProperty("issues", out _))
            record["issues"] = JsonSerializer.SerializeToNode(message.Items("issues").Select(OutpatientPanel.Issue));
        events.Add(record);
        return true;
    }

    internal void Finish(string summary, string? failure = null, string? reason = null)
    {
        if (retired) return;
        if (failure != null && events.LastOrDefault() is { } last && last["status"]?.ToString() != "completed")
            events.Add(new JsonObject { ["stage"] = last["stage"]?.ToString(), ["status"] = failure, ["reason"] = reason });
        title = summary;
        if (reason != null) detail = reason;
        elapsed.Stop();
        toggle.Visible = true;
        UpdateTime();
        Render();
    }

    private void Render()
    {
        if (ready)
            browser!.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(new {detail, events, inputs = Inputs,
                canEditInputs = editInputs != null && !elapsed.IsRunning, running = elapsed.IsRunning}));
    }

    internal void Retire()
    {
        if (retired) return;
        retired = true;
        ReleaseBrowser();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) Retire();
        base.Dispose(disposing);
    }
}
