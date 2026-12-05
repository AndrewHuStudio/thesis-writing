using System.Diagnostics;
using System.Text.Json;
using System.Windows;
using System.Windows.Media.Animation;
using System.Windows.Threading;
using Eto.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace OutpatientRhino;

internal sealed class DecisionCardView : Panel
{
    private static readonly Uri Page = new(Path.Combine(
        Path.GetDirectoryName(typeof(DecisionCardView).Assembly.Location)!, "ChatProgress", "decision.html"));

    private readonly WebView2 view = new()
    {
        CreationProperties = new CoreWebView2CreationProperties
        {
            UserDataFolder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "OutpatientRhino", "WebView2")
        }
    };
    private readonly DispatcherTimer timeout = new() { Interval = TimeSpan.FromSeconds(10) };
    private readonly Func<JsonElement, Task> receive;
    private readonly Action retry;
    private bool ready, failed, released, hasDecision;
    private string? payload;
    private bool inline;
    private readonly bool docked;
    private int measuredHeight;
    private int targetHeight;
    private int dockedHeightLimit = 350;

    internal DecisionCardView(Func<JsonElement, Task> receive, Action retry, bool docked = false)
    {
        this.receive = receive;
        this.retry = retry;
        this.docked = docked;
        if (docked)
        {
            var host = (FrameworkElement)ControlObject;
            host.Height = 0;
            host.ClipToBounds = true;
            view.IsEnabled = false;
        }
        else Height = 44;
        Content = new NativeControlHost(view);
        timeout.Tick += OnTimeout;
        view.Loaded += Initialize;
    }

    internal bool HasKeyboardFocus => view.IsKeyboardFocusWithin;

    internal void SetDockedHeightLimit(int height)
    {
        dockedHeightLimit = height;
        if (hasDecision && !failed && measuredHeight > 0)
            ResizeDocked(Math.Min(measuredHeight, dockedHeightLimit));
    }

    private void ResizeDocked(int height)
    {
        if (targetHeight == height) return;
        targetHeight = height;
        var host = (FrameworkElement)ControlObject;
        var start = host.ActualHeight;
        // Eto's Height also sets MinHeight, which would snap the opening straight to its target.
        host.Height = height;
        if (!host.IsLoaded || !SystemParameters.ClientAreaAnimation)
        {
            host.BeginAnimation(FrameworkElement.HeightProperty, null);
            if (height == 0) SendPayload();
            return;
        }
        var motion = new DoubleAnimation(start, height, TimeSpan.FromMilliseconds(180))
        {
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut },
            FillBehavior = FillBehavior.Stop
        };
        if (height == 0)
            motion.Completed += (_, _) => { if (!released && !hasDecision) SendPayload(); };
        host.BeginAnimation(FrameworkElement.HeightProperty, motion);
    }

    private void SendPayload()
    {
        if (ready && !failed && payload != null) view.CoreWebView2.PostWebMessageAsJson(payload);
    }

    internal void PresentInline(object card, string token)
    {
        if (!inline) TranscriptClip.Attach(view);
        inline = hasDecision = true;
        payload = JsonSerializer.Serialize(new { card, token });
        if (ready && !failed) view.CoreWebView2.PostWebMessageAsJson(payload);
    }

    internal void Present(JsonElement pending, bool folded, string draft, bool busy, bool submitting, string? message,
        int reveal, bool resend, string version, string? savedAnswer)
    {
        var wasOpen = hasDecision;
        hasDecision = pending.ValueKind == JsonValueKind.Object && !submitting;
        var json = JsonSerializer.Serialize(new
        {
            decision = hasDecision || pending.Value("site_intake").ValueKind == JsonValueKind.True
                ? DecisionCardCopy.ForDisplay(pending) : null, folded, draft, busy, submitting,
            message, reveal, version, savedAnswer
        });
        if (!resend && json == payload) return;
        payload = json;
        view.IsEnabled = hasDecision;
        if (hasDecision)
        {
            if (!wasOpen && measuredHeight > 0)
                ResizeDocked(Math.Min(measuredHeight, dockedHeightLimit));
            SendPayload();
        }
        else if (targetHeight != 0) ResizeDocked(0);
        else if (!wasOpen && ((FrameworkElement)ControlObject).ActualHeight == 0) SendPayload();
    }

    private async void Initialize(object sender, RoutedEventArgs args)
    {
        view.Loaded -= Initialize;
        timeout.Start();
        try
        {
            await view.EnsureCoreWebView2Async();
            if (released || failed) return;
            var core = view.CoreWebView2;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.IsZoomControlEnabled = false;
            core.Settings.AreDefaultScriptDialogsEnabled = false;
            core.NavigationStarting += (_, e) => e.Cancel = !Uri.TryCreate(e.Uri, UriKind.Absolute, out var uri) || uri != Page;
            core.NewWindowRequested += (_, e) => e.Handled = true;
            core.NavigationCompleted += (_, e) => { if (!e.IsSuccess) ShowFailure(); };
            core.ProcessFailed += (_, e) =>
            {
                if (e.ProcessFailedKind is CoreWebView2ProcessFailedKind.BrowserProcessExited or CoreWebView2ProcessFailedKind.RenderProcessExited)
                    ShowFailure();
            };
            core.WebMessageReceived += OnMessage;
            view.Source = Page;
        }
        catch (Exception error)
        {
            Trace.WriteLine($"Decision card: {error.Message}");
            ShowFailure();
        }
    }

    private async void OnMessage(object? sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (released || failed || !Uri.TryCreate(args.Source, UriKind.Absolute, out var source) || source != Page) return;
        using var json = JsonDocument.Parse(args.WebMessageAsJson);
        var message = json.RootElement;
        switch (message.String("type"))
        {
            case "ready":
                timeout.Stop();
                ready = true;
                SendPayload();
                break;
            case "height" when message.Number("height") is { } height && double.IsFinite(height):
                if (hasDecision && height > 10)
                {
                    measuredHeight = (int)Math.Clamp(height, 11, inline ? 700 : 350);
                    if (docked) ResizeDocked(Math.Min(measuredHeight, dockedHeightLimit));
                    else Height = measuredHeight;
                }
                break;
            case "closed":
                if (!docked && !hasDecision) Visible = false;
                break;
            default:
                if (ready && hasDecision) await receive(message);
                break;
        }
    }

    private void OnTimeout(object? sender, EventArgs args) => ShowFailure();

    private void ShowFailure()
    {
        if (released || failed) return;
        timeout.Stop();
        failed = true;
        view.Visibility = Visibility.Collapsed;
        var button = ChatChrome.Button("重新加载", false);
        button.Click += (_, _) => retry();
        Content = ChatLayout.Row(new TableCell(ChatTimeline.Text("决策卡加载失败。", muted: true), true), button);
        if (docked) ResizeDocked(hasDecision ? 48 : 0);
        else { Height = 48; Visible = hasDecision; }
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing && !released)
        {
            released = true;
            timeout.Stop();
            timeout.Tick -= OnTimeout;
            view.Loaded -= Initialize;
            if (view.CoreWebView2 is { } core) core.WebMessageReceived -= OnMessage;
            view.Dispose();
        }
        base.Dispose(disposing);
    }
}
